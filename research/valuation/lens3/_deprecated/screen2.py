# -*- coding: utf-8 -*-
"""当日筛选 v2 —— 复用 dw2 的数据层与定价函数，不重复实现。

与上一版的差别：
    上一版把「双重门槛通过」算在 Top 20 上，不是全部候选上，
    导致「0 只」的结论无效。本版在所有可交易标的上计算。

两道门：
    ① 价格便宜：min(RV20,RV60,RV120) > 自算 IV
    ② 波动可预测：标的 HAR 样本外 R² > 0.2
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dw2

OUT = dw2.OUT


def screen(day=None, quiet: bool = False):
    p = pd.read_pickle(os.path.join(OUT, "panel_v2.pkl"))
    if day is None:
        day = p.date.max()
    d = p[p.date == pd.Timestamp(day)].copy()
    if not len(d):
        print(f"面板中没有 {day}")
        return None
    if not quiet:
        print(f"{day}   权证 {len(d)} 只   标的 {d.underlying.nunique()} 个")

    d = dw2.prepare(d)
    if not quiet:
        print(f"合并标的波动后 {len(d)} 行，可算 IV {d.iv.notna().sum()} 行\n")

    vm = pd.read_csv(os.path.join(OUT, "vol_model_v2.csv"), dtype={"code": str})
    r2 = dict(zip(vm.code.str.zfill(5), vm.r2_har))
    uni = pd.read_csv(os.path.join(OUT, "universe.csv"), dtype={"code": str})
    uni["code"] = uni.code.str.zfill(5)
    nm = dict(zip(uni.code, uni.name))
    d["name"] = d.underlying.map(nm)
    d["r2"] = d.underlying.map(r2)

    d["call"] = d.cp.str.lower().str.startswith("call")
    d["otm"] = np.where(d.call,
                        (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)

    base = d[d.iv.notna() & (d.vwap >= dw2.MIN_PRICE)
             & d.delta.abs().between(0.15, 0.85) & (d.otm.abs() <= 40)
             & (d.volume >= dw2.MIN_VOLUME) & d.dte.between(30, 200)
             & d.r2.notna()].copy()
    if not quiet:
        print("=" * 88)
        print("过滤漏斗")
        print("=" * 88)
    if False:
        print(f"  当日有成交价与波动数据            {len(d):5d}")
        print(f"  IV 可算                          {d.iv.notna().sum():5d}")
        print(f"  可交易区间                        {len(base):5d}")

    def z(x):
        sd = x.std(ddof=0)
        return (x - x.mean()) / sd if sd and sd > 0 else x * 0

    # 先打分，再切片——否则切片是旧列的快照，取不到 score
    base["z_vol"] = z(base.gap)
    base["z_pos"] = -z(base.out_pct)
    base["score"] = base.z_vol + base.z_pos

    g = base[base.gap > 0]
    s = g[g.r2 > 0.2]
    if not quiet:
        print(f"\n  ① 价格便宜（gap>0）              {len(g):5d}")
        print(f"  ② 且 波动可预测（R²>0.2）        {len(s):5d}")

    cols = ["code", "name", "cp", "strike", "S", "otm", "dte", "vwap",
            "iv", "vmin", "gap", "out_pct", "delta", "r2", "volume"]

    pairs = ([] if quiet else
             [("【双重门槛通过】", s),
              ("【仅价格便宜、Top15】", g.nlargest(15, "score"))])
    for title, sub in pairs:
        print()
        print("=" * 122)
        print(f"{title}{len(sub)} 只")
        print("=" * 122)
        if not len(sub):
            print("  无")
            continue
        print(f"{'代码':7s}{'标的':13s}{'类':4s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
              f"{'剩':>4s}{'成交均价':>9s}{'自算IV':>7s}{'RVmin':>7s}{'gap':>7s}"
              f"{'街货':>6s}{'Delta':>6s}{'R²':>5s}")
        for r in sub.head(20).itertuples():
            print(f"{r.code:7s}{str(r.name)[:11]:13s}"
                  f"{'认购' if r.call else '认沽':4s}{r.strike:>8.2f}{r.S:>8.2f}"
                  f"{r.otm:>+7.1f}{r.dte:>4d}{r.vwap:>9.4f}{r.iv:>6.1f}%"
                  f"{r.vmin:>6.1f}%{r.gap:>+6.1f}{r.out_pct:>5.1f}%"
                  f"{r.delta:>+6.2f}{r.r2:>5.2f}")

    if len(s):
        s.sort_values("score", ascending=False).to_csv(
            os.path.join(OUT, "screen_v2_final.csv"), index=False,
            encoding="utf-8-sig")
    base.to_pickle(os.path.join(OUT, "screen_v2_all.pkl"))
    if quiet:
        return base

    # 通过②的标的概况
    if quiet:
        return base
    print()
    print("=" * 88)
    print("当日 R²>0.2 的标的分布（决定第二道门能不能过）")
    print("=" * 88)
    t = (base[base.gap > 0].groupby("underlying")
         .agg(name=("name", "first"), 权证数=("code", "count"),
              gap中位=("gap", "median"), R2=("r2", "first"))
         .reset_index().sort_values("gap中位", ascending=False))
    print(t.head(15).round(2).to_string(index=False))
    return base


if __name__ == "__main__":
    screen()
