# -*- coding: utf-8 -*-
"""用 BS 反解的 delta 重跑 v4 核心对比。

为什么必须重跑：
    港交所的 delta 字段与 BS 反解的 delta 相关系数仅 0.62，
    71% 的观测误差 >0.10，绝对误差中位 0.243。
    虽然符号从不相反、两种口径筛出的权证重合 90.5%，
    但 v4 规则完全建立在 delta 筛选上，必须用可复现的口径复核。

BS delta 的定义：
    delta_call = N(d1)
    delta_put  = N(d1) - 1
    用面板里自算的 IV 与 T = dte/365，r = 4%。
    这是可复现的、不依赖发行人报价方法的量。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT
H = 20


def bs_delta(S, K, T, sig, is_call, r=0.04):
    if T <= 0 or sig <= 0 or S <= 0 or K <= 0:
        return np.nan
    sq = sig * math.sqrt(T)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / sq
    return dwcore.ncdf(d1) if is_call else dwcore.ncdf(d1) - 1.0


def day_ret(sub):
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def boot(a, b, n=1200, seed=101):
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
        print(f"  {tag:30s}{len(s):>7d}   样本不足")
        return None
    R = o.mean() / abs(n_.mean())
    bs = boot(o, n_)
    lo = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
    s2 = s[s.und_fwd <= 0].copy()
    s2["per"] = s2.di // H
    print(f"  {tag:30s}{len(s):>7d}{R:>7.2f}{lo:>7.2f}"
          f"{o.mean()*100:>+8.1f}%{n_.mean()*100:>+8.1f}%"
          f"{s2.underlying.nunique():>6d}"
          f"{s2.groupby(['underlying','per']).ngroups:>6d}")
    return dict(R=R, lo=lo, nf=s2.underlying.nunique(),
                bets=s2.groupby(["underlying", "per"]).ngroups)


def main():
    d = pd.read_pickle(os.path.join(OUT, "sweep_warrant.pkl"))
    T = (d.dte / 365).values
    S = d.S.values
    K = d.strike.values
    sig = (d.iv / 100).values
    isc = d.call.values
    d["d_bs"] = np.array([bs_delta(S[i], K[i], T[i], sig[i], bool(isc[i]))
                          for i in range(len(d))])
    print(f"面板 {len(d):,} 条   BS delta 可用 {d.d_bs.notna().sum():,}")

    print()
    print("=" * 104)
    print("一、两种 delta 口径下，|delta| 分档的 R")
    print("=" * 104)
    for col, lab in (("delta", "港交所 delta"), ("d_bs", "BS delta")):
        print(f"\n  【{lab}】")
        print(f"  {'|delta| 区间':30s}{'条数':>7s}{'R':>7s}{'下界':>7s}"
              f"{'方向对':>9s}{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
        puts = d[(~d.call) & (d.gap_q == 4) & d[col].notna()]
        for lo_, hi_ in ((0.15, 0.30), (0.30, 0.45), (0.45, 0.60),
                         (0.60, 0.85)):
            s = puts[puts[col].abs().between(lo_, hi_)]
            if len(s) < 100:
                continue
            show(f"{lo_:.2f}-{hi_:.2f}", s)

    print()
    print("=" * 104)
    print("二、四组对照（BS delta 口径）")
    print("=" * 104)
    print(f"  {'规则':30s}{'条数':>7s}{'R':>7s}{'下界':>7s}"
          f"{'方向对':>9s}{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    puts = d[(~d.call)].copy()
    puts["gq"] = puts.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    a = show("全部认沽", puts)
    b = show("gap 前20%", puts[puts.gq == 4])
    c = show("BS|delta|<=0.30", puts[puts.d_bs.abs() <= 0.30])
    e = show("BS|delta|<=0.30 + gap前20%",
             puts[(puts.d_bs.abs() <= 0.30) & (puts.gq == 4)])
    f = show("BS|delta| 0.15~0.30 + gap前20%",
             puts[(puts.d_bs.abs().between(0.15, 0.30)) & (puts.gq == 4)])

    print()
    print("=" * 104)
    print("三、BS delta 口径下，控制 delta 后 gap 的增量")
    print("=" * 104)
    pool = puts[puts.d_bs.abs().between(0.15, 0.30)].copy()
    pool["gq2"] = pool.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    print(f"  池内全部：", end="")
    rall = show("", pool)
    print(f"  池内 gap 最高：", end="")
    rhi = show("", pool[pool.gq2 == 4])
    if rall and rhi:
        print(f"\n  gap 增量：{(rhi['R']-rall['R'])/rall['R']*100:+.0f}%")

    print()
    print("=" * 104)
    print("四、结论")
    print("=" * 104)
    if e:
        print(f"  BS delta 口径下，两层规则（gap + delta）："
              f"R={e['R']:.2f} [{e['lo']:.2f}]  "
              f"{e['nf']} 标的、{e['bets']} 下注")
        print(f"  港交所 delta 口径同口径对照：R=2.67 [2.15]  22 标的、69 下注")
        print(f"  （港交所 delta 与 BS 相关仅 0.62，故 screen 采用 BS 口径）")
        print(f"\n  {'两种口径结论一致' if e['lo'] > 1.5 else '两种口径差异大，需谨慎'}")
        print(f"  注：此为两层规则（v4）。v5 再加 IV 偏斜后为 R=2.85 [2.19]，"
              f"见 verify_v5.py")


if __name__ == "__main__":
    main()
