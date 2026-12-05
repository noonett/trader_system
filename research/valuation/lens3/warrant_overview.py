# -*- coding: utf-8 -*-
"""全市场权证定价总览：每个标的的 IV 与实际波动率差多少。

回答「整体看」这个问题：
    不是「哪一张权证好」，而是「市场上哪些标的的期权整体贵，哪些整体便宜」。

方法：
    对每个标的，取其所有权证的 IV 中位数（认购、认沽分开），
    与标的的已实现波动率（日频 60 日 / 周频 5 日）比较：
        差价 = RV − IV
    差价 > 0  → 期权便宜（买方向有利）
    差价 < 0  → 期权贵（卖方向有利，但散户难做）

同时看「认购 IV − 认沽 IV」的偏斜：
    > 0 说明认沽相对认购便宜（市场对下跌定价偏低）
"""
from __future__ import annotations

import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
RANK = os.path.join(OUT, "warrant_rank.csv")


def main():
    d = pd.read_csv(RANK, dtype={"code": str, "und": str})
    d = d[d.iv.notna() & d.rv_weekly.notna() & (d.px >= 0.025)]
    print(f"可用权证 {len(d)} 只，覆盖 {d.und.nunique()} 个标的\n")

    rows = []
    for (u, nm), g in d.groupby(["und", "und_name"]):
        c = g[g.typ == "认购"]
        p = g[g.typ == "认沽"]
        rv_d = g.rv.median()
        rv_w = g.rv_weekly.median()
        rows.append(dict(
            code=u, name=nm,
            n=len(g), n_call=len(c), n_put=len(p),
            iv_call=c.iv.median() if len(c) else None,
            iv_put=p.iv.median() if len(p) else None,
            iv_all=g.iv.median(),
            rv_daily=rv_d, rv_weekly=rv_w,
            gap_daily=rv_d - g.iv.median(),
            gap_weekly=rv_w - g.iv.median(),
            skew=(c.iv.median() - p.iv.median()) if len(c) and len(p) else None,
        ))
    o = pd.DataFrame(rows).sort_values("gap_weekly", ascending=False)
    o.to_csv(os.path.join(OUT, "warrant_overview.csv"), index=False,
             encoding="utf-8-sig")

    print("=" * 104)
    print("全市场期权定价总览（RV周 − IV中位；正数=便宜，负数=贵）")
    print("=" * 104)
    print(f"{'代码':8s}{'标的':13s}{'权证':>4s}{'认购':>4s}{'认沽':>4s}"
          f"{'IV中位':>8s}{'RV日':>7s}{'RV周':>7s}"
          f"{'差价日':>8s}{'差价周':>8s}{'认购-认沽IV':>11s}")
    for r in o.itertuples():
        sk = f"{r.skew:+.1f}pp" if r.skew is not None else "—"
        print(f"{r.code:8s}{str(r.name)[:12]:13s}{r.n:>4d}{r.n_call:>4d}{r.n_put:>4d}"
              f"{r.iv_all:>7.1f}%{r.rv_daily:>6.1f}%{r.rv_weekly:>6.1f}%"
              f"{r.gap_daily:>+7.1f}pp{r.gap_weekly:>+7.1f}pp{sk:>11s}")

    print()
    print("=" * 104)
    print("分类统计")
    print("=" * 104)
    cheap = o[o.gap_weekly > 5]
    fair = o[(o.gap_weekly >= -5) & (o.gap_weekly <= 5)]
    rich = o[o.gap_weekly < -5]
    print(f"  期权便宜（RV周 − IV > +5pp）：{len(cheap)} 个标的  "
          f"{cheap.name.tolist()[:8]}")
    print(f"  定价合理（±5pp 内）：        {len(fair)} 个标的")
    print(f"  期权偏贵（RV周 − IV < −5pp）：{len(rich)} 个标的  "
          f"{rich.name.tolist()[:8]}")

    # 偏斜
    print()
    print("=" * 104)
    print("波动率偏斜：认购 IV − 认沽 IV")
    print("=" * 104)
    sk = o.dropna(subset=["skew"]).sort_values("skew", ascending=False)
    print("  认沽相对便宜（偏斜为正，市场对下跌定价偏低）的标的：")
    for r in sk.head(5).itertuples():
        print(f"    {str(r.name)[:12]:13s} 认购IV {r.iv_call:5.1f}%  "
              f"认沽IV {r.iv_put:5.1f}%  偏斜 {r.skew:+5.1f}pp")
    print("  认购相对便宜（偏斜为负）的标的：")
    for r in sk.tail(5).itertuples():
        print(f"    {str(r.name)[:12]:13s} 认购IV {r.iv_call:5.1f}%  "
              f"认沽IV {r.iv_put:5.1f}%  偏斜 {r.skew:+5.1f}pp")


if __name__ == "__main__":
    main()
