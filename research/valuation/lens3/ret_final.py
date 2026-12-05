# -*- coding: utf-8 -*-
"""修正幸存者偏差：前向窗口内取最后可观测价格，而不是要求第 20 天正好成交。

问题有多大（实测）：
    入场样本 248,646 条，20 个交易日后仍有成交价的只有 47.7%（认沽）/
    44.2%（认购）。剩余 25~40 天的权证流失率 100%，40~60 天 94.4%。
    要求「第 20 天有成交」等于只统计还在交易的权证——
    而归零的权证会迅速失去成交，于是系统性丢掉输家。

两种错误口径的偏差方向：
    只用第 20 天有成交的    → 严重高估（丢弃归零的）
    无成交视为归零          → 严重低估（很多只是当天没成交）

本版做法：
    在 (t, t+20] 窗口内取【最后一个可观测 VWAP】作为出场价。
    完全不可观测（窗口内一次都没成交）才剔除，并报告剔除比例。
    这样既能纳入中途停止交易的权证（用它们最后的真实价格），
    也不会把「某天恰好没成交」误判为归零。

同时报告：
    - 窗口内最后价格的取用分布（第 20 天 / 第 15~19 天 / 更早）
    - 与两种极端口径的对照，让偏差幅度可见
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dw2

OUT = dw2.OUT
H = 20


def build_forward(d: pd.DataFrame) -> pd.DataFrame:
    """在 (t, t+H] 窗口内取最后一个可观测 VWAP。"""
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d = d.copy()
    d["di"] = d.date.map(pos)
    d = d.sort_values(["code", "di"])

    # 每只权证的价格序列（di → vwap）
    groups = {c: (g.di.values, g.vwap.values)
              for c, g in d.groupby("code")}

    fwd_px = np.full(len(d), np.nan)
    fwd_at = np.full(len(d), np.nan)
    code_arr = d.code.values
    di_arr = d.di.values
    for i in range(len(d)):
        c, t = code_arr[i], di_arr[i]
        dis, pxs = groups[c]
        lo = np.searchsorted(dis, t + 1, side="left")
        hi = np.searchsorted(dis, t + H, side="right")
        if hi > lo:
            fwd_px[i] = pxs[hi - 1]
            fwd_at[i] = dis[hi - 1] - t
    d["vwap_fwd"] = fwd_px
    d["fwd_gap"] = fwd_at          # 实际用了第几天的价格
    d["ret"] = d.vwap_fwd / d.vwap - 1
    return d


def main():
    p = os.path.join(OUT, "panel_v2.pkl")
    d = pd.read_pickle(p)
    d = dw2.prepare(d)
    d = d[(d.vwap >= dw2.MIN_PRICE) & (d.volume >= dw2.MIN_VOLUME)
          & d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)]
    d["call"] = d.cp.str.lower().str.startswith("call")
    print(f"入场样本 {len(d):,}   认沽 {(~d.call).sum():,}   认购 {d.call.sum():,}")

    print("计算窗口内最后价格…", flush=True)
    d = build_forward(d)

    obs = d.dropna(subset=["vwap_fwd"])
    print(f"窗口内可观测 {len(obs):,} ({len(obs)/len(d)*100:.1f}%)")
    print(f"完全不可观测 {len(d)-len(obs):,} ({(len(d)-len(obs))/len(d)*100:.1f}%)")
    print()
    print("  出场价取自第几天：")
    vc = obs.fwd_gap.value_counts(normalize=True).sort_index()
    for k, v in vc.items():
        print(f"    第 {int(k):2d} 天  {v*100:5.1f}%")
    print()
    print("  按进场剩余天数看可观测比例：")
    obs_bin = pd.cut(d.dte, [25, 40, 60, 100, 200, 500])
    t = d.assign(ok=d.vwap_fwd.notna()).groupby(obs_bin, observed=True).agg(
        n=("ok", "size"), keep=("ok", "mean"))
    t["可观测%"] = t.keep * 100
    print(t[["n", "可观测%"]].round(1).to_string())

    o = obs[obs.ret.between(-0.99, 20)].copy()
    print()
    print("=" * 96)
    print("一、单笔收益分布（窗口内最后价格口径）")
    print("=" * 96)
    for nm, sub in (("全部", o), ("认沽", o[~o.call]), ("认购", o[o.call])):
        x = sub.ret
        q01, q99 = x.quantile(0.01), x.quantile(0.99)
        w = x.clip(q01, q99)
        print(f"  {nm:6s} n={len(x):7d}  均值 {x.mean()*100:+7.2f}%  "
              f"中位 {x.median()*100:+7.2f}%  去极值 {w.mean()*100:+7.2f}%")

    print()
    print("=" * 96)
    print("二、逐日组合（买 gap 最高 10%）")
    print("=" * 96)
    for name, sub in (("全部", o), ("只认沽", o[~o.call]),
                      ("只认购", o[o.call])):
        pr = []
        for dt, g in sub.groupby("date"):
            if len(g) < 60:
                continue
            n = max(int(len(g) * 0.10), 8)
            top = g.nlargest(n, "gap")
            pr.append(dict(date=dt, mean=top.ret.mean(),
                           median=top.ret.median()))
        P = pd.DataFrame(pr).dropna()
        if len(P) < 20:
            continue
        print(f"\n  {name}  调仓日 {len(P)}")
        for c in ("mean", "median"):
            x = P[c]
            t = x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))
            ann = ((1 + x.mean()) ** (252 / H) - 1) * 100
            print(f"    {c:7s} 20日均 {x.mean()*100:+7.2f}%  "
                  f"年化 {ann:+9.1f}%  t {t:+6.2f}  "
                  f"正收益 {(x>0).sum()}/{len(x)}")

    print()
    print("=" * 96)
    print("三、三种口径对照（看偏差幅度）")
    print("=" * 96)
    base = d.dropna(subset=["dte"])
    px = d.set_index(["code", "di"]).vwap
    idx = pd.MultiIndex.from_arrays([base.code.values, base.di.values + H],
                                    names=["code", "di"])
    exact = px.reindex(idx).values
    r_exact = exact / base.vwap.values - 1
    r_zero = np.where(np.isfinite(r_exact), r_exact, -1.0)
    ok = np.isfinite(r_exact)
    print(f"  {'口径':28s}{'n':>9s}{'均值':>9s}{'中位':>9s}")
    print(f"  {'A 只算第20天有成交':28s}{ok.sum():>9d}"
          f"{np.nanmean(r_exact):>+8.2f}%{np.nanmedian(r_exact):>+8.2f}%")
    print(f"  {'B 窗口内最后价格（本版）':28s}{len(o):>9d}"
          f"{o.ret.mean():>+8.2f}%{o.ret.median():>+8.2f}%")
    print(f"  {'C 无成交视为归零':28s}{len(base):>9d}"
          f"{np.mean(r_zero):>+8.2f}%{np.median(r_zero):>+8.2f}%")
    print()
    print("  A 高估、C 低估，B 是当前能做到的折中。")
    print("  若 B 与 C 差距很大，说明归零风险仍是主要不确定性。")

    o.to_pickle(os.path.join(OUT, "bt_final.pkl"))


if __name__ == "__main__":
    main()
