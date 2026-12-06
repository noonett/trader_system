# -*- coding: utf-8 -*-
"""选券工具：给定标的与方向，挑出定价最有利的那张权证。

使用前提（重要）：
    这个工具不产生方向观点，只在你已经决定方向和标的后，
    回答「同一方向上，哪张权证现在定价最不利/最有利」。

    回测依据（dir_value，208 天、6,920 只权证）：
        方向正确时  gap 高 20%  +36.01%   gap 低 20%  +9.91%   差 +26.09% (t=14.13)
        方向错误时  gap 高 20%  −35.50%   gap 低 20%  −35.31%  差  −0.19% (t=−0.28)
    即：信号不救错方向，只放大对方向。
    方向正确率低于 50% 时，信号的增益会被错误方向抵消。

用法：
    python -m lens3.pick 00700 put
    python -m lens3.pick 01347 call
    python -m lens3.pick            # 列出当日所有可选的标的
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

from . import dw2

OUT = dw2.OUT


def load(day=None) -> pd.DataFrame:
    p = pd.read_pickle(os.path.join(OUT, "panel_v2.pkl"))
    if day is None:
        day = p.date.max()
    d = p[p.date == pd.Timestamp(day)].copy()
    d = dw2.prepare(d)
    d["call"] = d.cp.str.lower().str.startswith("call")
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)
    vm = pd.read_csv(os.path.join(OUT, "vol_model_v2.csv"), dtype={"code": str})
    d["r2"] = d.underlying.map(dict(zip(vm.code.str.zfill(5), vm.r2_har)))
    uni = pd.read_csv(os.path.join(OUT, "universe.csv"), dtype={"code": str})
    d["name"] = d.underlying.map(dict(zip(uni.code.str.zfill(5), uni.name)))
    d["best_dte"] = d.dte.between(25, 60)
    d["cost_ok"] = d.vwap >= 0.10
    return d, day


def show(d: pd.DataFrame, und: str, want_call: bool):
    sub = d[(d.underlying == und) & (d.call == want_call) & d.iv.notna()]
    sub = sub[(sub.delta.abs() >= 0.10) & (sub.delta.abs() <= 0.95)]
    if not len(sub):
        print(f"  {und} 没有{'认购' if want_call else '认沽'}权证")
        return
    name = sub.name.iloc[0]
    S = sub.S.iloc[0]
    r2 = sub.r2.iloc[0]
    side = "认购" if want_call else "认沽"
    print("=" * 104)
    print(f"{und} {name}  {side}   标的现价 {S:.2f}   "
          f"该标的波动率可预测性 R² = {r2:.2f}" if pd.notna(r2)
          else f"{und} {name}  {side}   标的现价 {S:.2f}")
    if pd.notna(r2) and r2 < 0.2:
        print(f"  ⚠ R² 低于 0.2：这只标的的波动率不可预测，gap 可能是测量误差")
    print("=" * 104)
    sub = sub.sort_values("gap", ascending=False)
    print(f"{'代码':7s}{'行权':>8s}{'价外':>7s}{'剩':>4s}{'均价':>8s}"
          f"{'自算IV':>8s}{'最低波动':>9s}{'gap':>7s}{'Delta':>6s}"
          f"{'街货':>6s}{'成交万':>7s}  标")
    for r in sub.itertuples():
        tag = []
        if r.gap > 3:
            tag.append("便宜")
        elif r.gap < -3:
            tag.append("偏贵")
        if r.best_dte:
            tag.append("期限优")
        if r.cost_ok:
            tag.append("成本可")
        print(f"{r.code:7s}{r.strike:>8.2f}{r.otm:>+7.1f}{r.dte:>4d}"
              f"{r.vwap:>8.4f}{r.iv:>7.1f}%{r.vmin:>8.1f}%{r.gap:>+6.1f}"
              f"{r.delta:>+6.2f}{r.out_pct:>5.1f}%{r.volume/1e4:>7.0f}  "
              f"{'·'.join(tag)}")
    print()
    print("  说明：gap = min(RV20,RV60,RV120) − 自算IV，越高越便宜")
    print("        期限优 = 剩余 25~60 天（信号最强区间）")
    print("        成本可 = 均价 ≥0.10（单边价差 ≤1%）")


def main():
    d, day = load()
    args = [a for a in sys.argv[1:]]
    if len(args) < 2:
        print(f"数据日 {day.date()}   有认沽/认购且可算 IV 的标的：")
        t = (d[d.iv.notna()].groupby("underlying")
             .agg(name=("name", "first"), 购=("call", "sum"),
                  沽=("call", lambda x: (~x).sum()),
                  R2=("r2", "first"))
             .reset_index())
        t["沽"] = d[d.iv.notna()].groupby("underlying").call.apply(
            lambda x: (~x).sum()).values
        print(t.sort_values("R2", ascending=False).head(25).to_string(index=False))
        print("\n用法: python -m lens3.pick <标的代码> <call|put>")
        return

    und = args[0].zfill(5)
    side = args[1].lower()
    if side not in ("call", "put", "c", "p"):
        print("方向只能是 call 或 put")
        return
    show(d, und, side in ("call", "c"))


if __name__ == "__main__":
    main()
