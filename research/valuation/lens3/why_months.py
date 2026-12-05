# -*- coding: utf-8 -*-
"""为什么 2026-02 / 03 / 05 三个月收益特别高？

要回答的问题：
    如果这三个月的赢家集中是认沽、而同期标的是下跌的，
    那这个「波动率定价信号」实际上是一个伪装的方向赌注。
    那样的话它就不是独立信号，而只是「在市场下跌时买认沽」的另一种说法。

检验：
    1) 每个月最好那 10% 的构成：认购 vs 认沽比例
    2) 这些标的当月涨跌多少
    3) 收益是来自方向（标的涨跌）还是来自波动率（IV 变化）
    4) 高收益月份与低收益月份在这几项上有什么差别
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dw2

OUT = dw2.OUT


def main():
    p = os.path.join(OUT, "bt_time.pkl")
    if not os.path.exists(p):
        print("缺少 bt_time.pkl")
        return
    d = pd.read_pickle(p)
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["ret20", "gapmin"])
    d["call"] = d.cp.str.lower().str.startswith("call")
    d["month"] = d.date.dt.to_period("M")

    # 每月选 top 10%
    recs = []
    for dt, g in d.groupby("date"):
        if len(g) < 150:
            continue
        n = max(int(len(g) * 0.10), 15)
        top = g.nlargest(n, "gapmin")
        recs.append(dict(
            date=dt, month=dt.to_period("M"), n=len(top),
            ret=top.ret20.mean(),
            call_share=top.call.mean() * 100,
            gap=top.gapmin.mean(),
            iv=top.iv.mean(),
            dte=top.dte.mean(),
            px=top.vwap.median(),
            # 标的 20 日涨跌：用权证收益反推不可行，直接用标的列
            und_ret20=np.nan,
        ))
    T = pd.DataFrame(recs)
    T["month"] = pd.to_datetime(T.date).dt.to_period("M")

    # 标的前向 20 日收益
    uv = d.groupby(["underlying", "date"]).S.first().reset_index()
    uv = uv.sort_values(["underlying", "date"])
    uv["und_fwd20"] = (uv.groupby("underlying").S.shift(-20) / uv.S - 1) * 100
    m = d.merge(uv[["underlying", "date", "und_fwd20"]], on=["underlying", "date"],
                how="left")
    und = []
    for dt, g in m.groupby("date"):
        if len(g) < 150:
            continue
        n = max(int(len(g) * 0.10), 15)
        top = g.nlargest(n, "gapmin")
        und.append(dict(date=dt, und_ret=top.und_fwd20.mean()))
    U = pd.DataFrame(und)
    T = T.merge(U, on="date", how="left")

    g = T.groupby("month").agg(
        期数=("ret", "count"), 收益=("ret", "mean"),
        认沽占比=("call_share", lambda x: 100 - x.mean()),
        标的涨跌=("und_ret", "mean"),
        平均gap=("gap", "mean"), 平均IV=("iv", "mean"),
        平均DTE=("dte", "mean"), 中位价=("px", "median"))
    g["收益%"] = g.收益 * 100
    g["标的涨跌%"] = g.标的涨跌
    print("=" * 108)
    print("各月最好 10% 的构成")
    print("=" * 108)
    print(f"  {'月份':9s}{'期数':>4s}{'收益%':>9s}{'认沽占比':>9s}"
          f"{'标的20日涨跌%':>13s}{'平均gap':>9s}{'平均IV':>8s}{'中位价':>8s}")
    for idx, r in g.iterrows():
        print(f"  {str(idx):9s}{int(r.期数):>4d}{r['收益%']:>+8.1f}%"
              f"{r.认沽占比:>8.0f}%{r['标的涨跌%']:>+12.1f}%"
              f"{r.平均gap:>+8.1f}{r.平均IV:>7.1f}%{r.中位价:>8.3f}")

    # 相关性：收益 与 认沽占比 / 标的涨跌
    print()
    print("=" * 108)
    print("收益来源归因")
    print("=" * 108)
    for col, nm in (("认沽占比", "认沽占比"), ("标的涨跌%", "标的20日涨跌")):
        x = g[col].values
        y = g["收益%"].values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() > 3:
            c = np.corrcoef(x[ok], y[ok])[0, 1]
            print(f"  月度收益 与 {nm:12s} 的相关：{c:+.2f}")
    print()
    print("  解读参考：")
    print("    认沽占比相关为正  → 赚得多是因为买对了方向（跌）")
    print("    标的涨跌相关为负  → 赚得多是因为标的在跌")
    print("    两者都不显著      → 收益主要来自波动率定价本身")

    # 把月份分成高收益组和低收益组
    hi_m = g[g["收益%"] > 10]
    lo_m = g[g["收益%"] <= 0]
    print()
    print("=" * 108)
    print("高收益月份 vs 低收益月份 的结构差异")
    print("=" * 108)
    print(f"  {'组':16s}{'月数':>5s}{'认沽占比':>9s}{'标的涨跌':>10s}"
          f"{'平均gap':>9s}{'中位价':>8s}")
    for nm, sub in (("高收益 (>10%)", hi_m), ("低收益 (≤0%)", lo_m)):
        if len(sub):
            print(f"  {nm:16s}{len(sub):>5d}{sub.认沽占比.mean():>8.0f}%"
                  f"{sub['标的涨跌%'].mean():>+9.1f}%"
                  f"{sub.平均gap.mean():>+8.1f}{sub.中位价.median():>8.3f}")

    # 决定性检验：如果每天都买同样方向的权证，收益如何
    print()
    print("=" * 108)
    print("决定性检验：信号是否只是「下跌时买认沽」的伪装")
    print("=" * 108)
    checks = []
    for dt, grp in d.groupby("date"):
        if len(grp) < 150:
            continue
        n = max(int(len(grp) * 0.10), 15)
        top = grp.nlargest(n, "gapmin")
        n_call = top.call.sum()
        n_put = (~top.call).sum()
        checks.append(dict(date=dt, n_call=n_call, n_put=n_put,
                           ret_call=top[top.call].ret20.mean() if n_call else np.nan,
                           ret_put=top[~top.call].ret20.mean() if n_put else np.nan))
    C = pd.DataFrame(checks)
    print(f"  全部交易日中，最好 10% 的平均构成："
          f"认购 {C.n_call.mean():.0f} 只 / 认沽 {C.n_put.mean():.0f} 只")
    print(f"  认购部分平均收益 {C.ret_call.mean()*100:+.2f}%")
    print(f"  认沽部分平均收益 {C.ret_put.mean()*100:+.2f}%")
    print()
    print("  如果认沽贡献了绝大部分收益，说明信号偏向认沽；")
    print("  如果两者都正，说明信号本身有效而非靠方向。")


if __name__ == "__main__":
    main()
