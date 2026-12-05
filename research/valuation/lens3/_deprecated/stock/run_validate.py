# -*- coding: utf-8 -*-
"""最终验证：分段稳定性、交易成本、参数敏感性。

要回答的问题：
    1) 质量因子的超额是稳定的，还是靠某一段？
    2) 扣掉交易成本后还剩多少？
    3) 换不同参数（持有期、持仓数量、阈值）结论还成立吗？

只有三项都过关，才配叫「可交易的信号」。
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402
from lens3.run_portfolio import (build_scores, cohort_returns,  # noqa: E402
                                 load_panel)

OUT = E.OUT

# 港股单边成本估算：
#   印花税 0.10% + 交易征费 0.0027% + 交易费 0.00565% + 结算费 0.002%
#   + 佣金 0.03%（假设）+ 买卖价差 0.15%（中盘股保守）
COST_ONE_WAY = 0.10 + 0.0027 + 0.00565 + 0.002 + 0.03 + 0.15   # 约 0.29%
COST_ROUND = COST_ONE_WAY * 2


def main():
    d = load_panel().dropna(subset=["fwd"])
    d = d[d.px >= 0.5].copy()
    d = build_scores(d)
    print("=" * 92)
    print("最终验证 —— 只保留流动性过滤后的样本（股价 ≥ 0.5 港币）")
    print("=" * 92)
    print(f"样本 {len(d)} 行，{d.date.nunique()} 个月，{d.code.nunique()} 只")
    print(f"单边成本假设 {COST_ONE_WAY:.2f}%，往返 {COST_ROUND:.2f}%\n")

    # ---------------------------------------------------------- 1. 分段
    print("=" * 92)
    print("1. 分段稳定性：把时间对半切，两段各自是否有效")
    print("=" * 92)
    dates = sorted(d.date.unique())
    mid = dates[len(dates) // 2]
    print(f"   前半段 {pd.Timestamp(dates[0]).date()} ~ {pd.Timestamp(dates[len(dates)//2-1]).date()}")
    print(f"   后半段 {pd.Timestamp(mid).date()} ~ {pd.Timestamp(dates[-1]).date()}\n")

    for col, nm in (("score_quality", "质量因子"),
                    ("score_value", "低PB+高ROE"),
                    ("score_r1", "原 R1")):
        print(f"   {nm}")
        for label, sub in (("前半", d[d.date < mid]), ("后半", d[d.date >= mid])):
            c = cohort_returns(sub, col)
            if len(c) < 5:
                print(f"     {label}: 样本不足")
                continue
            exc = (c.top - c.allm).mean() * 100
            sp = c.top - c.bot
            t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
            print(f"     {label}: {len(c):2d} 月  Top {c.top.mean()*100:+6.2f}%  "
                  f"基准 {c.allm.mean()*100:+5.2f}%  超额 {exc:+5.2f}%  "
                  f"多空 {sp.mean()*100:+5.2f}%(t={t:+.2f})")
        print()

    # ---------------------------------------------------------- 2. 成本
    print("=" * 92)
    print("2. 交易成本敏感性（60 天持有 ≈ 每年 4 次往返）")
    print("=" * 92)
    c = cohort_returns(d, "score_quality")
    gross_ann = (1 + c.top.mean()) ** (252 / 60) - 1
    bench_ann = (1 + c.allm.mean()) ** (252 / 60) - 1
    print(f"   策略年化（税前）{gross_ann*100:+.2f}%   基准 {bench_ann*100:+.2f}%")
    print(f"   每年往返次数 ≈ {252/60:.1f}")
    for cost in (0.0, COST_ROUND, 0.50, 1.00):
        net = gross_ann - (252 / 60) * cost / 100
        print(f"   单次往返成本 {cost:.2f}%  →  策略净年化 {net*100:+.2f}%  "
              f"（{'仍超基准' if net > bench_ann else '低于基准'}）")

    # ---------------------------------------------------------- 3. 参数
    print()
    print("=" * 92)
    print("3. 参数敏感性：换持仓比例，结论是否一致")
    print("=" * 92)
    print(f"   {'持仓比例':10s}{'策略月均':>9s}{'基准':>8s}{'超额':>8s}{'价差t':>8s}")
    for q in (0.05, 0.10, 0.20, 0.30):
        cc = cohort_returns(d, "score_quality", q=q)
        if len(cc) < 5:
            continue
        sp = cc.top - cc.bot
        t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
        print(f"   Top {q*100:>3.0f}%   {cc.top.mean()*100:>8.2f}%"
              f"{cc.allm.mean()*100:>7.2f}%{(cc.top.mean()-cc.allm.mean())*100:>+7.2f}%"
              f"{t:>+8.2f}")

    # ---------------------------------------------------------- 4. 因子组合
    print()
    print("=" * 92)
    print("4. 加不加 PB，哪个更好")
    print("=" * 92)
    d2 = d.copy()
    d2["q_only"] = d2.score_quality
    d2["q_plus_value"] = d2.z_highroe + d2.z_highmargin + d2.z_cash + d2.z_lowpb
    d2["q_plus_pct"] = d2.score_quality + d2.z_lowpct
    for col, nm in (("q_only", "纯质量（ROE+净利率+现金流）"),
                    ("q_plus_value", "质量 + 低PB"),
                    ("q_plus_pct", "质量 + PB分位")):
        cc = cohort_returns(d2, col)
        sp = cc.top - cc.bot
        t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
        ann = (1 + cc.top.mean()) ** (252 / 60) - 1
        print(f"   {nm:30s} 月均 {cc.top.mean()*100:+5.2f}%  "
              f"超额 {(cc.top.mean()-cc.allm.mean())*100:+5.2f}%  "
              f"年化 {ann*100:+5.1f}%  价差t {t:+.2f}")


if __name__ == "__main__":
    main()
