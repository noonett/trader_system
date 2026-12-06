# -*- coding: utf-8 -*-
"""把全量扫描出的有效变量加到 v5 三层规则上，看是否还能提升。

sweep_full 的发现（认沽侧，gap 前20% 底层，两项检验都过的 9 个）：
    PB        IC=+0.172  Δ=+20.4%   ← 最强
    净利润增速  IC=+0.147  Δ=+9.8%
    ROE       IC=+0.140  Δ=+18.9%
    绝对价格    IC=-0.119  Δ=-16.5%
    BS delta  IC=+0.100  Δ=+19.9%
    价内外      IC=+0.088  Δ=+12.4%
    PE        IC=+0.076  Δ=+14.1%
    E/P       IC=-0.058  Δ=-14.1%
    20日动量   IC=-0.045  Δ=-11.8%

v5 三层已经用了 delta（价外）、gap、偏斜。
本脚本测：在这个基础上再加 PB / ROE / 净利润增速 / 绝对价格，R 能否提升。

注意：加条件必然减少样本，必须同时看 R 的下界与独立下注数。
判据：只有在「下界提升」且「下注数不低于 60」时才值得加。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20


def day_ret(sub):
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def boot(a, b, n=1500, seed=151):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def show(tag, s):
    o, n_ = day_ret(s[s.und_fwd <= 0]), day_ret(s[s.und_fwd > 0])
    if len(o) < 12 or len(n_) < 10 or n_.mean() >= 0:
        print(f"  {tag:40s}{len(s):>7d}   样本不足")
        return None
    R = o.mean() / abs(n_.mean())
    b = boot(o, n_)
    lo = np.percentile(b, 2.5) if len(b) > 100 else np.nan
    s2 = s[s.und_fwd <= 0].copy()
    s2["per"] = s2.di // H
    bets = s2.groupby(["underlying", "per"]).ngroups
    nf = s2.underlying.nunique()
    print(f"  {tag:40s}{len(s):>7d}{R:>7.2f}{lo:>7.2f}{o.mean()*100:>+8.1f}%"
          f"{n_.mean()*100:>+8.1f}%{nf:>6d}{bets:>6d}")
    return dict(R=R, lo=lo, nf=nf, bets=bets)


def attach_skew(d: pd.DataFrame) -> pd.DataFrame:
    """就地补 IV 偏斜（sweep_full 没算）。"""
    near = d.otm.abs() <= 10
    d["_ic"] = np.where(d.call & near, d.iv, np.nan)
    d["_ip"] = np.where((~d.call) & near, d.iv, np.nan)
    agg = d.groupby(["underlying", "date"], observed=True).agg(
        iv_call=("_ic", "median"), iv_put=("_ip", "median")).reset_index()
    agg["iv_skew"] = agg.iv_put - agg.iv_call
    d = d.merge(agg[["underlying", "date", "iv_skew"]],
                on=["underlying", "date"], how="left")
    d.drop(columns=["_ic", "_ip"], inplace=True, errors="ignore")
    return d


def main():
    d = pd.read_pickle(os.path.join(OUT, "sweep_full.pkl"))
    if "iv_skew" not in d.columns:
        d = attach_skew(d)
    puts = d[~d.call].copy()
    # v5 三层
    puts["sk_med"] = puts.groupby("date")["iv_skew"].transform("median")
    v5 = puts[(puts.gap_q == 4) & (puts.d_bs.abs() <= 0.30)
              & (puts.iv_skew < puts.sk_med)].copy()
    print(f"v5 三层池：{len(v5):,} 条   {v5.underlying.nunique()} 标的")

    print()
    print("=" * 112)
    print("一、在 v5 之上再加单个变量（取中位数分档）")
    print("=" * 112)
    print(f"  {'组合':40s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    base = show("v5 三层（基准）", v5)
    cands = [
        ("PB", "pb", "high"), ("PB", "pb", "low"),
        ("ROE", "roe_simple", "high"), ("ROE", "roe_simple", "low"),
        ("净利润增速", "yoy", "high"), ("净利润增速", "yoy", "low"),
        ("绝对价格", "vwap", "low"), ("绝对价格", "vwap", "high"),
        ("PE", "pe", "high"), ("20日动量", "mom20", "low"),
        ("毛利率", "gross_margin", "high"),
    ]
    res = []
    for lab, col, side in cands:
        v = v5[col].replace([np.inf, -np.inf], np.nan)
        med = v.median()
        if not np.isfinite(med):
            continue
        s = v5[v > med] if side == "high" else v5[v <= med]
        r = show(f"+{lab} {'高' if side=='high' else '低'}", s)
        if r:
            res.append(dict(lab=lab, side=side, **r))

    print()
    print("=" * 112)
    print("二、两两组合")
    print("=" * 112)
    print(f"  {'组合':40s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    combos = [
        ("+PB高+ROE高", (v5.pb > v5.pb.median())
         & (v5.roe_simple > v5.roe_simple.median())),
        ("+PB高+净利润增速高", (v5.pb > v5.pb.median())
         & (v5.yoy > v5.yoy.median())),
        ("+PB高+价格低", (v5.pb > v5.pb.median())
         & (v5.vwap <= v5.vwap.median())),
        ("+PB高+ROE高+价格低", (v5.pb > v5.pb.median())
         & (v5.roe_simple > v5.roe_simple.median())
         & (v5.vwap <= v5.vwap.median())),
    ]
    for tag, mask in combos:
        r = show(tag, v5[mask])
        if r:
            res.append(dict(lab=tag, side="", **r))

    print()
    print("=" * 112)
    print("三、结论：哪些值得加")
    print("=" * 112)
    if base and res:
        print(f"  基准 R={base['R']:.2f} 下界 {base['lo']:.2f}  "
              f"下注 {base['bets']}")
        print(f"  {'组合':30s}{'R':>7s}{'下界':>7s}{'下注':>6s}  判定")
        for r in res:
            ok_lo = r["lo"] > base["lo"]
            ok_bets = r["bets"] >= 60
            v = ("✅ 值得" if (ok_lo and ok_bets) else
                 "△ 下界升但样本薄" if ok_lo else "❌ 无提升")
            tag = r["lab"] + (f" {r['side']}" if r["side"] else "")
            print(f"  {tag:30s}{r['R']:>7.2f}{r['lo']:>7.2f}"
                  f"{r['bets']:>6d}  {v}")


if __name__ == "__main__":
    main()
