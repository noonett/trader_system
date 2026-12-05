# -*- coding: utf-8 -*-
"""检验：三条规则是否只在某一种市场环境下有效。

要排除的可能：
    2026 年样本 64% 的交易日为跌。
    如果认购 Q1 的「方向正确」样本集中在少数上涨月份，
    那它就不是一个独立规则，而是「涨市里买认购」的同义反复。

做法：
    ① 用当日全市场标的中位 20 日收益定义「市场涨/跌」
    ② 对每条规则，分别在涨市日与跌市日看方向正确时的收益
    ③ 若某规则只在一种环境下有效，标记为环境依赖
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

RULES = [("认购·Q1", True, 0), ("认沽·Q3", False, 2), ("认沽·Q4", False, 3)]


def main():
    eq = pd.read_pickle(os.path.join(OUT, "bt_2d_eq.pkl"))
    eq["date"] = pd.to_datetime(eq["date"])

    # 当日市场方向：全部标的 20 日收益的中位数
    mkt = eq.groupby("date").und_fwd.median().rename("mkt")
    eq = eq.merge(mkt.reset_index(), on="date", how="left")
    eq["mkt_dir"] = np.where(eq.mkt > 0, "涨市", "跌市")

    print("=" * 96)
    print("市场环境分布")
    print("=" * 96)
    days = eq.drop_duplicates("date")[["date", "mkt", "mkt_dir"]]
    print(f"  总交易日 {len(days)}   涨市 {(days.mkt_dir=='涨市').sum()} 天   "
          f"跌市 {(days.mkt_dir=='跌市').sum()} 天")
    print(f"  市场 20 日收益中位：涨市日 {days[days.mkt_dir=='涨市'].mkt.mean()*100:+.2f}%  "
          f"跌市日 {days[days.mkt_dir=='跌市'].mkt.mean()*100:+.2f}%")

    print()
    print("=" * 96)
    print("各规则的「方向正确」样本落在哪种环境")
    print("=" * 96)
    print(f"  {'规则':12s}{'涨市日':>8s}{'跌市日':>8s}  说明")
    for nm, is_call, rq in RULES:
        s = eq[(eq.call == is_call) & (eq.roe_q == rq) & (eq.gap_q == 4)]
        ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
        by = ok.groupby("mkt_dir").date.nunique()
        a, b = by.get("涨市", 0), by.get("跌市", 0)
        tot = a + b
        note = "集中在涨市" if tot and a / tot > 0.7 else (
            "集中在跌市" if tot and b / tot > 0.7 else "两个环境都有")
        print(f"  {nm:12s}{a:>8d}{b:>8d}  {note}")

    print()
    print("=" * 96)
    print("按市场环境拆分：方向正确时的收益（标的等权）")
    print("=" * 96)
    print(f"  {'规则':12s}{'涨市':>10s}{'天数':>6s}{'跌市':>10s}{'天数':>6s}"
          f"{'差':>9s}")
    for nm, is_call, rq in RULES:
        s = eq[(eq.call == is_call) & (eq.roe_q == rq) & (eq.gap_q == 4)]
        ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
        g = ok.groupby("mkt_dir").ret.agg(["mean", "count"])
        if "涨市" not in g.index or "跌市" not in g.index:
            miss = "涨市" if "涨市" not in g.index else "跌市"
            print(f"  {nm:12s} 缺 {miss} 样本，无法比较")
            continue
        a, na = g.loc["涨市", "mean"], int(g.loc["涨市", "count"])
        b, nb = g.loc["跌市", "mean"], int(g.loc["跌市", "count"])
        print(f"  {nm:12s}{a*100:>+9.1f}%{na:>6d}{b*100:>+9.1f}%{nb:>6d}"
              f"{(a-b)*100:>+8.1f}%")

    print()
    print("=" * 96)
    print("分月：每条规则在涨市月与跌市月的表现")
    print("=" * 96)
    for nm, is_call, rq in RULES:
        s = eq[(eq.call == is_call) & (eq.roe_q == rq) & (eq.gap_q == 4)]
        ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
        ok = ok.copy()
        ok["month"] = ok.date.dt.to_period("M")
        mm = ok.groupby("month").agg(ret=("ret", "mean"),
                                     mkt=("mkt_dir", lambda x: x.mode().iloc[0]))
        print(f"\n  【{nm}】")
        line = "    "
        for m, r in mm.iterrows():
            flag = "涨" if r.mkt == "涨市" else "跌"
            line += f"{str(m)[-2:]}月{flag}{r.ret*100:+5.0f}%  "
            if len(line) > 86:
                print(line)
                line = "    "
        if line.strip():
            print(line)

    print()
    print("=" * 96)
    print("结论")
    print("=" * 96)
    print("  若某规则在涨市与跌市的方向对收益都为正，说明它不是环境依赖的。")
    print("  若只在一种环境为正，则该规则实际上是「在那种环境下买那个方向」的同义反复。")


if __name__ == "__main__":
    main()
