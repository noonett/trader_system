# -*- coding: utf-8 -*-
"""v3 规则（PB>=2.5 且盈利为正）的完整验证。

前几版规则都通过过的六道检验，这一版还没做：
    ① 环境依赖：涨市/跌市是否都成立
    ② 分月稳定性：正收益月份数、前 3 月贡献
    ③ 分段稳定性：前半 vs 后半
    ④ 极值稳健：winsorize 后 R 变化
    ⑤ 财富自举：不同方向准确率下的中位财富
    ⑥ 涨停/跌停式异常：单日收益是否有极端值主导
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20


def prep() -> pd.DataFrame:
    eq = pd.read_pickle(os.path.join(OUT, "panel_fix_h20.pkl"))
    eq["date"] = pd.to_datetime(eq.date)
    uv = pd.read_pickle(os.path.join(OUT, "uv_core.pkl"))
    uv["date"] = pd.to_datetime(uv.date)
    eq = eq.merge(uv[["underlying", "date", "S"]], on=["underlying", "date"],
                  how="left")
    fin = pd.read_pickle(os.path.join(OUT, "fin_ttm.pkl"))
    fin = fin.rename(columns={"code": "underlying", "avail": "date"})
    fin = fin.sort_values("date").drop_duplicates(["underlying", "date"],
                                                  keep="last")
    eq = eq.sort_values("date")
    eq = pd.merge_asof(eq, fin[["underlying", "date", "eps_ttm", "bps"]],
                       on="date", by="underlying", direction="backward")
    eq["pb"] = eq.S / eq.bps
    eq["ep"] = eq.eps_ttm / eq.S
    mkt = eq.groupby("date").und_fwd.median()
    eq = eq.merge(mkt.rename("mkt").reset_index(), on="date", how="left")
    eq["env"] = np.where(eq.mkt > 0, "涨市", "跌市")
    return eq


def boot(a, b, n=2000, seed=29):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def pair(s):
    ok = s[s.und_fwd <= 0]
    no = s[s.und_fwd > 0]
    return (ok.groupby("date").ret.mean(), no.groupby("date").ret.mean(), ok)


def main():
    d = prep()
    rule = d[(~d.call) & (d.gap_q == 4) & (d.pb >= 2.5) & (d.ep > 0)].copy()
    a, b, ok = pair(rule)
    R = a.mean() / abs(b.mean())
    print(f"规则样本 {len(rule):,}  方向对 {len(a)} 天 / 方向错 {len(b)} 天")
    print(f"R = {R:.2f}   方向对 {a.mean()*100:+.1f}%   方向错 {b.mean()*100:+.1f}%")

    print()
    print("=" * 94)
    print("① 环境依赖")
    print("=" * 94)
    print(f"  {'环境':8s}{'天数':>6s}{'方向对收益':>12s}{'标的':>6s}")
    for env in ("涨市", "跌市"):
        s = ok[ok.env == env]
        if len(s) < 20:
            print(f"  {env:8s} 样本 {len(s)}，不足")
            continue
        g = s.groupby("date").ret.mean()
        print(f"  {env:8s}{len(g):>6d}{g.mean()*100:>+11.1f}%"
              f"{s.underlying.nunique():>6d}")
    u = ok[ok.env == "涨市"].groupby("date").ret.mean()
    v = ok[ok.env == "跌市"].groupby("date").ret.mean()
    if len(u) > 15 and len(v) > 15:
        print(f"\n  两面差异 {(u.mean()-v.mean())*100:+.1f}pp   "
              f"{'环境无关' if abs(u.mean()-v.mean()) < 0.10 else '有环境依赖'}")

    print()
    print("=" * 94)
    print("② 分月稳定性")
    print("=" * 94)
    mm = ok.assign(m=ok.date.dt.to_period("M")).groupby("m").ret.mean()
    tot = mm.sum()
    top3 = mm.nlargest(3).sum() / tot * 100 if abs(tot) > 1e-9 else np.nan
    print(f"  正收益月份 {int((mm>0).sum())}/{len(mm)}   "
          f"前3月贡献 {top3:.0f}%   最好 {mm.max()*100:+.0f}%   "
          f"最差 {mm.min()*100:+.0f}%")
    line = "    "
    for m, v_ in mm.items():
        line += f"{str(m)[-2:]}月{v_*100:+6.0f}%  "
        if len(line) > 84:
            print(line)
            line = "    "
    if line.strip():
        print(line)

    print()
    print("=" * 94)
    print("③ 分段稳定性")
    print("=" * 94)
    s = a.sort_index()
    mid = len(s) // 2
    x, y = s.iloc[:mid], s.iloc[mid:]
    tx = x.mean() / (x.std(ddof=1) / math.sqrt(len(x))) if len(x) > 2 else np.nan
    ty = y.mean() / (y.std(ddof=1) / math.sqrt(len(y))) if len(y) > 2 else np.nan
    print(f"  前半 {x.mean()*100:+7.2f}%(t={tx:+.2f})   "
          f"后半 {y.mean()*100:+7.2f}%(t={ty:+.2f})   "
          f"{'同号' if x.mean()*y.mean() > 0 else '★异号'}")

    print()
    print("=" * 94)
    print("④ 极值稳健")
    print("=" * 94)
    for cap in (1.0, 2.0, 5.0):
        ra = ok.assign(r=ok.ret.clip(-1, cap)).groupby("date").r.mean()
        rn = rule[rule.und_fwd > 0].assign(
            r=rule[rule.und_fwd > 0].ret.clip(-1, cap)).groupby("date").r.mean()
        if len(ra) < 10 or len(rn) < 8 or rn.mean() >= 0:
            continue
        Rc = ra.mean() / abs(rn.mean())
        print(f"  单日收益上限 {cap:.0f}x：R = {Rc:.2f}  "
              f"（原始 {R:.2f}，变化 {(Rc-R)/R*100:+.0f}%）")

    print()
    print("=" * 94)
    print("⑤ 财富自举（成本单边 1%）")
    print("=" * 94)
    popt = ok.groupby(ok.di // H).ret.mean().values
    pno = rule[rule.und_fwd > 0].groupby(
        rule[rule.und_fwd > 0].di // H).ret.mean().values
    n_per = len(popt) + len(pno)
    print(f"  期间数 对 {len(popt)} / 错 {len(pno)}")
    print(f"  {'p':>5s}{'5%':>11s}{'中位':>10s}{'95%':>11s}{'正收益概率':>11s}")
    for pp in (0.50, 0.55, 0.60, 0.65):
        rng = np.random.default_rng(37)
        fin = []
        for _ in range(1500):
            w = 1.0
            for _ in range(n_per):
                if rng.random() < pp:
                    r = popt[rng.integers(0, len(popt))]
                else:
                    r = pno[rng.integers(0, len(pno))]
                w *= (1 + r - 0.02)
                if w <= 0:
                    w = 0
                    break
            fin.append(w)
        f = np.array(fin)
        print(f"  {pp*100:>4.0f}%{np.percentile(f,5):>10.2f}x"
              f"{np.median(f):>9.2f}x{np.percentile(f,95):>10.2f}x"
              f"{(f>1).mean()*100:>10.0f}%")

    print()
    print("=" * 94)
    print("⑥ 极端收益主导检查")
    print("=" * 94)
    r = ok.ret
    print(f"  单日组合收益：中位 {r.median()*100:+.1f}%  "
          f"均值 {r.mean()*100:+.1f}%")
    print(f"  最大 {r.max()*100:+.0f}%   最小 {r.min()*100:+.0f}%")
    srt = r.sort_values(ascending=False)
    top5 = srt.head(max(int(len(srt)*0.05), 3)).sum()
    print(f"  前 5% 的观测贡献 {top5/ r.sum()*100:.0f}% 的总收益"
          f"  {'⚠ 高度集中' if top5/r.sum() > 0.5 else '分散'}")

    print()
    print("=" * 94)
    print("凯利")
    print("=" * 94)
    for pp in (0.50, 0.55, 0.60):
        f = pp - (1 - pp) / R
        print(f"  p={pp*100:.0f}%  R={R:.2f}  →  凯利 {max(f,0)*100:.0f}%  "
              f"（1/4 凯利 {max(f,0)*25:.1f}%）")


if __name__ == "__main__":
    main()
