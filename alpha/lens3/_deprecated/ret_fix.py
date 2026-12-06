# -*- coding: utf-8 -*-
"""重建前向收益：按交易日历对齐，而不是按观测行数位移。

修正的两个 bug：

    ① shift(-20) 是按观测行数，不是交易日数
       权证中位只有 20 条观测、密度 0.53（44% 不是每天成交）。
       shift(-20) 的实际跨度中位 22 个交易日，但 32.7% 超过 25 天、
       11% 超过 40 天。把跨度不等的收益都按 20 日年化，会放大 1~3 倍。

    ② 均值可能被少数极端值主导
       认沽权证价格低（0.03 起），一次暴涨可以 +900%。
       等权组合里一两只这样的票就能把均值拉起来，而中位数可能为负。
       必须同时看中位数、去极值后的均值、以及最大单笔贡献。

修正做法：
    - 前向收益按【交易日序号】对齐：t 日买入，t+20 个交易日卖出
    - 使用全市场交易日历，不用权证自己的成交记录
    - 同时报告均值、中位数、winsorized 均值、top1% 贡献占比
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dw2

OUT = dw2.OUT
H = 20


def build() -> pd.DataFrame:
    p = os.path.join(OUT, "panel_v2.pkl")
    d = pd.read_pickle(p)
    d = dw2.prepare(d)
    d = d[d.ret_fwd.notna()] if "ret_fwd" in d.columns else d

    # 全市场交易日历
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)

    # 按交易日序号对齐价格：每只权证建成日期→VWAP 的映射
    d = d.sort_values(["code", "di"])
    px = d.set_index(["code", "di"]).vwap

    # 目标日 = 同一权证在 di+20 上的 VWAP
    idx = pd.MultiIndex.from_arrays(
        [d.code.values, d.di.values + H], names=["code", "di"])
    fwd = px.reindex(idx)
    d["vwap_fwd"] = fwd.values
    d["horizon_days"] = H
    d["ret"] = d.vwap_fwd / d.vwap - 1
    return d


def describe_returns(x: pd.Series, label: str):
    x = x.dropna()
    if len(x) < 10:
        return
    q99 = x.quantile(0.99)
    q01 = x.quantile(0.01)
    w = x.clip(q01, q99)
    top1 = x.nlargest(max(int(len(x) * 0.01), 1)).sum() / x.sum() if x.sum() else np.nan
    print(f"  {label:22s} n={len(x):7d}  均值 {x.mean()*100:+8.2f}%  "
          f"中位 {x.median()*100:+7.2f}%  去极值均值 {w.mean()*100:+7.2f}%  "
          f"top1%贡献 {top1*100:5.0f}%")


def main():
    d = build()
    d = d.dropna(subset=["ret", "gap", "delta"])
    d = d[(d.vwap >= dw2.MIN_PRICE) & (d.volume >= dw2.MIN_VOLUME)
          & d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)
          & d.ret.between(-0.99, 20)]
    d["call"] = d.cp.str.lower().str.startswith("call")
    print(f"样本 {len(d):,} 行  {d.code.nunique():,} 只  {d.date.nunique()} 天\n")

    print("=" * 96)
    print("一、单笔收益分布：均值 vs 中位数")
    print("=" * 96)
    describe_returns(d.ret, "全部权证")
    describe_returns(d[~d.call].ret, "认沽")
    describe_returns(d[d.call].ret, "认购")

    print()
    print("=" * 96)
    print("二、最好 10%（按 gap）的收益分布")
    print("=" * 96)
    recs = []
    for dt, g in d.groupby("date"):
        if len(g) < 150:
            continue
        n = max(int(len(g) * 0.10), 15)
        recs.append(g.nlargest(n, "gap"))
    T = pd.concat(recs) if recs else pd.DataFrame()
    if len(T):
        describe_returns(T.ret, "全部")
        describe_returns(T[~T.call].ret, "其中认沽")
        describe_returns(T[T.call].ret, "其中认购")

    print()
    print("=" * 96)
    print("三、逐日组合：均值 vs 中位数（这才是交易员实际拿到的）")
    print("=" * 96)
    for name, sub in (("全部", d), ("只认沽", d[~d.call]),
                      ("只认购", d[d.call])):
        pr = []
        for dt, g in sub.groupby("date"):
            if len(g) < 80:
                continue
            n = max(int(len(g) * 0.10), 10)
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
            print(f"    {c:7s} 20日均 {x.mean()*100:+8.2f}%  "
                  f"年化 {ann:+10.1f}%  t {t:+6.2f}  "
                  f"正收益 {(x>0).sum()}/{len(x)}")

    print()
    print("=" * 96)
    print("四、结论")
    print("=" * 96)
    print("  若均值 >> 中位数，说明收益由少数极端值主导，")
    print("  这种分布下等权组合的实际体验（中位数）远差于回测均值。")
    print("  若认沽的均值与中位数同为正，才说明认沽优势是真实的。")


if __name__ == "__main__":
    main()
