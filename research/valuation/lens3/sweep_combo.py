# -*- coding: utf-8 -*-
"""把扫描出来的有效变量组合起来，检验是否互相增量。

扫描（sweep3）两项都通过的 5 个变量：
    delta（权证，IC +0.232）—— 最强，是价内程度不是基本面
    价内外幅度（权证，+0.090）
    绝对价格（权证，-0.079）
    毛利率（慢，+0.097）
    PB（fast，+0.080）

问题：
    ① delta 这么强，它是不是只是「赔率的另一种说法」？
       —— 深度价内的权证 delta 接近 1，价格接近内在价值，收益可预测
    ② delta 之上，PB 和毛利率还有增量吗？
    ③ 三个组合起来，R 能到多少？独立下注还剩多少？

做法：
    在「认沽 + gap 前20%」的底层上，按 delta / PB / 毛利率 逐个加层，
    每加一层报告 R、区间、标的数、独立下注数。
"""
from __future__ import annotations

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


def boot(a, b, n=1500, seed=71):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return (np.percentile(out, 2.5) if len(out) > 100 else np.nan)


def stat(s, tag=""):
    ok = s[s.und_fwd <= 0]
    no = s[s.und_fwd > 0]
    a, b = day_ret(ok), day_ret(no)
    if len(a) < 12 or len(b) < 10 or b.mean() >= 0:
        return None
    R = a.mean() / abs(b.mean())
    lo = boot(a, b)
    ok2 = ok.copy()
    ok2["per"] = ok2.di // H
    return dict(tag=tag, R=R, lo=lo, ra=a.mean(), rb=b.mean(),
                n=len(s), nf=ok.underlying.nunique(),
                bets=ok2.groupby(["underlying", "per"]).ngroups,
                na=len(a), nb=len(b))


def main():
    d = pd.read_pickle(os.path.join(OUT, "sweep_warrant.pkl"))
    d["otm_abs"] = d.otm_abs.abs()
    base = d[(~d.call) & (d.gap_q == 4)].copy()
    print(f"底层：{len(base):,} 条  {base.underlying.nunique()} 标的")

    print()
    print("=" * 104)
    print("一、delta 单独分层")
    print("=" * 104)
    print(f"  {'delta 区间':16s}{'条数':>7s}{'R':>7s}{'下界':>7s}"
          f"{'方向对':>9s}{'标的':>6s}{'下注':>6s}")
    for lo_, hi_ in ((0.15, 0.30), (0.30, 0.45), (0.45, 0.60),
                     (0.60, 0.85)):
        s = base[base.delta.abs().between(lo_, hi_)]
        r = stat(s)
        if not r:
            print(f"  {lo_:.2f}-{hi_:.2f}       {len(s):>7d}  样本不足")
            continue
        print(f"  {lo_:.2f}-{hi_:.2f}       {len(s):>7d}{r['R']:>7.2f}"
              f"{r['lo']:>7.2f}{r['ra']*100:>+8.1f}%{r['nf']:>6d}{r['bets']:>6d}")

    print()
    print("=" * 104)
    print("二、逐层叠加（每层取高侧或指定区间）")
    print("=" * 104)
    print(f"  {'组合':34s}{'条数':>7s}{'R':>7s}{'下界':>7s}"
          f"{'门槛':>7s}{'标的':>6s}{'下注':>6s}")
    dl = base.delta.abs()
    layers = [
        ("① 底层", base),
        ("② +|delta|<=0.30", base[dl <= 0.30]),
        ("③ +|delta|<=0.30 +PB>=2.5", base[(dl <= 0.30) & (base.pb >= 2.5)]),
        ("④ +|delta|<=0.30 +PB>=2.5 +正盈利",
         base[(dl <= 0.30) & (base.pb >= 2.5) & (base.ep > 0)]),
        ("⑤ ④+毛利率>中位",
         base[(dl <= 0.30) & (base.pb >= 2.5) & (base.ep > 0)
              & (base.gross_margin > base.gross_margin.median())]),
        ("⑥ ⑤+价内外>=中位",
         base[(dl <= 0.30) & (base.pb >= 2.5) & (base.ep > 0)
              & (base.gross_margin > base.gross_margin.median())
              & (base.otm_abs > base.otm_abs.median())]),
        ("⑦ 对照：PB>=2.5+盈利（不含delta）",
         base[(base.pb >= 2.5) & (base.ep > 0)]),
        ("⑧ 对照：|delta|<=0.30（不含基本面）", base[dl <= 0.30]),
    ]
    rows = []
    for tag, s in layers:
        r = stat(s, tag)
        if not r:
            print(f"  {tag:34s}{len(s):>7d}  样本不足")
            continue
        rows.append(r)
        print(f"  {tag:34s}{len(s):>7d}{r['R']:>7.2f}{r['lo']:>7.2f}"
              f"{100/(1+r['R']):>6.1f}%{r['nf']:>6d}{r['bets']:>6d}")

    print()
    print("=" * 104)
    print("三、delta 是不是只是「赔率的另一种说法」")
    print("=" * 104)
    # delta 与 vwap、与 ret 的关系
    print(f"  delta 与权证价格的 相关：{base[['delta','vwap']].corr().iloc[0,1]:+.3f}"
          f"（负值说明高 delta 更贵）")
    print(f"  delta 与前向收益的相关（逐日平均）：", end="")
    ics = []
    for _, g in base.groupby("date"):
        ok = g.delta.notna() & g.ret.notna()
        if ok.sum() < 20:
            continue
        x = pd.Series(g.delta[ok]).rank().values
        y = pd.Series(g.ret[ok]).rank().values
        if x.std() and y.std():
            ics.append(np.corrcoef(x, y)[0, 1])
    print(f"{np.mean(ics):+.3f}")

    print()
    print("  按 delta 分档看「方向对时的收益」与「方向错时的亏损」：")
    print(f"  {'delta':14s}{'对':>10s}{'错':>10s}{'盈亏比':>9s}")
    for lo_, hi_ in ((0.15, 0.30), (0.30, 0.45), (0.45, 0.60), (0.60, 0.85)):
        s = base[base.delta.abs().between(lo_, hi_)]
        ok = day_ret(s[s.und_fwd <= 0])
        no = day_ret(s[s.und_fwd > 0])
        if len(ok) < 12 or len(no) < 10 or no.mean() >= 0:
            continue
        print(f"  {lo_:.2f}-{hi_:.2f}   {ok.mean()*100:>+9.1f}%"
              f"{no.mean()*100:>+9.1f}%{ok.mean()/abs(no.mean()):>9.2f}")

    print()
    print("=" * 104)
    print("四、最终对比")
    print("=" * 104)
    print(f"  {'方案':30s}{'R':>7s}{'下界':>7s}{'门槛':>7s}{'标的':>6s}{'下注':>6s}")
    for r in rows:
        print(f"  {r['tag']:30s}{r['R']:>7.2f}{r['lo']:>7.2f}"
              f"{100/(1+r['R']):>6.1f}%{r['nf']:>6d}{r['bets']:>6d}")


if __name__ == "__main__":
    main()
