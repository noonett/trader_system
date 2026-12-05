# -*- coding: utf-8 -*-
"""决定性检验：控制 delta 之后，gap 还有没有用。

为什么必须做：
    |delta|<=0.30 的 R=2.69，看起来很好。
    但深度价外认沽的弹性本来就大——方向对了赚得多是期权数学，不是 alpha。
    如果「|delta|<=0.30 + 任意 gap」也有 R=2.69，
    那 gap 框架就是多余的，整套东西可以简化成「买深度价外认沽」。

设计：
    在 |delta|<=0.30 的认沽池里，按 gap 分五档，看每档的 R。
    若 gap 高低的 R 有明显梯度 → gap 有增量。
    若五档 R 都差不多 → gap 没用。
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


def boot(a, b, n=1200, seed=97):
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
        print(f"  {tag:26s}{len(s):>7d}   样本不足")
        return None
    R = o.mean() / abs(n_.mean())
    bs = boot(o, n_)
    lo = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
    s2 = s[s.und_fwd <= 0].copy()
    s2["per"] = s2.di // H
    print(f"  {tag:26s}{len(s):>7d}{R:>7.2f}{lo:>7.2f}{o.mean()*100:>+8.1f}%"
          f"{n_.mean()*100:>+8.1f}%{s2.underlying.nunique():>6d}"
          f"{s2.groupby(['underlying','per']).ngroups:>6d}")
    return R


def main():
    d = pd.read_pickle(os.path.join(OUT, "sweep_warrant.pkl"))
    puts = d[(~d.call)].copy()
    dl = puts.delta.abs()

    print("=" * 104)
    print("一、固定 |delta|<=0.30，按 gap 分位看")
    print("=" * 104)
    pool = puts[dl <= 0.30].copy()
    # 在池内逐日重算 gap 五分位
    pool["gq"] = pool.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    print(f"  池：|delta|<=0.30 的认沽  {len(pool):,} 条  "
          f"{pool.underlying.nunique()} 标的")
    print(f"\n  {'gap 档':26s}{'条数':>7s}{'R':>7s}{'下界':>7s}"
          f"{'方向对':>9s}{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    Rs = {}
    for q in range(5):
        s = pool[pool.gq == q]
        if not len(s):
            continue
        r = show(f"gap 第 {q+1} 档", s)
        if r:
            Rs[q] = r
    # 池内全部（不分 gap）
    rall = show("池内全部（不分 gap）", pool)
    # 池内 gap 最高 20%
    rhi = show("池内 gap 最高 20%", pool[pool.gq == 4])

    print()
    print("  单调性检查：")
    if len(Rs) >= 4:
        seq = [Rs[k] for k in sorted(Rs)]
        inc = sum(1 for i in range(len(seq)-1) if seq[i+1] > seq[i])
        print(f"    R 序列 {[round(x,2) for x in seq]}")
        print(f"    递增步数 {inc}/{len(seq)-1}   "
              f"{'单调递增 → gap 有增量' if inc >= len(seq)-1 else '非单调'}")

    print()
    print("=" * 104)
    print("二、对照：不控制 delta，直接用 gap")
    print("=" * 104)
    print(f"  {'规则':26s}{'条数':>7s}{'R':>7s}{'下界':>7s}"
          f"{'方向对':>9s}{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    puts["gq5"] = puts.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    show("全部认沽", puts)
    show("gap 前20%（不控 delta）", puts[puts.gq5 == 4])
    show("delta<=0.30（不控 gap）", puts[dl <= 0.30])
    show("delta<=0.30 + gap前20%", puts[(dl <= 0.30) & (puts.gq5 == 4)])

    print()
    print("=" * 104)
    print("三、delta 与 gap 是否独立")
    print("=" * 104)
    ics = []
    for _, g in puts.groupby("date"):
        ok = g.delta.notna() & g.gap.notna()
        if ok.sum() < 20:
            continue
        x = pd.Series(g.delta.abs()[ok]).rank().values
        y = pd.Series(g.gap[ok]).rank().values
        if x.std() and y.std():
            ics.append(np.corrcoef(x, y)[0, 1])
    print(f"  |delta| 与 gap 的逐日秩相关均值：{np.mean(ics):+.3f}")
    print(f"  {'→ 两者近似正交，可以叠加' if abs(np.mean(ics)) < 0.15 else '→ 两者相关，叠加会重复计算'}")

    print()
    print("=" * 104)
    print("四、结论")
    print("=" * 104)
    if rall and rhi:
        gain = (rhi - rall) / rall * 100
        print(f"  池内不分 gap：R = {rall:.2f}")
        print(f"  池内 gap 最高 20%：R = {rhi:.2f}")
        print(f"  gap 带来的增量：{gain:+.0f}%")
        if abs(gain) < 10:
            print("  → gap 在控制 delta 后几乎没有增量，框架可简化为「买深度价外认沽」")
        else:
            print("  → gap 在控制 delta 后仍有增量")


if __name__ == "__main__":
    main()
