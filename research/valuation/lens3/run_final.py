# -*- coding: utf-8 -*-
"""最终确认：单因子 ROE + 排除金融 + 流动性过滤。

这是全部检验后剩下的最简策略。要确认三件事：
    1) 逐年在每一段都正超额，不是靠某一年
    2) 不同持仓比例结论一致
    3) 扣掉成本后仍超基准

若不成立，就要退回到「没有可交易信号」的结论。
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402
from lens3.run_portfolio import build_scores, cohort_returns, load_panel  # noqa: E402

OUT = E.OUT
FIN = os.path.join(OUT, "fin_cache")
COST_ROUND = 0.58      # 单次往返成本（%）


def load_lev() -> dict:
    out = {}
    for f in os.listdir(FIN):
        if not f.endswith(".json"):
            continue
        try:
            with open(os.path.join(FIN, f), encoding="utf-8") as fh:
                j = json.load(fh)
            v = j.get("DEBT_ASSET_RATIO")
            if v is not None:
                out[f[:-5]] = float(v)
        except Exception:  # noqa: BLE001
            continue
    return out


def stats(c: pd.DataFrame, label: str):
    if len(c) < 6:
        print(f"{label}: 样本不足")
        return
    sp = c.top - c.bot
    t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
    exc = (c.top - c.allm).mean()
    ann = (1 + c.top.mean()) ** (252 / 60) - 1
    annb = (1 + c.allm.mean()) ** (252 / 60) - 1
    net = ann - (252 / 60) * COST_ROUND / 100
    print(f"{label}")
    print(f"   月份 {len(c)}  策略月均 {c.top.mean()*100:+.2f}%  "
          f"基准 {c.allm.mean()*100:+.2f}%  超额 {exc*100:+.2f}%")
    print(f"   年化 {ann*100:+.1f}%  基准年化 {annb*100:+.1f}%  "
          f"扣成本后 {net*100:+.1f}%  多空价差 t={t:+.2f}")


def main():
    d = load_panel().dropna(subset=["fwd"])
    d = d[d.px >= 0.5].copy()
    d = build_scores(d)
    lev = load_lev()
    d["lev"] = d.code.map(lev)

    core = d[(d.lev <= 80)].dropna(subset=["roe", "fwd"]).copy()
    print("=" * 88)
    print("最终策略：ROE 单因子 + 排除金融（资产负债率≤80%）+ 股价≥0.5")
    print("=" * 88)
    print(f"样本 {len(core)} 行，{core.code.nunique()} 只，{core.date.nunique()} 个月\n")

    c = cohort_returns(core, "roe")
    stats(c, "【主检验】Top 10% 等权")

    # 逐年
    print()
    print("=" * 88)
    print("逐年超额（判断是否靠某一年）")
    print("=" * 88)
    cc = c.copy()
    cc["year"] = pd.to_datetime(cc.date).dt.year
    g = cc.groupby("year").agg(months=("top", "count"), top=("top", "mean"),
                               bench=("allm", "mean"))
    g["excess_pp"] = (g.top - g.bench) * 100
    g["top_%"] = g.top * 100
    g["bench_%"] = g.bench * 100
    print(g[["months", "top_%", "bench_%", "excess_pp"]].round(2).to_string())
    pos = (g.excess_pp > 0).sum()
    print(f"\n   正超额年份 {pos}/{len(g)}")

    # 参数
    print()
    print("=" * 88)
    print("参数敏感性")
    print("=" * 88)
    print(f"{'持仓':>8s}{'月均':>9s}{'基准':>8s}{'超额':>8s}{'年化':>9s}{'价差t':>8s}")
    for q in (0.05, 0.10, 0.20, 0.30, 0.50):
        cq = cohort_returns(core, "roe", q=q)
        if len(cq) < 6:
            continue
        sp = cq.top - cq.bot
        t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
        ann = (1 + cq.top.mean()) ** (252 / 60) - 1
        print(f"{q*100:>7.0f}%{cq.top.mean()*100:>8.2f}%"
              f"{cq.allm.mean()*100:>7.2f}%"
              f"{(cq.top.mean()-cq.allm.mean())*100:>+7.2f}%"
              f"{ann*100:>8.1f}%{t:>+8.2f}")

    # 极端值防护：ROE 会不会选出异常值
    print()
    print("=" * 88)
    print("极端值检查：Top10% 的 ROE 分布")
    print("=" * 88)
    roe_tops = []
    for t_, g_ in core.groupby("date"):
        g_ = g_.dropna(subset=["roe"])
        if len(g_) < 60:
            continue
        n = max(int(len(g_) * 0.1), 5)
        roe_tops.append(g_.nlargest(n, "roe").roe.mean())
    s = pd.Series(roe_tops)
    print(f"   Top10% 平均 ROE：中位 {s.median():.1f}%，"
          f"最低 {s.min():.1f}%，最高 {s.max():.1f}%")
    print(f"   说明：若中位数远高于 100%，说明选的是小分母失真股，结论不可信")

    # 加 ROE 上限再测
    print()
    print("=" * 88)
    print("加上 ROE 上限（剔除失真值）后再测")
    print("=" * 88)
    for cap in (100, 50, 30):
        sub = core[(core.roe <= cap)]
        cs = cohort_returns(sub, "roe")
        if len(cs) < 6:
            continue
        ann = (1 + cs.top.mean()) ** (252 / 60) - 1
        annb = (1 + cs.allm.mean()) ** (252 / 60) - 1
        sp = cs.top - cs.bot
        t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
        print(f"   ROE ≤ {cap:3d}%：月均 {cs.top.mean()*100:+5.2f}%  "
              f"基准 {cs.allm.mean()*100:+5.2f}%  年化 {ann*100:+5.1f}%"
              f"（基准 {annb*100:+.1f}%）  价差t {t:+.2f}")


if __name__ == "__main__":
    main()
