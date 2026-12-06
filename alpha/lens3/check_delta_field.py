# -*- coding: utf-8 -*-
"""delta 字段的数据质量检验。

背景：
    v4 规则完全建立在「|delta| <= 0.30」这个筛选上。
    但核对腾讯 18766（行权 358、现价 334.4、价内 7.1%、IV 30.9%、剩 144 天）时发现：
    BS 算出的认沽 delta 约 -0.57，港交所报 -0.28，差两倍。

如果 delta 字段不可靠，整个 v4 规则无效。

检验：
    ① 用面板里的 IV 反解 delta（BS-p），与港交所报的 delta 比
    ② 按价内外分组看偏差
    ③ 按发行人分组（有的发行人可能口径不同）
    ④ 若偏差系统性存在，说明字段不可用
"""
from __future__ import annotations

from . import dwcore

import math
import os

import numpy as np
import pandas as pd

OUT = dwcore.OUT


def bs_delta(S, K, T, sig, is_call, r=0.04):
    if T <= 0 or sig <= 0 or S <= 0 or K <= 0:
        return np.nan
    sq = sig * math.sqrt(T)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / sq
    return dwcore.ncdf(d1) if is_call else dwcore.ncdf(d1) - 1.0


def main():
    p = dwcore.build_panel()
    d = dwcore.prepare(p)
    d = d[d.iv.notna() & d.delta.notna() & d.S.notna()]
    d = d[(d.iv > 1) & (d.iv < 400)]
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)
    d = d[d.otm.abs() <= 60]
    print(f"可比样本 {len(d):,}   {d.code.nunique():,} 只   "
          f"{d.date.nunique()} 天")

    T = (d.dte / 365).values
    S = d.S.values
    K = d.strike.values
    sig = (d.iv / 100).values
    isc = d.call.values
    out = np.array([bs_delta(S[i], K[i], T[i], sig[i], bool(isc[i]))
                    for i in range(len(d))])
    d["delta_bs"] = out
    d = d.dropna(subset=["delta_bs"])
    d["err"] = d.delta - d.delta_bs

    print()
    print("=" * 96)
    print("一、港交所 delta vs BS 反解 delta")
    print("=" * 96)
    print(f"  相关系数：{d[['delta','delta_bs']].corr().iloc[0,1]:+.4f}")
    print(f"  绝对误差：中位 {d.err.abs().median():.3f}   "
          f"均值 {d.err.abs().mean():.3f}   "
          f"90分位 {d.err.abs().quantile(.9):.3f}")
    print(f"  误差 >0.10 的占比 {(d.err.abs()>0.10).mean()*100:.1f}%")
    print(f"  误差 >0.20 的占比 {(d.err.abs()>0.20).mean()*100:.1f}%")
    print(f"  符号相反的占比 {(d.delta*d.delta_bs<0).mean()*100:.1f}%")

    print()
    print("=" * 96)
    print("二、按价内外分组（认沽）")
    print("=" * 96)
    put = d[~d.call]
    bins = [(-60, -20, "深度价内"), (-20, -5, "价内"), (-5, 5, "价平"),
            (5, 20, "价外"), (20, 60, "深度价外")]
    print(f"  {'区间':12s}{'样本':>8s}{'报告delta':>11s}{'BS delta':>10s}"
          f"{'误差中位':>10s}{'误>0.1':>9s}")
    for lo, hi, lab in bins:
        s = put[put.otm.between(lo, hi)]
        if len(s) < 50:
            continue
        print(f"  {lab:12s}{len(s):>8d}{s.delta.median():>11.3f}"
              f"{s.delta_bs.median():>10.3f}{s.err.median():>10.3f}"
              f"{(s.err.abs()>0.10).mean()*100:>8.0f}%")

    print()
    print("=" * 96)
    print("三、按发行人（认沽，只看误差）")
    print("=" * 96)
    g = put.groupby("issuer").agg(
        n=("err", "size"),
        err_med=("err", "median"),
        err_abs=("err", lambda x: x.abs().median()))
    g = g[g.n >= 200].sort_values("err_abs", ascending=False)
    print(f"  {'发行人':10s}{'样本':>8s}{'误差中位':>10s}{'绝对误差中位':>13s}")
    for i, r in g.head(12).iterrows():
        print(f"  {str(i):10s}{int(r.n):>8d}{r.err_med:>10.3f}"
              f"{r.err_abs:>13.3f}")

    print()
    print("=" * 96)
    print("四、关键：用哪个 delta 筛，结果差多少")
    print("=" * 96)
    for col, lab in (("delta", "港交所 delta"), ("delta_bs", "BS 反解 delta")):
        s = d[(~d.call) & (d[col].abs().between(0.15, 0.30))]
        print(f"  {lab:16s} |delta| 在 0.15~0.30 的认沽：{len(s):>6,} 条  "
              f"{s.underlying.nunique():>3} 标的")
    a = set(d[(~d.call) & (d.delta.abs().between(0.15, 0.30))].code)
    b = set(d[(~d.call) & (d.delta_bs.abs().between(0.15, 0.30))].code)
    inter = a & b
    print(f"\n  两种口径选出的权证交集：{len(inter):,} 只")
    print(f"  港交所口径独有：{len(a-b):,} 只   BS 口径独有：{len(b-a):,} 只")
    print(f"  重合率（相对港交所口径）：{len(inter)/max(len(a),1)*100:.1f}%")

    print()
    print("=" * 96)
    print("结论")
    print("=" * 96)
    if (d.err.abs() > 0.20).mean() > 0.10:
        print("  delta 字段与 BS 反解的偏差很大（>20% 的观测差 0.20 以上）。")
        print("  → v4 规则必须说明用的是哪一个 delta。")
    else:
        print("  delta 字段基本可用。")


if __name__ == "__main__":
    main()
