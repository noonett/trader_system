# -*- coding: utf-8 -*-
"""IV 偏斜作为第三层：与 delta 是否正交，能否叠加。

发现（crowding.py）：
    在「认沽 + gap 前20%」的底层上，按 IV 偏斜（认沽IV − 认购IV）分组：
        偏斜高（认沽已被买贵）：R = 1.07 [0.86]，不显著
        偏斜低（认沽还便宜）：  R = 2.01 [1.52]，显著
    极端组：最高 10% R=0.81，最低 10% R=1.92。
    但单独用偏斜选券（不叠加 gap）时，低组只有 R=1.18 [0.99]，不显著。

要回答：
    ① 偏斜与 delta 是否正交？若正交，可做三层
    ② 三层叠加后 R 多少、样本还剩多少
    ③ 是否只是因为偏斜与 gap 相关（重复计算）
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
    return 0.5 * (1 + math.erf(d1 / math.sqrt(2))) if is_call else \
        0.5 * (1 + math.erf(d1 / math.sqrt(2))) - 1


def day_ret(sub):
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def boot(a, b, n=1200, seed=127):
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
        print(f"  {tag:38s}{len(s):>7d}   样本不足")
        return None
    R = o.mean() / abs(n_.mean())
    b = boot(o, n_)
    lo = np.percentile(b, 2.5) if len(b) > 100 else np.nan
    s2 = s[s.und_fwd <= 0].copy()
    s2["per"] = s2.di // H
    print(f"  {tag:38s}{len(s):>7d}{R:>7.2f}{lo:>7.2f}{o.mean()*100:>+8.1f}%"
          f"{n_.mean()*100:>+8.1f}%{s2.underlying.nunique():>6d}"
          f"{s2.groupby(['underlying','per']).ngroups:>6d}")
    return dict(R=R, lo=lo, nf=s2.underlying.nunique(),
                bets=s2.groupby(["underlying", "per"]).ngroups)


def main():
    d = pd.read_pickle(os.path.join(OUT, "crowd.pkl"))
    T = (d.dte / 365).values
    S = d.S.values
    K = d.strike.values
    sig = (d.iv / 100).values
    isc = d.call.values
    d["d_bs"] = np.array([bs_delta(S[i], K[i], T[i], sig[i], bool(isc[i]))
                          for i in range(len(d))])

    puts = d[~d.call].copy()
    print(f"认沽 {len(puts):,} 条  {puts.underlying.nunique()} 标的")

    print()
    print("=" * 112)
    print("一、偏斜与 delta、gap 的相关性（逐日秩相关）")
    print("=" * 112)
    for c, lab in (("d_bs", "BS delta"), ("gap", "gap"), ("pcr_turn", "成交比")):
        ics = []
        for _, g in puts.groupby("date"):
            ok = g.iv_skew.notna() & g[c].notna()
            if ok.sum() < 20:
                continue
            x = pd.Series(g.iv_skew[ok]).rank().values
            y = pd.Series(g[c][ok]).rank().values
            if x.std() and y.std():
                ics.append(np.corrcoef(x, y)[0, 1])
        if ics:
            print(f"  IV 偏斜 与 {lab:10s} 相关 {np.mean(ics):+.3f}")

    print()
    print("=" * 112)
    print("二、逐层叠加（每层都取「低」侧）")
    print("=" * 112)
    print(f"  {'组合':38s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    base = puts[puts.gap_q == 4].copy()
    sk_med = puts.iv_skew.median()
    show("① gap 前20%", base)
    show("② +BS|delta|<=0.30", base[base.d_bs.abs() <= 0.30])
    show("③ +偏斜<中位", base[base.iv_skew < sk_med])
    show("④ ②+③（三层）",
         base[(base.d_bs.abs() <= 0.30) & (base.iv_skew < sk_med)])
    print()
    show("⑤ 对照：只 delta（不用偏斜）", base[base.d_bs.abs() <= 0.30])

    print()
    print("=" * 112)
    print("三、偏斜分档（在 delta 已筛过的池里）")
    print("=" * 112)
    pool = base[base.d_bs.abs() <= 0.30].copy()
    print(f"  池：gap前20% + BS|δ|<=0.30   {len(pool):,} 条  "
          f"{pool.underlying.nunique()} 标的")
    pool["sq"] = pd.qcut(pool.iv_skew, 4, labels=["最便宜", "偏便宜",
                                                  "偏贵", "最贵"])
    print(f"\n  {'偏斜分档':38s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    for q in ["最便宜", "偏便宜", "偏贵", "最贵"]:
        show(f"IV偏斜 {q}", pool[pool.sq == q])

    print()
    print("=" * 112)
    print("四、结论")
    print("=" * 112)
    r2 = None
    r4 = None
    for tag, s in (("__r2", base[base.d_bs.abs() <= 0.30]),
                   ("__r4", base[(base.d_bs.abs() <= 0.30)
                                 & (base.iv_skew < sk_med)])):
        pass
    a2 = day_ret(base[base.d_bs.abs() <= 0.30])
    b2 = day_ret(base[base.d_bs.abs() <= 0.30][
        base[base.d_bs.abs() <= 0.30].und_fwd > 0])
    a2 = day_ret(base[(base.d_bs.abs() <= 0.30)
                      & (base.und_fwd <= 0)])
    r2 = a2.mean() / abs(b2.mean())
    p4 = base[(base.d_bs.abs() <= 0.30) & (base.iv_skew < sk_med)]
    a4 = day_ret(p4[p4.und_fwd <= 0])
    b4 = day_ret(p4[p4.und_fwd > 0])
    r4 = a4.mean() / abs(b4.mean()) if b4.mean() < 0 else np.nan
    print(f"  delta 两层：R = {r2:.2f}")
    print(f"  加偏斜三层：R = {r4:.2f}   变化 {(r4-r2)/r2*100:+.0f}%")


if __name__ == "__main__":
    main()
