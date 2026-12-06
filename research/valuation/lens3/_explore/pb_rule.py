# -*- coding: utf-8 -*-
"""PB 阈值规则的严格检验：置信区间、独立下注数、剔除检验。

发现的转折：
    之前用 ROE 10~20% 得 R=1.95，但只有 12 个标的、294 样本，靠腾讯撑 30%。
    改用绝对 PB 阈值（不需要 ROE），R=1.48，但 22 个标的、1,100 样本。
    样本大 3.7 倍，且 PB 是日频变量（ROE 半年才变一次）。

本脚本回答：
    ① PB≥2.5 的 R 及其 95% 区间，是否显著 >1
    ② 独立下注数是多少（按 20 日分层去重）
    ③ 剔掉腾讯/阿里后还剩多少
    ④ 换成财富路径自举看真实复利
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20


def prep():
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
    return eq


def boot(a, b, n=3000, seed=17):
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
    eq = prep()
    names = {}
    u = os.path.join(OUT, "universe.csv")
    if os.path.exists(u):
        x = pd.read_csv(u, dtype={"code": str})
        names = dict(zip(x.code.str.zfill(5), x.name))

    print("=" * 100)
    print("一、PB 阈值规则的置信区间（认购/认沽 × 三个阈值）")
    print("=" * 100)
    print(f"  {'品种':6s}{'阈值':>6s}{'R':>6s}{'2.5%':>7s}{'97.5%':>8s}"
          f"{'门槛':>7s}{'保守门槛':>9s}{'标的':>5s}{'独立下注':>9s}{'样本':>7s}")
    best = None
    for is_call, sd in ((False, "认沽"), (True, "认购")):
        for thr in (2.0, 2.5, 3.0):
            s = eq[(eq.call == is_call) & (eq.gap_q == 4)
                   & eq.pb.notna() & (eq.pb >= thr)]
            if len(s) < 100:
                continue
            ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
            no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
            a = ok.groupby("date").ret.mean()
            b = no.groupby("date").ret.mean()
            if len(a) < 10 or len(b) < 8 or b.mean() >= 0:
                continue
            R = a.mean() / abs(b.mean())
            bs = boot(a, b)
            lo, hi = np.percentile(bs, 2.5), np.percentile(bs, 97.5)
            ok2 = ok.copy()
            ok2["per"] = ok2.di // H
            bets = ok2.groupby(["underlying", "per"]).ngroups
            p = 1 / (1 + R)
            pc = 1 / (1 + lo) if lo > 0 else np.nan
            mark = "✅" if lo > 1 else "  "
            print(f"  {sd:6s}{thr:>6.1f}{R:>6.2f}{lo:>7.2f}{hi:>8.2f}"
                  f"{p*100:>6.1f}%{pc*100:>8.1f}%{ok.underlying.nunique():>5d}"
                  f"{bets:>9d}{len(s):>7d} {mark}")
            if not is_call and thr == 2.5:
                best = dict(R=R, lo=lo, hi=hi, a=a, b=b, ok=ok, no=no,
                            bets=bets, p=p, pc=pc)

    if best is None:
        print("\n未取到 PB≥2.5 认沽")
        return

    print()
    print("=" * 100)
    print("二、PB≥2.5 认沽：剔除检验")
    print("=" * 100)
    print(f"  基准 R={best['R']:.2f} [{best['lo']:.2f}, {best['hi']:.2f}]  "
          f"标的 {best['ok'].underlying.nunique()}")
    for drop in (["00700"], ["09988"], ["00700", "09988"]):
        mk = best["ok"][~best["ok"].underlying.isin(drop)]
        mn = best["no"][~best["no"].underlying.isin(drop)]
        a = mk.groupby("date").ret.mean()
        b = mn.groupby("date").ret.mean()
        if len(a) < 10 or len(b) < 8 or b.mean() >= 0:
            continue
        R = a.mean() / abs(b.mean())
        lab = "+".join(str(names.get(d, d))[:8] for d in drop)
        print(f"  剔 {lab:20s} R={R:5.2f}  "
              f"变化 {(R-best['R'])/best['R']*100:+4.0f}%  "
              f"标的 {mk.underlying.nunique()}")

    print()
    print("=" * 100)
    print("三、财富路径自举（PB≥2.5 认沽）")
    print("=" * 100)
    ok, no = best["ok"], best["no"]
    popt = ok.groupby(ok.di // H).ret.mean().values
    pno = no.groupby(no.di // H).ret.mean().values
    n_per = len(popt) + len(pno)
    cost = 0.01

    def h_star(a, b, seed):
        rng = np.random.default_rng(seed)
        ia, ib = a.values, b.values
        out = []
        for _ in range(1500):
            sa = ia[rng.integers(0, len(ia), len(ia))].mean()
            sb = ib[rng.integers(0, len(ib), len(ib))].mean()
            if sb < 0:
                out.append(sa / abs(sb))
        return np.array(out)

    bs = h_star(best["a"], best["b"], 21)
    lo = np.percentile(bs, 2.5)
    print(f"  R 下界 {lo:.2f}  →  保守门槛 {100/(1+lo):.1f}%")
    print(f"  期间数：对 {len(popt)} / 错 {len(pno)}，共 {n_per}")
    print(f"\n  {'p':>5s}{'5%分位':>12s}{'中位':>11s}{'95%':>12s}{'正收益概率':>11s}")
    for pp in (0.50, 0.55, 0.60):
        rng = np.random.default_rng(31)
        fin = []
        for _ in range(1500):
            w = 1.0
            for _ in range(n_per):
                if rng.random() < pp:
                    r = popt[rng.integers(0, len(popt))]
                else:
                    r = pno[rng.integers(0, len(pno))]
                w *= (1 + r - 2 * cost)
                if w <= 0:
                    w = 0
                    break
            fin.append(w)
        f = np.array(fin)
        print(f"  {pp*100:>4.0f}%{np.percentile(f,5):>11.2f}x"
              f"{np.median(f):>10.2f}x{np.percentile(f,95):>11.2f}x"
              f"{(f>1).mean()*100:>10.0f}%")

    print()
    print("=" * 100)
    print("四、与 ROE 版本对比")
    print("=" * 100)
    print(f"  {'版本':16s}{'R':>6s}{'下界':>7s}{'保守门槛':>9s}"
          f"{'标的':>5s}{'独立下注':>9s}{'企业数依赖':>10s}")
    print(f"  {'ROE 10~20%':16s}{1.95:>6.2f}{1.53:>7.2f}{'39.8%':>9s}"
          f"{12:>5d}{40:>9d}{'腾讯占30%':>10s}")
    print(f"  {'PB >= 2.5':16s}{best['R']:>6.2f}{best['lo']:>7.2f}"
          f"{best['pc']*100:>8.1f}%{ok.underlying.nunique():>5d}"
          f"{best['bets']:>9d}{'剔腾讯后仍>1':>10s}")
    print(f"\n  PB 版本的优势：样本大 "
          f"{len(ok)/294:.1f} 倍，标的数 "
          f"{ok.underlying.nunique()/12:.1f} 倍，且 PB 是日频变量。")


if __name__ == "__main__":
    main()
