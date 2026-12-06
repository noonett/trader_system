# -*- coding: utf-8 -*-
"""认购侧的三层对称检验：为什么认购一直没有规则，是真没有还是没测对。

背景：
    之前对认购的结论都是「无有效规则」，但只用过 PB 阈值和 ROE 分层，
    从没把 delta + gap + 偏斜 这三层套到认购上。
    而认沽侧的三层（gap 前20% + BS|delta|<=0.30 + IV偏斜<中位）得到 R=2.85。

对称设计：
    gap      —— 对认购同样适用（权证定价便宜）
    delta    —— 认购的 BS delta 是正数，深度价外同样意味着 |delta| 小
    偏斜     —— 方向要反过来：偏斜 = 认沽 IV − 认购 IV，
                偏斜高 = 认购便宜 = 认购的保险没人抢
                所以认购应该选偏斜「高」的一侧（认沽选「低」）

本脚本：
    ① 认购的 delta 分档
    ② 认购的三层叠加（偏斜取高侧）
    ③ 与认沽侧的同口径对照
    ④ 若认购无效，判断是哪一层失效
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20


def bs_delta(S, K, T, sig, is_call, r=0.04):
    if T <= 0 or sig <= 0 or S <= 0 or K <= 0:
        return np.nan
    sq = sig * math.sqrt(T)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / sq
    nd = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
    return nd if is_call else nd - 1


def day_ret(sub):
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def boot(a, b, n=1200, seed=139):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def show(tag, s, is_call=True):
    o = day_ret(s[s.und_fwd > 0]) if is_call else day_ret(s[s.und_fwd <= 0])
    n_ = day_ret(s[s.und_fwd <= 0]) if is_call else day_ret(s[s.und_fwd > 0])
    if len(o) < 12 or len(n_) < 10 or n_.mean() >= 0:
        print(f"  {tag:34s}{len(s):>7d}   样本不足")
        return None
    R = o.mean() / abs(n_.mean())
    b = boot(o, n_)
    lo = np.percentile(b, 2.5) if len(b) > 100 else np.nan
    s2 = s[(s.und_fwd > 0) if is_call else (s.und_fwd <= 0)].copy()
    s2["per"] = s2.di // H
    print(f"  {tag:34s}{len(s):>7d}{R:>7.2f}{lo:>7.2f}{o.mean()*100:>+8.1f}%"
          f"{n_.mean()*100:>+8.1f}%{s2.underlying.nunique():>6d}"
          f"{s2.groupby(['underlying','per']).ngroups:>6d}")
    return dict(R=R, lo=lo)


def main():
    d = pd.read_pickle(os.path.join(OUT, "crowd.pkl"))
    T = (d.dte / 365).values
    S = d.S.values
    K = d.strike.values
    sig = (d.iv / 100).values
    isc = d.call.values
    d["d_bs"] = np.array([bs_delta(S[i], K[i], T[i], sig[i], bool(isc[i]))
                          for i in range(len(d))])

    # 认购的当日偏斜中位（在认购池里算）
    calls = d[d.call].copy()
    calls["sk_med"] = calls.groupby("date")["iv_skew"].transform("median")
    puts = d[~d.call].copy()
    puts["sk_med"] = puts.groupby("date")["iv_skew"].transform("median")
    print(f"认购 {len(calls):,} 条 {calls.underlying.nunique()} 标的   "
          f"认沽 {len(puts):,} 条 {puts.underlying.nunique()} 标的")

    print()
    print("=" * 108)
    print("一、认购的 |delta| 分档（gap 前20% 底层）")
    print("=" * 108)
    print(f"  {'区间':34s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    cb = calls[calls.gap_q == 4]
    show("gap 前20%（不分 delta）", cb)
    for lo_, hi_ in ((0.15, 0.30), (0.30, 0.45), (0.45, 0.60),
                     (0.60, 0.85)):
        show(f"|delta| {lo_:.2f}-{hi_:.2f}",
             cb[cb.d_bs.abs().between(lo_, hi_)])

    print()
    print("=" * 108)
    print("二、认购三层叠加（偏斜取「高」侧，因为偏斜高 = 认购便宜）")
    print("=" * 108)
    print(f"  {'组合':34s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    show("① gap 前20%", cb)
    show("② +BS|delta|<=0.30", cb[cb.d_bs.abs() <= 0.30])
    show("③ +偏斜>中位", cb[cb.iv_skew > cb.sk_med])
    show("④ ②+③ 三层",
         cb[(cb.d_bs.abs() <= 0.30) & (cb.iv_skew > cb.sk_med)])

    print()
    print("=" * 108)
    print("三、认购四层对照（补上波动率）")
    print("=" * 108)
    print(f"  {'组合':34s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    p4 = cb[(cb.d_bs.abs() <= 0.30) & (cb.iv_skew > cb.sk_med)]
    show("③ 三层", p4)
    show("④ 三层 + rv20>中位", p4[p4.rv20 > p4.rv20.median()])
    show("④ 三层 + rv20<中位", p4[p4.rv20 <= p4.rv20.median()])
    show("④ 三层 + 价内外<中位", p4[p4.otm.abs() < p4.otm.abs().median()])

    print()
    print("=" * 108)
    print("四、认购偏斜四档（在 delta 筛过的池里）")
    print("=" * 108)
    pool = cb[cb.d_bs.abs() <= 0.30].copy()
    if len(pool) > 200:
        pool["sq"] = pd.qcut(pool.iv_skew, 4,
                             labels=["最贵", "偏贵", "偏便宜", "最便宜"])
        for q in ["最贵", "偏贵", "偏便宜", "最便宜"]:
            show(f"认购 IV偏斜 {q}", pool[pool.sq == q])

    print()
    print("=" * 108)
    print("五、与认沽侧同口径对照")
    print("=" * 108)
    print(f"  {'品种 组合':34s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    pb = puts[puts.gap_q == 4]
    show("认沽 三层（偏斜取低）",
         pb[(pb.d_bs.abs() <= 0.30) & (pb.iv_skew < pb.sk_med)], is_call=False)
    show("认购 三层（偏斜取高）", p4, is_call=True)

    print()
    print("=" * 108)
    print("六、认购侧到底哪一层失效")
    print("=" * 108)
    for tag, s, ic in (("gap 前20%", cb, True),
                       ("+|delta|<=0.30", cb[cb.d_bs.abs() <= 0.30], True),
                       ("+偏斜(高)", cb[cb.iv_skew > cb.sk_med], True),
                       ("认沽 gap 前20%", pb, False),
                       ("认沽 +|delta|<=0.30",
                        pb[pb.d_bs.abs() <= 0.30], False),
                       ("认沽 +偏斜(低)",
                        pb[pb.iv_skew < pb.sk_med], False)):
        r = show(tag, s, is_call=ic)
        if r:
            print(f"      → {'有效' if r['lo'] > 1 else '不显著'}")


if __name__ == "__main__":
    main()
