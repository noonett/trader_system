# -*- coding: utf-8 -*-
"""拥挤度检验：市场是不是已经挤在同一个方向上了。

使用者的想法：
    「对过度拥挤的公司认沽」——拥挤意味着人人都已经在赌同一件事，
    那么反方向的保险应该便宜。

三种拥挤的度量（都在标的层面，逐日）：
    ① 认沽/认购 成交额比 (PCR)
       高 = 大家都在买认沽 = 看跌拥挤
    ② 认沽/认购 街货量比
       高 = 散户持有的认沽更多 = 看跌拥挤（街货是散户持仓）
    ③ IV 偏斜：认沽 IV − 认购 IV（在相同价内外区间内比较）
       高 = 下跌保险已经被买贵 = 拥挤
    ④ RV20/RV60 比值
       高 = 波动率在加速（近期比过去更剧烈）

检验设计：
    在「认沽 + gap 前20%」的底层上，按这些指标分高低组，看 R 与 Δ。
    另外单独看：不用 gap，只用拥挤度能否选券。
"""
from __future__ import annotations

from . import dwcore

import os

import numpy as np
import pandas as pd

OUT = dwcore.OUT
H = 20


def build() -> pd.DataFrame:
    cache = os.path.join(OUT, "crowd.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)

    p = dwcore.build_panel()
    d = dwcore.prepare(p)
    d = d[d.iv.notna() & d.vwap.notna() & (d.vwap >= dwcore.MIN_PRICE)
          & (d.volume >= dwcore.MIN_VOLUME)].copy()
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)

    # 标的层面的拥挤度（向量化聚合，不用 apply）
    d["_tc"] = np.where(d.call, d.turnover, 0.0)
    d["_tp"] = np.where(d.call, 0.0, d.turnover)
    d["_oc"] = np.where(d.call, d.outstanding, 0.0)
    d["_op"] = np.where(d.call, 0.0, d.outstanding)
    d["_nc"] = d.call.astype(int)
    d["_np"] = (~d.call).astype(int)
    near = d.otm.abs() <= 10
    d["_ic"] = np.where(d.call & near, d.iv, np.nan)
    d["_ip"] = np.where((~d.call) & near, d.iv, np.nan)

    agg = d.groupby(["underlying", "date"], observed=True).agg(
        turn_call=("_tc", "sum"), turn_put=("_tp", "sum"),
        out_call=("_oc", "sum"), out_put=("_op", "sum"),
        n_call=("_nc", "sum"), n_put=("_np", "sum"),
        iv_call=("_ic", "median"), iv_put=("_ip", "median")).reset_index()

    agg["pcr_turn"] = agg.turn_put / agg.turn_call.replace(0, np.nan)
    agg["pcr_out"] = agg.out_put / agg.out_call.replace(0, np.nan)
    agg["iv_skew"] = agg.iv_put - agg.iv_call
    agg["pc_cnt"] = agg.n_put / agg.n_call.replace(0, np.nan)

    # 之后只用认沽（规则是认沽），把标的拥挤度接到权证上
    d = d.merge(agg[["underlying", "date", "pcr_turn", "pcr_out", "iv_skew",
                     "pc_cnt", "iv_call", "iv_put"]],
                on=["underlying", "date"], how="left")
    # 波动率加速：直接在权证层面算（rv20/rv60 已在 d 里）
    d["rv_accel"] = d.rv20 / d.rv60.replace(0, np.nan)

    # 限制在可分析宇宙
    print(f"  [build] merge 后 {len(d):,} 条；delta 非空 "
          f"{d.delta.notna().sum():,}；dte 非空 {d.dte.notna().sum():,}；"
          f"otm 非空 {d.otm.notna().sum():,}", flush=True)
    d = d[d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)
          & d.otm.abs().le(40)].copy()
    print(f"  [build] 宇宙过滤后 {len(d):,} 条  S 在列? {'S' in d.columns}",
          flush=True)
    d["ret"] = dwcore.forward_return(d, H)
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    uv = d.groupby(["underlying", "di"]).S.first().reset_index()
    print(f"  [build] uv {len(uv):,} 行", flush=True)
    fx = []
    for u, gg in uv.groupby("underlying"):
        s = gg.set_index("di").S.reindex(range(len(cal)))
        f = s.shift(-H) / s - 1
        fx.append(pd.DataFrame({"underlying": u, "di": f.index,
                                "und_fwd": f.values}))
    print(f"  [build] fx {len(fx)} 组", flush=True)
    d = d.merge(pd.concat(fx, ignore_index=True), on=["underlying", "di"],
                how="left").dropna(subset=["ret", "und_fwd", "gap"])
    d["gap_q"] = d.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d = d[d.gap_q.notna()]
    d.to_pickle(cache)
    return d


def day_ret(sub):
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def boot(a, b, n=1200, seed=113):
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
        print(f"  {tag:24s}{len(s):>7d}   样本不足")
        return None
    R = o.mean() / abs(n_.mean())
    bs = boot(o, n_)
    lo = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
    s2 = s[s.und_fwd <= 0].copy()
    s2["per"] = s2.di // H
    print(f"  {tag:24s}{len(s):>7d}{R:>7.2f}{lo:>7.2f}{o.mean()*100:>+8.1f}%"
          f"{n_.mean()*100:>+8.1f}%{s2.underlying.nunique():>6d}"
          f"{s2.groupby(['underlying','per']).ngroups:>6d}")
    return R


def main():
    d = build()
    base = d[(~d.call) & (d.gap_q == 4)].copy()
    orig = d[(~d.call)].copy()
    print(f"认沽全部 {len(orig):,} 条   {orig.underlying.nunique()} 标的")
    print(f"认沽 + gap 前20%  {len(base):,} 条")

    print()
    print("=" * 108)
    print("一、拥挤度指标的分布")
    print("=" * 108)
    for c, lab in (("pcr_turn", "认沽/认购 成交额比"),
                   ("pcr_out", "认沽/认购 街货量比"),
                   ("iv_skew", "IV 偏斜（认沽−认购）"),
                   ("rv_accel", "RV20/RV60")):
        v = base[c].replace([np.inf, -np.inf], np.nan).dropna()
        if not len(v):
            continue
        print(f"  {lab:24s} 覆盖 {len(v)/len(base)*100:3.0f}%  "
              f"中位 {v.median():7.3f}  25% {v.quantile(.25):7.3f}  "
              f"75% {v.quantile(.75):7.3f}")

    print()
    print("=" * 108)
    print("二、在 gap 前20% 的底层上，按拥挤度分高低组")
    print("=" * 108)
    print(f"  {'分组':24s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    show("底层（不分拥挤度）", base)
    for c, lab in (("pcr_turn", "成交比"), ("pcr_out", "街货比"),
                   ("iv_skew", "IV偏斜"), ("rv_accel", "波动加速")):
        v = base[c].replace([np.inf, -np.inf], np.nan)
        med = v.median()
        if not np.isfinite(med):
            continue
        show(f"{lab} 高", base[v > med])
        show(f"{lab} 低", base[v <= med])
        print()

    print()
    print("=" * 108)
    print("三、不用 gap，只用拥挤度能不能选券")
    print("=" * 108)
    print(f"  {'分组':24s}{'条数':>7s}{'R':>7s}{'下界':>7s}{'方向对':>9s}"
          f"{'方向错':>9s}{'标的':>6s}{'下注':>6s}")
    for c, lab in (("pcr_turn", "成交比高"), ("pcr_out", "街货比高"),
                   ("iv_skew", "IV偏斜高")):
        v = orig[c].replace([np.inf, -np.inf], np.nan)
        med = v.median()
        if not np.isfinite(med):
            continue
        show(f"{lab}（全部认沽）", orig[v > med])
        show(f"{lab} 低（全部认沽）", orig[v <= med])
        print()

    print()
    print("=" * 108)
    print("四、极端拥挤组")
    print("=" * 108)
    for c, lab in (("pcr_turn", "成交比"), ("iv_skew", "IV偏斜")):
        v = base[c].replace([np.inf, -np.inf], np.nan)
        q90 = v.quantile(.9)
        q10 = v.quantile(.1)
        show(f"{lab} 最高 10%", base[v >= q90])
        show(f"{lab} 最低 10%", base[v <= q10])
        print()


if __name__ == "__main__":
    main()
