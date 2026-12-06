# -*- coding: utf-8 -*-
"""在 v5 三层之上再加条件，整体测一遍。

问题来源（用户）：
    「已经成功的有获取的标的，特点是什么」→「整体都测」

赢家画像显示头部标的特征：高 ROE、高 PB、高毛利率、RV 高、gap 为正。
但「找赢家特征」是过拟合工厂，必须用下面三道闸：

    闸 1  全样本增量：R 是否显著高于 v5 基线
    闸 2  时间稳健：前半段和后半段是否都改善
    闸 3  多重比较：约 30 个候选条件，用 BH 校正

只有三闸全过的才写进规则。

所有候选条件都必须在**交易当日可观测**，且只用当日横截面（不用全样本分位），
否则就是前视偏差。

基线：v5 三层认沽，20 日持有，剔除被数据末尾截断的窗口。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dwcore
from . import winner_profile as wp

H = 20
OUT = dwcore.OUT


# ---------------------------------------------------------------- 工具

def payoff(sub: pd.DataFrame) -> dict:
    """盈亏比 R —— **先按日算、再对日等权平均**。

    这个定义必须和 boot_ci 内部用的统计量完全一致，
    否则点估计和区间会对不上（曾经出现过下界大于点估计的错误）。
    """
    rows = []
    for _d, g in sub.groupby("date"):
        if len(g) < 3:
            continue
        r = g.ret.values
        w, l = r[r > 0], r[r <= 0]
        if len(w) < 1 or len(l) < 1:
            continue
        rows.append({"date": _d, "win": w.mean(), "lose": l.mean(),
                     "n": len(g), "hit": len(w) / len(g),
                     "mret": r.mean(), "med": np.median(r)})
    if not rows:
        return {}
    f = pd.DataFrame(rows)
    w, l = f.win.mean(), f.lose.mean()
    if l >= 0 or w <= 0:
        return {}
    R = w / abs(l)
    return {"R": R, "hit": f.hit.mean() * 100, "days": len(f),
            "n": int(f.n.sum()), "pstar": 1 / (1 + R) * 100,
            "mret": f.mret.mean() * 100, "med": f.med.mean() * 100}


def _R_from_days(by_day, picked) -> float:
    """与 payoff 完全一致：每日先算 win/lose 均值，再对日等权。"""
    ws, ls = [], []
    for d in picked:
        r = by_day.get(d)
        if r is None or len(r) < 3:
            continue
        w, l = r[r > 0], r[r <= 0]
        if len(w) < 1 or len(l) < 1:
            continue
        ws.append(w.mean())
        ls.append(l.mean())
    if not ws or not ls:
        return np.nan
    mw, ml = np.mean(ws), np.mean(ls)
    if ml >= 0 or mw <= 0:
        return np.nan
    return mw / abs(ml)


def boot_ci(sub: pd.DataFrame, n: int = 1500, seed: int = 7) -> tuple:
    rng = np.random.default_rng(seed)
    days = sorted(sub.date.unique())
    if len(days) < 8:
        return (np.nan, np.nan)
    by = {d: g.ret.values for d, g in sub.groupby("date")}
    Rs = []
    for _ in range(n):
        pick = rng.choice(days, size=len(days), replace=True)
        R = _R_from_days(by, pick)
        if not np.isnan(R):
            Rs.append(R)
    if len(Rs) < 100:
        return (np.nan, np.nan)
    return (float(np.percentile(Rs, 2.5)), float(np.percentile(Rs, 97.5)))


def bets(sub: pd.DataFrame, cal: dict, h: int = H) -> int:
    """独立下注 = 不同 (标的, h 日块)。"""
    if not len(sub):
        return 0
    blk = sub.date.map(cal) // h
    return int(pd.DataFrame({"u": sub.underlying.values,
                             "b": blk.values}).drop_duplicates().shape[0])


def bh_pass(pairs, q: float = 0.10) -> list:
    """Benjamini-Hochberg。pairs = [(name, pval)]，返回通过的 name 集合。"""
    m = len(pairs)
    if m == 0:
        return set()
    s = sorted(pairs, key=lambda x: x[1])
    thr = [q * (i + 1) / m for i in range(m)]
    ok, kmax = set(), -1
    for i, (name, p) in enumerate(s):
        if p <= thr[i]:
            kmax = i
    if kmax >= 0:
        ok = {s[i][0] for i in range(kmax + 1)}
    return ok


def norm_sf(z: float) -> float:
    """标准正态上尾概率（不依赖 scipy）。用 Abramowitz-Stegun 近似。"""
    x = abs(z)
    t = 1.0 / (1.0 + 0.2316419 * x)
    poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937
                 + t * (-1.821255978 + t * 1.330274429))))
    p = 0.3989422804014327 * np.exp(-x * x / 2) * poly
    return max(min(p, 1.0), 0.0)


def delta_p(baseline: pd.DataFrame, sub: pd.DataFrame, seed: int = 11) -> float:
    """R(sub) - R(baseline) 的近似 p 值：按日配对重采样。"""
    days_b = sorted(baseline.date.unique())
    days_s = sorted(sub.date.unique())
    common = sorted(set(days_b) & set(days_s))
    if len(common) < 15:
        return np.nan
    rng = np.random.default_rng(seed)
    by_b = {d: g.ret.values for d, g in baseline.groupby("date")}
    by_s = {d: g.ret.values for d, g in sub.groupby("date")}

    def R_of(chunks):
        w, l = [], []
        for r in chunks:
            w.extend(r[r > 0])
            l.extend(r[r <= 0])
        if not w or not l:
            return np.nan
        return np.mean(w) / abs(np.mean(l))

    diffs = []
    for _ in range(800):
        pick = rng.choice(common, size=len(common), replace=True)
        rb = R_of([by_b[d] for d in pick])
        rs = R_of([by_s[d] for d in pick])
        if np.isnan(rb) or np.isnan(rs):
            continue
        diffs.append(rs - rb)
    if len(diffs) < 100:
        return np.nan
    d = np.array(diffs)
    mu, sd = d.mean(), d.std(ddof=1)
    if sd == 0:
        return np.nan
    z = mu / sd
    return 2 * norm_sf(z)


# ---------------------------------------------------------------- 候选条件

def build_candidates(s: pd.DataFrame) -> dict:
    """返回 {条件名: 布尔 Series}。全部只用交易当日可观测信息。"""
    c = {}
    # ---- gap 绝对值（v5 只用相对排名，这里加绝对门槛）
    c["gap > 0（权证真的便宜）"] = s.gap > 0
    c["gap > 5"] = s.gap > 5
    c["gap > 10"] = s.gap > 10
    c["gap > 15"] = s.gap > 15

    # ---- 标的波动率水平（当日横截面分位）
    for f, lab in (("rv20", "RV20"), ("rv60", "RV60"), ("iv", "权证IV")):
        if f not in s.columns:
            continue
        r = s.groupby("date")[f].rank(pct=True)
        c[f"{lab} 高半分位"] = r >= 0.5
        c[f"{lab} 前25%"] = r >= 0.75

    # ---- 权证自身属性
    c["|delta| < 0.20（更虚）"] = s.d_bs.abs() < 0.20
    c["价格 < 0.08"] = s.vwap < 0.08
    c["价格 < 0.05"] = s.vwap < 0.05
    c["期限 < 120 天"] = s.dte < 120
    c["期限 > 180 天"] = s.dte > 180

    # ---- 财务（都是 PIT 的，附 90 天滞后）
    for f, lab, direction in (
            ("pb", "PB", "hi"), ("pe", "PE", "hi"), ("ep", "E/P", "lo"),
            ("roe_simple", "ROE", "hi"), ("gross_margin", "毛利率", "hi"),
            ("net_margin", "净利率", "hi"), ("ocf_sales", "OCF/营收", "hi"),
            ("yoy", "净利增速", "hi")):
        if f not in s.columns:
            continue
        r = s.groupby("date")[f].rank(pct=True)
        if direction == "hi":
            c[f"{lab} 高半分位"] = r >= 0.5
            c[f"{lab} 前25%"] = r >= 0.75
        else:
            c[f"{lab} 低半分位"] = r < 0.5

    # ---- 动量（顺势 / 反向各一条）
    if "mom20" in s.columns:
        c["mom20 > 0（顺势）"] = s.mom20 > 0
        c["mom20 < 0（反向）"] = s.mom20 < 0

    # ---- 区制
    if "regime" in s.columns:
        c["非高波期"] = s.regime != "高波期"
        c["中波期"] = s.regime == "中波期"

    # ---- 组合（几个最像「赢家画像」的）
    if "pb" in s.columns and "roe_simple" in s.columns:
        c["gap>0 且 PB 高"] = (s.gap > 0) & (
            s.groupby("date").pb.rank(pct=True) >= 0.5)
        c["gap>0 且 ROE 高"] = (s.gap > 0) & (
            s.groupby("date").roe_simple.rank(pct=True) >= 0.5)
        c["gap>0 且 RV20 高"] = (s.gap > 0) & (
            s.groupby("date").rv20.rank(pct=True) >= 0.5)
    return {k: v.fillna(False) for k, v in c.items()}


# ---------------------------------------------------------------- 主流程

def main():
    print("=" * 100)
    print("构造 v5 三层基线（20 日，剔除截断窗口）")
    print("=" * 100)
    d = wp.build()
    cal_dates = sorted(d.date.unique())
    cal = {x: i for i, x in enumerate(cal_dates)}
    max_di = len(cal_dates) - 1
    d = d.assign(di=d.date.map(cal))
    x = d[d.di <= max_di - H].copy()
    x["gap_q"] = wp.q5(x)
    s = x[(~x.call) & (x.gap_q == 4) & (x.d_bs.abs() <= 0.30)
          & (x.vwap >= 0.05) & x.dte.between(25, 250)]
    s = s[s.iv_skew < s.groupby("date").iv_skew.transform("median")].copy()

    b = payoff(s)
    lo_, hi_ = boot_ci(s)
    nb = bets(s, cal)
    print(f"  基线：{len(s):,} 笔  {s.underlying.nunique()} 标的  "
          f"{nb} 独立下注")
    print(f"  R = {b['R']:.2f} [{lo_:.2f}, {hi_:.2f}]   "
          f"门槛 {b['pstar']:.1f}%   方向对 {b['hit']:.1f}%")

    mid = s.date.quantile(0.5)
    s1, s2 = s[s.date <= mid], s[s.date > mid]
    b1, b2 = payoff(s1), payoff(s2)
    print(f"  前半段 R={b1.get('R', np.nan):.2f}   后半段 R={b2.get('R', np.nan):.2f}")

    print()
    print("=" * 100)
    print("逐个候选条件")
    print("=" * 100)
    print(f"  {'条件':26s}{'笔数':>7s}{'下注':>6s}{'R':>7s}{'95%区间':>16s}"
          f"{'ΔR':>7s}{'p':>7s}{'前段':>7s}{'后段':>7s}  闸1 闸2")
    cands = build_candidates(s)
    rows, pvals = [], []
    for name, mask in cands.items():
        sub = s[mask]
        if len(sub) < 120 or sub.date.nunique() < 15:
            continue
        m = payoff(sub)
        if not m:
            continue
        l2, h2 = boot_ci(sub)
        p = delta_p(s, sub)
        pvals.append((name, p if not np.isnan(p) else 1.0))
        m1 = payoff(sub[sub.date <= mid])
        m2 = payoff(sub[sub.date > mid])
        r1 = m1.get("R", np.nan)
        r2 = m2.get("R", np.nan)
        g1 = (not np.isnan(p)) and p < 0.10 and m["R"] > b["R"]
        g2 = (r1 > b1.get("R", 1)) and (r2 > b2.get("R", 1))
        rows.append({"name": name, "n": len(sub), "bets": bets(sub, cal),
                     "R": m["R"], "lo": l2, "hi": h2,
                     "dR": m["R"] - b["R"], "p": p, "r1": r1, "r2": r2,
                     "g1": g1, "g2": g2, "hit": m["hit"],
                     "pstar": m["pstar"]})
        print(f"  {name:26s}{len(sub):>7d}{bets(sub, cal):>6d}{m['R']:>7.2f}"
              f"  [{l2:>4.2f},{h2:>5.2f}]"
              f"{m['R']-b['R']:>+7.2f}{(p if not np.isnan(p) else 9):>7.3f}"
              f"{r1:>7.2f}{r2:>7.2f}"
              f"   {'✓' if g1 else '·'}  {'✓' if g2 else '·'}")

    # ---- 三闸全过
    print()
    print("=" * 100)
    print("三闸全过的条件")
    print("=" * 100)
    passed_bh = bh_pass(pvals, q=0.10)
    final = [r for r in rows if r["g1"] and r["g2"] and r["name"] in passed_bh]
    if not final:
        print("  没有。")
        print()
        print("  闸1（全样本显著改善）过的：",
              ", ".join(r["name"] for r in rows if r["g1"]) or "无")
        print("  闸2（前后半段都改善）过的：",
              ", ".join(r["name"] for r in rows if r["g2"]) or "无")
        print("  BH 校正后仍显著的：", ", ".join(passed_bh) or "无")
    else:
        for r in sorted(final, key=lambda z: -z["R"]):
            print(f"  {r['name']:26s} R={r['R']:.2f} "
                  f"(基线 {b['R']:.2f}, Δ{r['dR']:+.2f})  "
                  f"下注 {r['bets']}  门槛 {r['pstar']:.1f}%")

    # ---- 独立看：gap>0 这一条
    print()
    print("=" * 100)
    print("单独看 gap 绝对门槛（这是赢家画像里唯一符号相反的变量）")
    print("=" * 100)
    print(f"  {'门槛':14s}{'笔数':>7s}{'下注':>6s}{'R':>7s}{'95%区间':>16s}"
          f"{'门槛%':>7s}{'方向对%':>8s}{'前段':>7s}{'后段':>7s}")
    for thr in (-10, -5, 0, 5, 10, 15, 20):
        sub = s[s.gap > thr]
        if len(sub) < 100:
            continue
        m = payoff(sub)
        if not m:
            continue
        l2, h2 = boot_ci(sub)
        m1 = payoff(sub[sub.date <= mid])
        m2 = payoff(sub[sub.date > mid])
        print(f"  gap > {thr:>3d}      {len(sub):>7d}{bets(sub, cal):>6d}"
              f"{m['R']:>7.2f}  [{l2:>4.2f},{h2:>5.2f}]{m['pstar']:>7.1f}"
              f"{m['hit']:>8.1f}{m1.get('R', np.nan):>7.2f}"
              f"{m2.get('R', np.nan):>7.2f}")


if __name__ == "__main__":
    main()
