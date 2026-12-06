# -*- coding: utf-8 -*-
"""二维规则的稳定性检验：分月、分段、集中度。

已验证的规则（verify_dir_confound，条件于方向正确）：
    买认购 → 低 ROE（Q1）+ 高 gap   → 高 gap 组内 +58.8%
    买认沽 → 中高 ROE（Q3-Q4）+ 高 gap → 高 gap 组内 +47.7%~+53.1%
    且已验证这不是方向造成的（ROE 各档的标的方向极差仅 1.55pp）

本脚本检验这条规则是否稳定：
    ① 分月收益
    ② 前半段 vs 后半段
    ③ 前 3 个月贡献占比（若 >60% 判为不稳健）
    ④ 逐日正收益率
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d.pkl"))
    d["date"] = pd.to_datetime(d["date"])
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    uv = (d.groupby(["underlying", "di"]).S.first().reset_index()
          .sort_values(["underlying", "di"]))
    uv["und_fwd"] = uv.groupby("underlying").S.shift(-20) / uv.S - 1
    d = d.merge(uv[["underlying", "di", "und_fwd"]], on=["underlying", "di"],
                how="left")
    d = d.dropna(subset=["und_fwd"])

    # 规则定义
    rules = {
        "认购·方向对·ROE Q1": d[d.call & (d.und_fwd > 0) & (d.roe_q == 0)],
        "认沽·方向对·ROE Q3": d[(~d.call) & (d.und_fwd <= 0) & (d.roe_q == 2)],
        "认沽·方向对·ROE Q4": d[(~d.call) & (d.und_fwd <= 0) & (d.roe_q == 3)],
    }

    print("=" * 96)
    print("规则定义（每条规则内再取 gap 最高 20%）")
    print("=" * 96)
    for nm, s in rules.items():
        if not len(s):
            continue
        print(f"  {nm:24s} 样本 {len(s):>7,}   天数 {s.date.nunique():>3}   "
              f"gap 中位 {s.gap.median():+.1f}")

    print()
    print("=" * 96)
    print("一、逐日收益（每组取 gap 最高 20%）")
    print("=" * 96)
    series = {}
    for nm, s in rules.items():
        vals = []
        for dt, g in s.groupby("date"):
            if len(g) < 5:
                continue
            n = max(int(len(g) * 0.20), 3)
            vals.append(dict(date=dt, ret=g.nlargest(n, "gap").ret.mean()))
        S = pd.DataFrame(vals).dropna()
        if len(S) < 10:
            continue
        series[nm] = S
        t = S.ret.mean() / (S.ret.std(ddof=1) / math.sqrt(len(S.ret)))
        print(f"  {nm:24s} 天数 {len(S):>3}   20日均 {S.ret.mean()*100:+7.2f}%   "
              f"中位 {S.ret.median()*100:+7.2f}%   t {t:+6.2f}   "
              f"正收益 {(S.ret>0).sum()}/{len(S)}")

    print()
    print("=" * 96)
    print("二、分月")
    print("=" * 96)
    for nm, S in series.items():
        S = S.copy()
        S["month"] = pd.to_datetime(S.date).dt.to_period("M")
        g = S.groupby("month").ret.agg(["count", "mean"])
        print(f"\n  【{nm}】")
        line = "    "
        for m, r in g.iterrows():
            line += f"{str(m)[-2:]}月 {r['mean']*100:+6.1f}%({int(r['count'])})  "
            if len(line) > 90:
                print(line)
                line = "    "
        if line.strip():
            print(line)
        tot = g["mean"].sum()
        if abs(tot) > 1e-9:
            top3 = g["mean"].nlargest(3).sum()
            print(f"    正收益月份 {(g['mean']>0).sum()}/{len(g)}   "
                  f"前3月贡献 {top3/tot*100:.0f}%")

    print()
    print("=" * 96)
    print("三、前半段 vs 后半段")
    print("=" * 96)
    for nm, S in series.items():
        S = S.sort_values("date")
        mid = len(S) // 2
        a = S.ret.iloc[:mid]
        b = S.ret.iloc[mid:]
        ta = a.mean() / (a.std(ddof=1) / math.sqrt(len(a))) if len(a) > 2 else np.nan
        tb = b.mean() / (b.std(ddof=1) / math.sqrt(len(b))) if len(b) > 2 else np.nan
        print(f"  {nm:24s} 前半 {a.mean()*100:+7.2f}%(t={ta:+.2f})   "
              f"后半 {b.mean()*100:+7.2f}%(t={tb:+.2f})   "
              f"{'同号' if a.mean()*b.mean() > 0 else '★异号'}")

    print()
    print("=" * 96)
    print("四、三条规则的合并组合")
    print("=" * 96)
    allp = []
    for nm, S in series.items():
        allp.append(S.ret)
    if allp:
        M = pd.concat(allp)
        t = M.mean() / (M.std(ddof=1) / math.sqrt(len(M)))
        print(f"  合并 {len(M)} 个观测   均值 {M.mean()*100:+.2f}%   "
              f"中位 {M.median()*100:+.2f}%   t {t:+.2f}   正收益 {(M>0).mean()*100:.0f}%")
        print(f"  注意：这是三条规则各自 gap 最高 20% 的名义平均，")
        print(f"  不是组合收益（三条规则通常不能同时持有）")


if __name__ == "__main__":
    main()
