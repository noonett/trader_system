# -*- coding: utf-8 -*-
"""|delta|<=0.30 规则的完整验证与警惕点。

发现：
    在「认沽 + gap 前20%」的底层上，加 |delta|<=0.30 把 R 从 1.35 提到 2.69，
    而加 PB>=2.5 只到 2.92（边际仅 +8.5%）。基本面贡献很小。

必须警惕的地方：
    ① 深度价外权证到期归零概率高，20 日窗口可能低估真实亏损
       实测「方向错」只亏 18.6%，但深度价外权证错了应该接近归零
       —— 因为 20 天内不会跌到零，持有到期的损失是累计的
    ② |delta| 小 = 权证便宜，可能与「绝对价格低」高度相关
       那样它就不是新信息，而是「买仙证」的另一种说法
    ③ 深度价外权证的流动性差，可能根本买不到
    ④ 20 日到期权证与 200 日到期权证不能用同一个 delta 门槛

本脚本：
    ① 六项检验（环境/分月/分段/极值/集中度/剔除）
    ② 与「绝对价格低」的对照，看是不是同一件事
    ③ 按剩余期限分组，看是否只在某一期限有效
    ④ 财富自举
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


def boot(a, b, n=1500, seed=83):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def main():
    d = pd.read_pickle(os.path.join(OUT, "sweep_warrant.pkl"))
    d["otm_abs"] = d.otm_abs.abs()
    mkt = d.groupby("date").und_fwd.median()
    d = d.merge(mkt.rename("mkt").reset_index(), on="date", how="left")
    d["env"] = np.where(d.mkt > 0, "涨市", "跌市")

    base = d[(~d.call) & (d.gap_q == 4)].copy()
    rule = base[base.delta.abs() <= 0.30].copy()
    ok = rule[rule.und_fwd <= 0]
    no = rule[rule.und_fwd > 0]
    a, b = day_ret(ok), day_ret(no)
    R = a.mean() / abs(b.mean())
    print(f"规则：认沽 + gap前20% + |delta|<=0.30")
    print(f"  {len(rule):,} 条  {rule.underlying.nunique()} 标的  "
          f"方向对 {len(a)} 天 / 错 {len(b)} 天")
    print(f"  R = {R:.2f}   对 {a.mean()*100:+.1f}%   错 {b.mean()*100:+.1f}%")

    print()
    print("=" * 96)
    print("① 环境依赖")
    print("=" * 96)
    for env in ("涨市", "跌市"):
        s = ok[ok.env == env]
        g = day_ret(s)
        if len(g) < 15:
            print(f"  {env}: 样本 {len(g)} 天，不足")
            continue
        print(f"  {env}  {len(g)} 天  {g.mean()*100:+.1f}%  "
              f"{s.underlying.nunique()} 标的")
    u = day_ret(ok[ok.env == "涨市"])
    v = day_ret(ok[ok.env == "跌市"])
    if len(u) > 15 and len(v) > 15:
        print(f"  差 {(u.mean()-v.mean())*100:+.1f}pp")

    print()
    print("=" * 96)
    print("② 分月")
    print("=" * 96)
    mm = ok.assign(m=ok.date.dt.to_period("M")).groupby("m").ret.mean()
    print(f"  正收益 {int((mm>0).sum())}/{len(mm)}   "
          f"前3月贡献 {mm.nlargest(3).sum()/mm.sum()*100:.0f}%   "
          f"最好 {mm.max()*100:+.0f}%  最差 {mm.min()*100:+.0f}%")
    line = "    "
    for m, x in mm.items():
        line += f"{str(m)[-2:]}月{x*100:+6.0f}%  "
        if len(line) > 82:
            print(line)
            line = "    "
    if line.strip():
        print(line)

    print()
    print("=" * 96)
    print("③ 分段 + ④ 极值")
    print("=" * 96)
    s = a.sort_index()
    mid = len(s) // 2
    x, y = s.iloc[:mid], s.iloc[mid:]
    print(f"  前半 {x.mean()*100:+7.2f}%   后半 {y.mean()*100:+7.2f}%   "
          f"{'同号' if x.mean()*y.mean() > 0 else '★异号'}")
    for cap in (1.0, 2.0):
        ra = day_ret(ok.assign(r=ok.ret.clip(-1, cap)))
        rn = day_ret(no.assign(r=no.ret.clip(-1, cap)))
        if rn.mean() >= 0:
            continue
        print(f"  单日上限 {cap:.0f}x：R = {ra.mean()/abs(rn.mean()):.2f}")

    print()
    print("=" * 96)
    print("⑤ 警惕点一：是不是只是「买便宜的权证」")
    print("=" * 96)
    print(f"  |delta| 与 vwap 的相关："
          f"{base[['delta','vwap']].assign(x=base.delta.abs()).x.corr(base.vwap):+.3f}")
    print(f"\n  {'规则':30s}{'R':>7s}{'下界':>7s}{'标的':>6s}{'下注':>6s}")
    for tag, s2 in (
            ("|delta|<=0.30", base[base.delta.abs() <= 0.30]),
            ("vwap<=中位", base[base.vwap <= base.vwap.median()]),
            ("两者都满足", base[(base.delta.abs() <= 0.30)
                            & (base.vwap <= base.vwap.median())]),
            ("只满足vwap低", base[(base.delta.abs() > 0.30)
                             & (base.vwap <= base.vwap.median())])):
        o, n_ = day_ret(s2[s2.und_fwd <= 0]), day_ret(s2[s2.und_fwd > 0])
        if len(o) < 12 or len(n_) < 10 or n_.mean() >= 0:
            print(f"  {tag:30s}  样本不足")
            continue
        bs = boot(o, n_)
        lo = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
        s3 = s2[s2.und_fwd <= 0].copy()
        s3["per"] = s3.di // H
        print(f"  {tag:30s}{o.mean()/abs(n_.mean()):>7.2f}{lo:>7.2f}"
              f"{s3.underlying.nunique():>6d}"
              f"{s3.groupby(['underlying','per']).ngroups:>6d}")

    print()
    print("=" * 96)
    print("⑥ 警惕点二：按剩余期限分组")
    print("=" * 96)
    print(f"  {'DTE 区间':14s}{'条数':>7s}{'R':>7s}{'对':>9s}{'错':>9s}{'标的':>6s}")
    for lo_, hi_ in ((25, 60), (61, 120), (121, 250), (251, 999)):
        s2 = rule[rule.dte.between(lo_, hi_)]
        o, n_ = day_ret(s2[s2.und_fwd <= 0]), day_ret(s2[s2.und_fwd > 0])
        if len(o) < 12 or len(n_) < 10 or n_.mean() >= 0:
            print(f"  {lo_}-{hi_} 天      {len(s2):>7d}  样本不足")
            continue
        print(f"  {lo_}-{hi_} 天      {len(s2):>7d}"
              f"{o.mean()/abs(n_.mean()):>7.2f}{o.mean()*100:>+8.1f}%"
              f"{n_.mean()*100:>+8.1f}%{s2.underlying.nunique():>6d}")

    print()
    print("=" * 96)
    print("⑦ 警惕点三：赔率的真实分布")
    print("=" * 96)
    r = ok.ret
    print(f"  方向对时的收益分布：")
    for q in (0.05, 0.25, 0.5, 0.75, 0.95):
        print(f"    {int(q*100):>2d}% 位：{r.quantile(q)*100:>+7.1f}%")
    print(f"    均值 {r.mean()*100:+.1f}%   亏损占比 {(r<0).mean()*100:.0f}%")
    print(f"  方向错时的收益分布：")
    rn = no.ret
    print(f"    均值 {rn.mean()*100:+.1f}%   亏超 50% 占比 {(rn<-0.5).mean()*100:.0f}%"
          f"   亏超 80% 占比 {(rn<-0.8).mean()*100:.0f}%")

    print()
    print("=" * 96)
    print("⑧ 财富自举（成本单边 1%）")
    print("=" * 96)
    popt = ok.groupby(ok.di // H).ret.mean().values
    pno = no.groupby(no.di // H).ret.mean().values
    nper = len(popt) + len(pno)
    print(f"  期间数 对 {len(popt)} / 错 {len(pno)}")
    print(f"  {'p':>5s}{'5%':>11s}{'中位':>10s}{'95%':>11s}{'正收益概率':>11s}")
    for pp in (0.45, 0.50, 0.55, 0.60):
        rng = np.random.default_rng(91)
        fin = []
        for _ in range(1500):
            w = 1.0
            for _ in range(nper):
                if rng.random() < pp:
                    q_ = popt[rng.integers(0, len(popt))]
                else:
                    q_ = pno[rng.integers(0, len(pno))]
                w *= (1 + q_ - 0.02)
                if w <= 0:
                    w = 0
                    break
            fin.append(w)
        f = np.array(fin)
        print(f"  {pp*100:>4.0f}%{np.percentile(f,5):>10.2f}x"
              f"{np.median(f):>9.2f}x{np.percentile(f,95):>10.2f}x"
              f"{(f>1).mean()*100:>10.0f}%")

    print()
    print("  凯利（R=%.2f）" % R)
    for pp in (0.45, 0.50, 0.55):
        f_ = pp - (1 - pp) / R
        print(f"    p={pp*100:.0f}%  凯利 {max(f_,0)*100:.0f}%  "
              f"1/4 凯利 {max(f_,0)*25:.1f}%")


if __name__ == "__main__":
    main()
