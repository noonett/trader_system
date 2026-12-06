# -*- coding: utf-8 -*-
"""跑完整回测：把所有假设一次性检验，输出「哪些指标真的能预测」。

用法：
    python -m lens3.run_backtest

输出：
    out/backtest_ic.csv      各因子的 IC 与 t 值
    out/backtest_rules.csv   各阈值规则的命中率与 p 值
    out/backtest_panel.csv   面板（供进一步分析）
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402

OUT = E.OUT


# 因子定义：(列名, 方向, 中文说明)
# 方向 +1 表示「越大越该涨」，-1 表示「越小越该涨」
FACTORS = [
    ("pb", -1, "PB 水平（低=便宜）"),
    ("pb_pct", -1, "PB 自身历史分位（低=历史便宜）"),
    ("roe", +1, "ROE（EPS_TTM/BPS）"),
    ("ocf_sales", +1, "经营现金流/营收"),
    ("net_margin", +1, "净利率"),
    ("yoy", +1, "营收同比"),
    ("mom60", +1, "过去 60 日动量"),
    ("mom20", +1, "过去 20 日动量"),
    ("vol60", -1, "60 日波动率（低波动）"),
]

# 复合因子
def add_composites(p: pd.DataFrame) -> pd.DataFrame:
    p = p.copy()
    # R1 逻辑的连续化版本：分位越低越好 + ROE 越高越好
    # 两者量纲不同，先各自横截面标准化再相加
    def zscore(s):
        return (s - s.mean()) / s.std(ddof=0) if s.std(ddof=0) > 0 else s * 0

    p["z_lowpct"] = p.groupby("date")["pb_pct"].transform(lambda s: -zscore(s))
    p["z_highroe"] = p.groupby("date")["roe"].transform(zscore)
    p["z_lowpb"] = p.groupby("date")["pb"].transform(lambda s: -zscore(s))
    p["r1_score"] = p.z_lowpct + p.z_highroe
    p["value_score"] = p.z_lowpb + p.z_highroe
    return p


def main():
    print("=" * 78)
    print("第一性原理回测：指标能否预测未来 60 天收益")
    print("=" * 78)

    print("\n[1/5] 装载价格…", flush=True)
    prices = E.load_prices()
    print(f"      股票 {len(prices)} 只")

    print("[2/5] 装载财务历史…", flush=True)
    fins = E.load_financials()
    print(f"      有财务序列 {len(fins)} 只")

    common = set(prices) & set(fins)
    print(f"      两者都有 {len(common)} 只")
    prices = {k: v for k, v in prices.items() if k in common}
    fins = {k: v for k, v in fins.items() if k in common}

    print("[3/5] 构建面板（PIT + 滚动分位）…", flush=True)
    panel = E.build_panel(prices, fins)
    if not len(panel):
        print("面板为空，检查数据")
        return
    panel = panel[panel.date >= E.START]
    print(f"      观测 {len(panel)} 行，{panel.code.nunique()} 只，"
          f"{panel.date.nunique()} 个月")

    print("[4/5] 计算前向收益…", flush=True)
    panel = E.add_forward_returns(panel, prices)
    valid = panel.dropna(subset=["fwd"])
    print(f"      有前向收益 {len(valid)} 行，"
          f"月份 {valid.date.nunique()}，均值 {valid.fwd.mean()*100:+.2f}%")

    # 剔除极端收益（数据错误防护）
    panel = panel[panel.fwd.abs() < 3.0]
    valid = panel.dropna(subset=["fwd"])
    print(f"      剔除 |收益|>300% 后 {len(valid)} 行")

    panel = add_composites(panel)
    panel.to_csv(os.path.join(OUT, "backtest_panel.csv"), index=False,
                 encoding="utf-8-sig")

    # ---------------------------------------------------------- IC 检验
    print("\n[5/5] 因子 IC 检验…", flush=True)
    allf = FACTORS + [("r1_score", +1, "R1 复合（低分位+高ROE）"),
                      ("value_score", +1, "低PB+高ROE")]
    res = []
    for col, direction, desc in allf:
        if col not in panel.columns:
            continue
        ic = E.ic_series(panel, col)
        st = E.ic_stats(ic)
        ds = E.decile_spread(panel, col, ascending=(direction > 0))
        res.append(dict(factor=col, desc=desc, direction=direction,
                        months=st["n"],
                        mean_ic=round(st["mean_ic"], 4) if np.isfinite(st["mean_ic"]) else None,
                        ic_t=round(st["t"], 2) if np.isfinite(st["t"]) else None,
                        pos_ratio=round(st["pos_ratio"] * 100, 0) if np.isfinite(st["pos_ratio"]) else None,
                        spread=round(ds["mean"] * 100, 2) if np.isfinite(ds["mean"]) else None,
                        spread_t=round(ds["t"], 2) if np.isfinite(ds["t"]) else None))
    r = pd.DataFrame(res)
    r.to_csv(os.path.join(OUT, "backtest_ic.csv"), index=False, encoding="utf-8-sig")

    print()
    print("=" * 96)
    print("因子 IC 检验（|t| > 1.96 才算统计显著）")
    print("=" * 96)
    print(f"{'因子':22s}{'月数':>5s}{'IC均值':>9s}{'t值':>8s}{'IC>0占比':>9s}"
          f"{'十分位价差':>11s}{'价差t':>8s}  判定")
    for x in r.itertuples():
        ic = f"{x.mean_ic:+.3f}" if x.mean_ic is not None else "—"
        t = f"{x.ic_t:+.2f}" if x.ic_t is not None else "—"
        pr = f"{x.pos_ratio:.0f}%" if x.pos_ratio is not None else "—"
        sp = f"{x.spread:+.2f}%" if x.spread is not None else "—"
        spt = f"{x.spread_t:+.2f}" if x.spread_t is not None else "—"
        sig_ic = x.ic_t is not None and abs(x.ic_t) > 1.96
        sig_sp = x.spread_t is not None and abs(x.spread_t) > 1.96
        verdict = ("✅ 两者都显著" if sig_ic and sig_sp else
                   "△ 仅 IC 显著" if sig_ic else
                   "△ 仅价差显著" if sig_sp else "❌ 不显著")
        print(f"{x.desc[:21]:22s}{x.months:>5d}{ic:>9s}{t:>8s}{pr:>9s}"
              f"{sp:>11s}{spt:>8s}  {verdict}")

    # ---------------------------------------------------------- 阈值规则检验
    print()
    print("=" * 96)
    print("阈值规则检验（R1/R2 及其变体）")
    print("=" * 96)
    rules = []

    def test_rule(name, cond_up: bool, mask: pd.Series):
        sub = panel[mask].dropna(subset=["fwd"])
        if len(sub) < 100:
            rules.append(dict(rule=name, n=len(sub), hit=None, p=None,
                              avg_ret=None, months=sub.date.nunique()))
            return
        hit = ((sub.fwd > 0) == cond_up).mean()
        k = int(((sub.fwd > 0) == cond_up).sum())
        p = E.binom_p(k, len(sub))
        rules.append(dict(rule=name, n=len(sub), hit=round(hit * 100, 1),
                          p=round(p, 4), avg_ret=round(sub.fwd.mean() * 100, 2),
                          months=sub.date.nunique()))

    # R1 原始定义
    test_rule("R1 看涨: PB分位<10 且 ROE>10", True,
              (panel.pb_pct < 10) & (panel.roe > 10))
    # R2 原始定义
    test_rule("R2 看跌: PB分位>60 且 ROE<5", False,
              (panel.pb_pct > 60) & (panel.roe < 5))
    # 单因子版本
    test_rule("PB分位<10 看涨", True, panel.pb_pct < 10)
    test_rule("PB分位>90 看涨", True, panel.pb_pct > 90)
    test_rule("ROE>15 看涨", True, panel.roe > 15)
    test_rule("ROE<0 看跌", False, panel.roe < 0)
    # 加现金质量
    test_rule("R1+现金好: 分位<10 且 ROE>10 且 OCF/净利>0.5", True,
              (panel.pb_pct < 10) & (panel.roe > 10)
              & ((panel.ocf_sales / panel.net_margin) > 0.5))
    # 低 PB 水平
    test_rule("PB<0.5 看涨", True, panel.pb < 0.5)
    test_rule("PB>5 看跌", False, panel.pb > 5)
    # 动量
    test_rule("60日动量>20% 看涨", True, panel.mom60 > 0.2)
    test_rule("60日动量<-20% 看跌", False, panel.mom60 < -0.2)

    rr = pd.DataFrame(rules)
    rr.to_csv(os.path.join(OUT, "backtest_rules.csv"), index=False,
              encoding="utf-8-sig")
    print(f"{'规则':46s}{'样本':>7s}{'命中率':>8s}{'p值':>8s}{'平均收益':>10s}")
    for x in rr.itertuples():
        h = f"{x.hit:.1f}%" if x.hit is not None else "—"
        p = f"{x.p:.3f}" if x.p is not None else "—"
        a = f"{x.avg_ret:+.2f}%" if x.avg_ret is not None else "—"
        mark = ""
        if x.p is not None and x.p < 0.05:
            mark = " ✅" if (x.hit or 0) > 50 else " ❌"
        print(f"{x.rule[:45]:46s}{x.n:>7d}{h:>8s}{p:>8s}{a:>10s}{mark}")

    print()
    print("基准：全样本前向 60 日平均收益 "
          f"{valid.fwd.mean()*100:+.2f}%，上涨占比 {(valid.fwd>0).mean()*100:.1f}%")


if __name__ == "__main__":
    main()
