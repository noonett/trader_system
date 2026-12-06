# -*- coding: utf-8 -*-
"""ROE 到底多久更新一次，以及这对规则意味着什么。

问题来源：使用者问「ROE 之类的不是每天都更新的吗」。

事实：
    ROE 依赖财报，港股是半年报。数据里每只股票只有 9 期
    （2022-06 ~ 2026-06，每年 6/12 月各一期）。
    加上 90 天 PIT 滞后，它在回测里是个一年变化 1~2 次的阶梯变量。

要检验的三个后果：
    ① 财报频率确认
    ② 「ROE 10~20%」涉及多少家不同公司——如果只有几十家常年在这区间，
       那这条规则等于「买一批固定公司」，不是「动态筛选」
    ③ 固定名单 vs 动态区间，效果是否一样
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    print("=" * 90)
    print("一、财报频率")
    print("=" * 90)
    rows = []
    fh = os.path.join(OUT, "fin_hist")
    for f in os.listdir(fh):
        if not f.endswith(".json"):
            continue
        try:
            js = json.loads(open(os.path.join(fh, f), encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if isinstance(js, list):
            for r in js:
                if r.get("rd"):
                    rows.append((f[:-5], r["rd"]))
    d = pd.DataFrame(rows, columns=["code", "rd"])
    d["rd"] = pd.to_datetime(d.rd)
    print("  报告期月份分布：")
    print(d.rd.dt.month.value_counts().sort_index().to_string())
    months = set(d.rd.dt.month.unique())
    print(f"  → {'只有 6/12 月，确认半年报' if months <= {6, 12} else '存在其他月份'}")
    d["avail"] = d.rd + pd.Timedelta(days=90)
    print(f"\n  不同报告期 {d.rd.dt.normalize().nunique()} 个")
    print(f"  加 90 天滞后后的可用日 {d.avail.dt.normalize().nunique()} 个")
    print(f"  → 一只股票在一年里 ROE 只变 1~2 次")

    eq = pd.read_pickle(os.path.join(OUT, "panel_h20.pkl"))
    eq["date"] = pd.to_datetime(eq.date)

    print()
    print("=" * 90)
    print("二、ROE 10~20% 涉及多少家不同公司")
    print("=" * 90)
    inband = eq[(eq.roe >= 10) & (eq.roe < 20)]
    all_firm = eq.underlying.nunique()
    n_firm = inband.underlying.nunique()
    print(f"  全样本 {all_firm} 个标的，曾进入 10~20% 的 {n_firm} 个 "
          f"({n_firm/all_firm*100:.0f}%)")
    per = inband.groupby("underlying").date.nunique()
    nd = eq.date.nunique()
    print(f"  每家在该区间的天数：中位 {per.median():.0f} / {nd} 天 "
          f"= {per.median()/nd*100:.0f}%")
    print(f"    超过 150 天的 {int((per>150).sum())} 家")
    print(f"    少于 30 天的  {int((per<30).sum())} 家")

    print()
    print("=" * 90)
    print("三、ROE 区间切换频率")
    print("=" * 90)
    u = eq[["underlying", "date", "roe"]].drop_duplicates()
    u = u.sort_values(["underlying", "date"])
    u["band"] = pd.cut(u.roe, [-1e9, 0, 5, 10, 20, 1e9],
                       labels=["<0", "0~5", "5~10", "10~20", ">20"])
    u["prev"] = u.groupby("underlying").band.shift(1)
    chg = u.dropna(subset=["prev"])
    sw = (chg.band != chg.prev).mean() * 100
    print(f"  相邻观测间切换区间的比例：{sw:.1f}%")
    print(f"  → {'ROE 是慢变量，区间标签几乎不变' if sw < 5 else '变化较频繁'}")

    print()
    print("=" * 90)
    print("四、固定名单 vs 动态区间")
    print("=" * 90)
    top = per[per >= 150].index.tolist()
    print(f"  始终在 10~20% 的公司（>150 天）：{len(top)} 家")
    if top:
        print(f"    {top[:12]}")
    hit_dyn = inband[(~inband.call) & (inband.und_fwd <= 0) & (inband.gap_q == 4)]
    print(f"\n  动态区间判断：认沽·方向对 {hit_dyn.ret.mean()*100:+.1f}%  "
          f"样本 {len(hit_dyn)}  独立标的 {hit_dyn.underlying.nunique()}")
    if top:
        sub = eq[eq.underlying.isin(top)]
        hit_fix = sub[(~sub.call) & (sub.und_fwd <= 0) & (sub.gap_q == 4)]
        print(f"  固定名单（{len(top)} 家，不看当期 ROE）："
              f"认沽·方向对 {hit_fix.ret.mean()*100:+.1f}%  "
              f"样本 {len(hit_fix)}")
        print(f"\n  → 若两者接近，说明动态判断没有额外价值，"
              f"规则退化为「买这 {len(top)} 家」")

    print()
    print("=" * 90)
    print("五、结论")
    print("=" * 90)
    print("  ROE 不是每天更新的——港股半年报，加 90 天滞后，一年变 1~2 次。")
    if n_firm and per.median() / nd > 0.5:
        print(f"  且 {n_firm} 家里多数长期留在该区间，"
              f"说明这条规则本质上是「选一批公司」而非「动态筛选」。")
        print("  这在实盘上更简单（名单稳定），但也意味着：")
        print("    ① 没有新的入选机会，只能等成分变化")
        print("    ② 一旦某个行业整体进入该区间，会形成集中持仓")
    print("  要真正「每天更新」的 ROE，需要分析师预期数据（我没有）")


if __name__ == "__main__":
    main()
