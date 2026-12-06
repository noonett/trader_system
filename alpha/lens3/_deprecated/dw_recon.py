# -*- coding: utf-8 -*-
"""对账：为什么两个脚本给出相反的符号。

dw_tradable 报 +2.87%，dw_cost 报 −3.86%，只差一个 Delta 过滤。
必须查清差异来源，否则任何一个数字都不能用。
"""
from __future__ import annotations

import math
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PANEL = os.path.join(OUT, "dw_backtest_panel.pkl")
HORIZON = 20


def portfolio(d: pd.DataFrame, frac: float = 0.10, label: str = ""):
    rows = []
    for dt, g in d.groupby("date"):
        if len(g) < 300:
            continue
        n = max(int(len(g) * frac), 20)
        top = g.nlargest(n, "gap_past")
        bot = g.nsmallest(n, "gap_past")
        rows.append(dict(date=dt, n=n, top=top.ret_fwd.mean(),
                         bot=bot.ret_fwd.mean(), allm=g.ret_fwd.mean(),
                         med_px=top.close.median(),
                         med_delta=top.delta.abs().median()))
    P = pd.DataFrame(rows).dropna()
    if not len(P):
        return None
    print(f"\n【{label}】")
    print(f"  调仓日 {len(P)}  持仓中位 {P.n.median():.0f}  标的数 {d.code.nunique()}")
    print(f"  买最便宜: 20日均 {P.top.mean()*100:+7.2f}%  中位 {P.top.median()*100:+7.2f}%  "
          f"正收益 {(P.top>0).sum()}/{len(P)}")
    print(f"  全体均值: 20日均 {P.allm.mean()*100:+7.2f}%")
    print(f"  买最贵  : 20日均 {P.bot.mean()*100:+7.2f}%")
    sp = P.top - P.bot
    t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp))) if sp.std(ddof=1) > 0 else float("nan")
    print(f"  多空价差: {sp.mean()*100:+7.2f}%  t={t:+.2f}")
    print(f"  持仓中位价格 {P.med_px.median():.3f}  中位|Delta| {P.med_delta.median():.2f}")
    return P


def main():
    base = pd.read_pickle(PANEL).dropna(subset=["gap_past", "ret_fwd", "delta"])
    print(f"原始可用 {len(base)} 行\n")

    print("=" * 84)
    print("逐步加过滤，看符号怎么变")
    print("=" * 84)

    # 1. 无过滤
    portfolio(base.copy(), 0.10, "① 无任何过滤")

    # 2. 只剔 |delta|>1
    a = base[base.delta.abs() <= 1.0]
    portfolio(a.copy(), 0.10, "② 剔除 |Delta|>1（异常值）")

    # 3. 再加 delta 分箱非空
    b = base.copy()
    b["dbin"] = pd.cut(b.delta.abs(), [0, 0.2, 0.4, 0.6, 0.8, 1.0])
    portfolio(b[b.dbin.notna()].copy(), 0.10, "③ ② + delta 分箱非空")

    # 4. 价格下限（可交易性）
    c = a[a.close >= 0.02]
    portfolio(c.copy(), 0.10, "④ ② + 价格≥0.02")

    d2 = a[(a.close >= 0.05)]
    portfolio(d2.copy(), 0.10, "⑤ ② + 价格≥0.05")

    # 6. 提高成交额门槛
    e = a[a.volume >= 1000000]
    portfolio(e.copy(), 0.10, "⑥ ② + 成交≥100万张")

    # 7. 只看 Delta 0.2~0.8
    f = a[a.delta.abs().between(0.2, 0.8)]
    portfolio(f.copy(), 0.10, "⑦ ② + |Delta| 0.2~0.8")

    # 8. 只看剩余 30~120 天
    g = a[(a.dte >= 30) & (a.dte <= 120)]
    portfolio(g.copy(), 0.10, "⑧ ② + 剩余30~120天")

    # 9. 组合最严：主流权证
    h = a[(a.delta.abs().between(0.2, 0.8)) & (a.close >= 0.05)
          & (a.dte >= 30) & (a.dte <= 120) & (a.volume >= 1000000)]
    portfolio(h.copy(), 0.10, "⑨ 严格：Delta0.2~0.8 + 价≥0.05 + 30~120天 + 成交≥100万")

    # 10. 最严 + 5% 组合
    portfolio(h.copy(), 0.05, "⑩ 同⑨ 但只买最便宜 5%")

    print()
    print("=" * 84)
    print("结论")
    print("=" * 84)
    print("  若各口径的「买最便宜」收益符号不一致，说明：")
    print("    a) 信号不稳定，不能作为策略；或")
    print("    b) 收益集中在某类低质量观测（仙证、异常 delta）")
    print("  两种情况都意味着不可交易。")


if __name__ == "__main__":
    main()
