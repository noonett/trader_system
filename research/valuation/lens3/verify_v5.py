# -*- coding: utf-8 -*-
"""v5 三层规则的六项验证 + 修一个前视偏差。

规则：
    认沽 + gap 前20% + BS|delta|<=0.30 + IV偏斜 < 中位

前视偏差修正：
    skew.py 里用的是「全样本 IV 偏斜中位数」来分组。
    但实盘时你只知道「当日横截面中位数」。
    本脚本改用逐日中位数，并报两种口径的差异。

六项验证：
    ① 环境依赖（涨市/跌市）
    ② 分月稳定性
    ③ 分段稳定性
    ④ 极值稳健（winsorize）
    ⑤ 剔除检验（逐标的）
    ⑥ 财富自举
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


def boot(a, b, n=1500, seed=131):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def ratio(s):
    o, n_ = day_ret(s[s.und_fwd <= 0]), day_ret(s[s.und_fwd > 0])
    if len(o) < 12 or len(n_) < 10 or n_.mean() >= 0:
        return None
    return dict(R=o.mean() / abs(n_.mean()), a=o, b=n_,
                ra=o.mean(), rb=n_.mean())


def main():
    d = pd.read_pickle(os.path.join(OUT, "crowd.pkl"))
    T = (d.dte / 365).values
    S = d.S.values
    K = d.strike.values
    sig = (d.iv / 100).values
    isc = d.call.values
    d["d_bs"] = np.array([bs_delta(S[i], K[i], T[i], sig[i], bool(isc[i]))
                          for i in range(len(d))])

    mkt = d.groupby("date").und_fwd.median()
    d = d.merge(mkt.rename("mkt").reset_index(), on="date", how="left")
    d["env"] = np.where(d.mkt > 0, "涨市", "跌市")

    puts = d[~d.call].copy()
    # 逐日横截面中位数（修正前视偏差）
    puts["sk_med_d"] = puts.groupby("date")["iv_skew"].transform("median")
    SK_ALL = puts.iv_skew.median()

    base = puts[puts.gap_q == 4].copy()
    l2 = base[base.d_bs.abs() <= 0.30].copy()
    v5_daily = l2[l2.iv_skew < l2.sk_med_d]      # 逐日口径
    v5_all = l2[l2.iv_skew < SK_ALL]             # 全样本口径（旧，含前视）

    print("=" * 100)
    print("零、前视偏差修正")
    print("=" * 100)
    print(f"  全样本偏斜中位 {SK_ALL:+.3f}（旧口径，含前视）")
    r_old = ratio(v5_all)
    r_new = ratio(v5_daily)
    print(f"  旧口径 R = {r_old['R']:.2f}  {len(v5_all):,} 条")
    print(f"  逐日口径 R = {r_new['R']:.2f}  {len(v5_daily):,} 条")
    print(f"  差异 {(r_new['R']-r_old['R'])/r_old['R']*100:+.0f}%")

    rule = v5_daily
    r0 = ratio(rule)
    bs = boot(r0["a"], r0["b"])
    lo, hi = np.percentile(bs, 2.5), np.percentile(bs, 97.5)
    s2 = rule[rule.und_fwd <= 0].copy()
    s2["per"] = s2.di // H
    print()
    print(f"  正式规则（逐日口径）：R={r0['R']:.2f} [{lo:.2f}, {hi:.2f}]  "
          f"{len(rule):,} 条  {s2.underlying.nunique()} 标的  "
          f"{s2.groupby(['underlying','per']).ngroups} 下注")
    print(f"  方向对 {r0['ra']*100:+.1f}%  方向错 {r0['rb']*100:+.1f}%  "
          f"门槛 {100/(1+r0['R']):.1f}%  保守门槛 {100/(1+lo):.1f}%")

    ok = rule[rule.und_fwd <= 0]
    no = rule[rule.und_fwd > 0]

    print()
    print("=" * 100)
    print("① 环境依赖")
    print("=" * 100)
    for env in ("涨市", "跌市"):
        s = ok[ok.env == env]
        g = day_ret(s)
        if len(g) < 15:
            print(f"  {env}  {len(g)} 天，不足")
            continue
        print(f"  {env}  {len(g):>3} 天  {g.mean()*100:+7.1f}%  "
              f"{s.underlying.nunique():>2} 标的  "
              f"{s.groupby(['underlying', s.di // H]).ngroups} 下注")
    u = day_ret(ok[ok.env == "涨市"])
    v = day_ret(ok[ok.env == "跌市"])
    if len(u) > 15 and len(v) > 15:
        print(f"  差 {(u.mean()-v.mean())*100:+.1f}pp   "
              f"{'环境无关' if abs(u.mean()-v.mean()) < 0.15 else '有环境依赖'}")

    print()
    print("=" * 100)
    print("② 分月")
    print("=" * 100)
    mm = ok.assign(m=ok.date.dt.to_period("M")).groupby("m").ret.mean()
    tot = mm.sum()
    print(f"  正收益 {int((mm>0).sum())}/{len(mm)}   "
          f"前3月贡献 {mm.nlargest(3).sum()/tot*100:.0f}%   "
          f"最好 {mm.max()*100:+.0f}%  最差 {mm.min()*100:+.0f}%")
    line = "    "
    for m, x in mm.items():
        line += f"{str(m)[-2:]}月{x*100:+6.0f}%  "
        if len(line) > 84:
            print(line)
            line = "    "
    if line.strip():
        print(line)

    print()
    print("=" * 100)
    print("③ 分段")
    print("=" * 100)
    s = r0["a"].sort_index()
    mid = len(s) // 2
    x, y = s.iloc[:mid], s.iloc[mid:]
    tx = x.mean() / (x.std(ddof=1) / math.sqrt(len(x))) if len(x) > 2 else np.nan
    ty = y.mean() / (y.std(ddof=1) / math.sqrt(len(y))) if len(y) > 2 else np.nan
    print(f"  前半 {x.mean()*100:+7.2f}%(t={tx:+.2f})   "
          f"后半 {y.mean()*100:+7.2f}%(t={ty:+.2f})   "
          f"{'同号' if x.mean()*y.mean() > 0 else '★异号'}")

    print()
    print("=" * 100)
    print("④ 极值稳健")
    print("=" * 100)
    for cap in (0.5, 1.0, 2.0, 5.0):
        a = day_ret(ok.assign(r=ok.ret.clip(-1, cap)))
        b = day_ret(no.assign(r=no.ret.clip(-1, cap)))
        if b.mean() >= 0:
            continue
        R = a.mean() / abs(b.mean())
        print(f"  单日上限 {cap:>3.1f}x：R = {R:.2f}  "
              f"（原始 {r0['R']:.2f}，{(R-r0['R'])/r0['R']*100:+.0f}%）")

    print()
    print("=" * 100)
    print("⑤ 剔除检验（逐个剔掉标的）")
    print("=" * 100)
    firms = ok.underlying.value_counts()
    print(f"  基准 R={r0['R']:.2f}  {s2.underlying.nunique()} 标的")
    print(f"  {'剔除':30s}{'R':>7s}{'变化':>8s}{'剩余标的':>9s}")
    for u_ in firms.index[:12]:
        s3 = rule[rule.underlying != u_]
        r3 = ratio(s3)
        if not r3:
            continue
        chg = (r3["R"] - r0["R"]) / r0["R"] * 100
        nm = str(u_)
        print(f"  {nm:30s}{r3['R']:>7.2f}{chg:>+7.0f}%"
              f"{s3[s3.und_fwd<=0].underlying.nunique():>9d}")
    # 剔掉贡献最大的几家
    top3 = firms.head(3).index.tolist()
    for drop in ([top3[0], top3[1]], top3):
        s3 = rule[~rule.underlying.isin(drop)]
        r3 = ratio(s3)
        if r3:
            print(f"  剔 {'+'.join(drop):28s}{r3['R']:>7.2f}"
                  f"{(r3['R']-r0['R'])/r0['R']*100:>+7.0f}%"
                  f"{s3[s3.und_fwd<=0].underlying.nunique():>9d}")

    print()
    print("=" * 100)
    print("⑥ 财富自举（成本单边 1%）")
    print("=" * 100)
    popt = ok.groupby(ok.di // H).ret.mean().values
    pno = no.groupby(no.di // H).ret.mean().values
    nper = len(popt) + len(pno)
    print(f"  期间数 对 {len(popt)} / 错 {len(pno)}")
    print(f"  {'p':>5s}{'5%':>11s}{'中位':>10s}{'95%':>11s}{'正收益概率':>11s}")
    for pp in (0.45, 0.50, 0.55, 0.60):
        rng = np.random.default_rng(137)
        fin = []
        for _ in range(1500):
            w = 1.0
            for _ in range(nper):
                q = (popt[rng.integers(0, len(popt))] if rng.random() < pp
                     else pno[rng.integers(0, len(pno))])
                w *= (1 + q - 0.02)
                if w <= 0:
                    w = 0
                    break
            fin.append(w)
        f = np.array(fin)
        print(f"  {pp*100:>4.0f}%{np.percentile(f,5):>10.2f}x"
              f"{np.median(f):>9.2f}x{np.percentile(f,95):>10.2f}x"
              f"{(f>1).mean()*100:>10.0f}%")

    print()
    print("  凯利（R=%.2f）" % r0["R"])
    for pp in (0.45, 0.50, 0.55):
        f_ = pp - (1 - pp) / r0["R"]
        print(f"    p={pp*100:.0f}%  凯利 {max(f_,0)*100:.0f}%  "
              f"1/4 凯利 {max(f_,0)*25:.1f}%")


if __name__ == "__main__":
    main()
