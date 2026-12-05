# -*- coding: utf-8 -*-
"""成本压力测试：信号在扣掉真实交易成本后还剩多少。

为什么必须做：
    「买最便宜 10% 权证，20 日 +2.87%」看起来很好，
    但权证买卖价差通常 1-2 个价位。对一只 0.100 的权证，
    1 个价位 = 0.001 = 1%，2 个价位 = 2%。
    加上佣金、印花税（权证免印花税但有权证交易费），
    单边成本可能在 1.5%~3%。

    每 20 日换仓一次，一年约 12.6 次。
    若单边 2%，往返 4%，一年成本 50%——足以吃掉全部收益。

另一个必须看清的事实：
    Q5（最便宜组）的 20 日均收益只有 +0.06%，
    接近零。这意味着「买便宜权证」的价值主要是【少亏】，
    不是【赚钱】。多空价差 +15.59pp 无法通过做空权证实现
    （散户没有券源，且价差方向需要卖权证）。
"""
from __future__ import annotations

import math
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PANEL = os.path.join(OUT, "dw_backtest_panel.pkl")

HORIZON = 20


def main():
    d = pd.read_pickle(PANEL).dropna(subset=["gap_past", "ret_fwd", "delta"])
    port = []
    for dt, g in d.groupby("date"):
        if len(g) < 300:
            continue
        n = max(int(len(g) * 0.10), 20)
        top = g.nlargest(n, "gap_past")
        port.append(dict(date=dt, n=n, top=top.ret_fwd.mean(),
                         px=top.close.median(),
                         allm=g.ret_fwd.mean()))
    P = pd.DataFrame(port).dropna()
    print(f"调仓日 {len(P)}，每次持仓中位 {P.n.median():.0f} 只，"
          f"权证价格中位 {P.px.median():.3f}\n")

    gross = P.top.mean()
    print("=" * 80)
    print("一、毛收益与成本敏感性")
    print("=" * 80)
    print(f"  毛 20 日收益 {gross*100:+.2f}%   毛年化 "
          f"{((1+gross)**(252/HORIZON)-1)*100:+.1f}%")
    print()
    print(f"  {'单边成本':>10s}{'往返成本':>10s}{'净20日':>10s}{'净年化':>10s}  结论")
    for one in (0.0, 0.005, 0.01, 0.015, 0.02, 0.03):
        rt = one * 2
        net = gross - rt
        ann = ((1 + net) ** (252 / HORIZON) - 1) * 100 if net > -1 else -100
        verdict = ("✅ 仍正" if net > 0.01 else
                   "△ 勉强" if net > 0 else "❌ 亏")
        print(f"  {one*100:>9.1f}%{rt*100:>9.1f}%{net*100:>9.2f}%"
              f"{ann:>9.1f}%  {verdict}")

    # 权证价格分布 → 推断实际价差
    print()
    print("=" * 80)
    print("二、从权证价格推断可能的价差（价格越低，价差占比越高）")
    print("=" * 80)
    px = d.close
    for lo, hi in ((0.01, 0.05), (0.05, 0.1), (0.1, 0.25), (0.25, 1.0), (1.0, 99)):
        s = px[(px >= lo) & (px < hi)]
        if not len(s):
            continue
        med = s.median()
        # 1 个价位 0.001（价格 <0.25 时最小变动通常是 0.001）
        tick = 0.001 if med < 0.25 else 0.005
        print(f"  价位 {lo:.2f}~{hi:.2f}: {len(s):7d} 条  中位价 {med:.4f}  "
              f"1格={tick:.3f} → 单边 {tick/med*100:.1f}%")

    print()
    print("=" * 80)
    print("三、结论")
    print("=" * 80)
    print(f"  毛收益 {gross*100:+.2f}%/20日，正收益期数 {(P.top>0).sum()}/{len(P)}")
    print(f"  若单边成本 1.0%（往返 2%），净 20 日 {(gross-0.02)*100:+.2f}%")
    print(f"  若单边成本 1.5%（往返 3%），净 20 日 {(gross-0.03)*100:+.2f}%")
    print()
    print("  关键参照：")
    print(f"    全体权证平均 20 日收益 {P.allm.mean()*100:+.2f}%（年化 "
          f"{((1+P.allm.mean())**(252/HORIZON)-1)*100:+.1f}%）")
    print("    → 权证买家作为一个整体，每年亏损过半")
    print("    → 「买便宜组」的意义是躲开这个亏损，而非获取正收益")


if __name__ == "__main__":
    main()
