# -*- coding: utf-8 -*-
"""这条规则到底是哪 12 家公司？——把「规则」还原成「名单」。

修复 ROE 后，认沽 ROE 10~20% 的 R=1.95 显著，
但只涉及 12 个标的、40 个独立下注。

本脚本列出这 12 家，并检查：
    ① 是不是集中在某个行业/某个时期
    ② 去掉任意一家后 R 还剩多少（稳健性）
    ③ 它们的共同特征是什么
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    eq = pd.read_pickle(os.path.join(OUT, "panel_fix_h20.pkl"))
    eq["date"] = pd.to_datetime(eq.date)

    # 标的名称
    names = {}
    uni = os.path.join(OUT, "universe.csv")
    if os.path.exists(uni):
        u = pd.read_csv(uni, dtype={"code": str})
        names = dict(zip(u.code.str.zfill(5), u.name))

    s = eq[(~eq.call) & (eq.roe >= 10) & (eq.roe < 20) & (eq.gap_q == 4)]
    ok = s[s.und_fwd <= 0]
    no = s[s.und_fwd > 0]

    print("=" * 96)
    print("一、这 12 家公司")
    print("=" * 96)
    g = ok.groupby("underlying").agg(
        样本=("ret", "size"),
        天数=("date", "nunique"),
        平均收益=("ret", "mean"),
        ROE中位=("roe", "median"))
    g = g.sort_values("样本", ascending=False)
    print(f"  {'代码':8s}{'名称':16s}{'样本':>6s}{'天数':>6s}"
          f"{'ROE中位':>9s}{'平均收益':>10s}")
    for u, r in g.iterrows():
        nm = str(names.get(u, ""))[:14]
        print(f"  {u:8s}{nm:16s}{int(r.样本):>6d}{int(r.天数):>6d}"
              f"{r.ROE中位:>8.1f}%{r.平均收益*100:>+9.1f}%")
    print(f"\n  合计 {len(g)} 家，{int(g.样本.sum())} 个观测")

    print()
    print("=" * 96)
    print("二、去掉任意一家后 R 还剩多少")
    print("=" * 96)
    # 基准
    a0 = ok.groupby("date").ret.mean()
    b0 = no.groupby("date").ret.mean()
    R0 = a0.mean() / abs(b0.mean())
    print(f"  基准 R = {R0:.2f}  （对 {len(a0)} 天 / 错 {len(b0)} 天）")
    print(f"\n  {'剔除':16s}{'R':>7s}{'变化':>9s}{'对天数':>7s}")
    for u in g.index:
        a = ok[ok.underlying != u].groupby("date").ret.mean()
        b = no[no.underlying != u].groupby("date").ret.mean()
        if len(a) < 5 or len(b) < 5 or b.mean() >= 0:
            continue
        R = a.mean() / abs(b.mean())
        nm = str(names.get(u, ""))[:12]
        print(f"  {u} {nm:12s}{R:>7.2f}{(R-R0)/R0*100:>+8.0f}%{len(a):>7d}")

    print()
    print("=" * 96)
    print("三、时间分布：是不是集中在某几个月")
    print("=" * 96)
    mm = ok.copy()
    mm["month"] = mm.date.dt.to_period("M")
    cnt = mm.groupby("month").size()
    print(f"  有样本的月份 {len(cnt)} 个，最多 {int(cnt.max())} 个，"
          f"最少 {int(cnt.min())} 个")
    print(f"  {cnt.to_string()}")

    print()
    print("=" * 96)
    print("四、这 12 家的共同特征")
    print("=" * 96)
    core = pd.read_pickle(os.path.join(OUT, "panel_core.pkl"))
    uv = pd.read_pickle(os.path.join(OUT, "uv_core.pkl"))
    m = (core[["underlying", "date"]].drop_duplicates()
         .merge(uv, on=["underlying", "date"], how="left"))
    m["vmin"] = m[["rv20", "rv60", "rv120"]].min(axis=1)
    grp = m[m.underlying.isin(g.index)]
    rest = m[~m.underlying.isin(g.index)]
    print(f"  {'指标':14s}{'这 12 家':>12s}{'其余':>12s}")
    print(f"  {'RV20 中位':14s}{grp.rv20.median():>11.1f}%"
          f"{rest.rv20.median():>11.1f}%")
    print(f"  {'vmin 中位':14s}{grp.vmin.median():>11.1f}%"
          f"{rest.vmin.median():>11.1f}%")
    sub = eq[eq.underlying.isin(g.index)]
    print(f"  {'股价中位':14s}{sub.S.median():>12.2f}"
          f"{eq[~eq.underlying.isin(g.index)].S.median():>12.2f}")
    print(f"  {'认沽 gap 中位':14s}"
          f"{s[s.underlying.isin(g.index)].gap.median():>11.1f}"
          f"{eq[(~eq.call)].gap.median():>12.1f}")

    print()
    print("=" * 96)
    print("结论")
    print("=" * 96)
    print("  若「去掉任一家 R 都明显下降」→ 结论依赖个别标的，不是普遍规律。")
    print("  若「时间分布集中在少数月份」→ 是特定行情的产物。")


if __name__ == "__main__":
    main()
