# -*- coding: utf-8 -*-
"""二维验证的方向混淆检验：不同 ROE 档的标的，方向是不是不一样？

要排除的可能：
    verify_2d 的二维结果显示「低 ROE 认购赚、高 ROE 认沽赚」。
    如果低 ROE 的标的在样本期恰好上涨、高 ROE 的恰好下跌，
    那这个结果就是方向造成的，不是 ROE 的交互效应。

做法：
    1) 按 ROE 分位看标的未来 20 日实际涨跌
    2) 条件于方向正确（涨买购/跌买沽）重做二维交叉
    3) 与不条件时的结果对比
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d.pkl"))
    d["date"] = pd.to_datetime(d["date"])
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    uv = (d.groupby(["underlying", "di"]).S.first().reset_index()
          .sort_values(["underlying", "di"]))
    uv["und_fwd"] = uv.groupby("underlying").S.shift(-20) / uv.S - 1
    d = d.merge(uv[["underlying", "di", "und_fwd"]], on=["underlying", "di"],
                how="left")
    d = d.dropna(subset=["und_fwd"])
    print(f"样本 {len(d):,}   天数 {d.date.nunique()}")

    print()
    print("=" * 92)
    print("一、不同 ROE 档的标的方向是否不同")
    print("=" * 92)
    t = d.groupby("roe_q").agg(n=("und_fwd", "size"),
                               roe_med=("roe", "median"),
                               und_ret=("und_fwd", "mean"),
                               up_rate=("und_fwd", lambda x: (x > 0).mean() * 100))
    print(f"  {'ROE档':6s}{'样本':>8s}{'ROE中位':>10s}{'标的20日均涨':>13s}{'上涨占比':>10s}")
    for q, r in t.iterrows():
        print(f"  Q{int(q)+1:<5d}{int(r.n):>8d}{r.roe_med:>9.1f}%"
              f"{r.und_ret*100:>+12.2f}%{r.up_rate:>9.1f}%")
    spread = t.und_ret.max() - t.und_ret.min()
    print(f"\n  标的收益的档间极差 {spread*100:.2f}pp")
    print(f"  → {'方向在不同 ROE 档之间差异明显，二维结果可能被方向污染' if abs(spread) > 0.02 else '方向差异不明显'}")

    print()
    print("=" * 92)
    print("二、条件于方向正确后重做二维")
    print("=" * 92)
    for side, cond, nm in ((True, d.und_fwd > 0, "认购 · 标的上涨"),
                           (False, d.und_fwd <= 0, "认沽 · 标的下跌")):
        s = d[(d.call == side) & cond]
        if len(s) < 500:
            print(f"\n  【{nm}】样本 {len(s)}，不足")
            continue
        piv = s.pivot_table(index="gap_q", columns="roe_q",
                            values="ret", aggfunc="mean")
        print(f"\n  【{nm}】n={len(s):,}")
        hdr = "        " + "".join(f"{'Q'+str(int(c)+1):>10s}" for c in piv.columns)
        print(hdr)
        for idx, row in piv.iterrows():
            line = f"  gapQ{int(idx)+1}  "
            for c in piv.columns:
                v = row.get(c, np.nan)
                line += f"{v*100:>+9.1f}% " if np.isfinite(v) else f"{'—':>10s}"
            print(line)
        hi = s[s.gap_q == 4]
        if len(hi) > 100:
            g = hi.groupby("roe_q").ret.mean()
            if len(g) >= 3:
                print(f"    高 gap 组内：ROE Q1 {g.iloc[0]*100:+.1f}%  →  "
                      f"Q5 {g.iloc[-1]*100:+.1f}%   差 {(g.iloc[-1]-g.iloc[0])*100:+.1f}%")

    print()
    print("=" * 92)
    print("三、对照：不条件于方向时的同一格")
    print("=" * 92)
    for side, nm in ((True, "认购"), (False, "认沽")):
        s = d[d.call == side]
        hi = s[s.gap_q == 4]
        if len(hi) > 100:
            g = hi.groupby("roe_q").ret.mean()
            if len(g) >= 3:
                print(f"  【{nm}】高 gap 组内：ROE Q1 {g.iloc[0]*100:+.1f}%  →  "
                      f"Q5 {g.iloc[-1]*100:+.1f}%   差 {(g.iloc[-1]-g.iloc[0])*100:+.1f}%")
    print()
    print("  若「条件于方向」后的差值明显小于「不条件」时的差值，")
    print("  说明原结果是方向造成的，ROE 没有独立交互效应。")


if __name__ == "__main__":
    main()
