# -*- coding: utf-8 -*-
"""覆盖率审计：从港交所原始数据到分析样本，每一层丢了多少、为什么。

回答「是不是都扫过了」必须先把漏斗算清楚。

七层漏斗：
    ① 港交所原始行数
    ② 能算 VWAP（成交额/成交量，且落在当日高低区间内）
    ③ 有标的日线（可算 RV/S）
    ④ 能反解 IV
    ⑤ 通过可交易性过滤（价格、成交量、delta、DTE、价外）
    ⑥ 能算前向收益与标的方向
    ⑦ 进入变量扫描（gap 分位可算）
并分认购 / 认沽两侧报。
"""
from __future__ import annotations

from . import dwcore

import os

import numpy as np
import pandas as pd

OUT = dwcore.OUT


def main():
    p = dwcore.build_panel()
    total = len(p)
    print("=" * 96)
    print("一、漏斗（全部 vs 认购 vs 认沽）")
    print("=" * 96)
    rows = []

    def rec(step, d):
        c = int(d.call.sum()) if "call" in d.columns else 0
        q = int((~d.call).sum()) if "call" in d.columns else 0
        rows.append((step, len(d), c, q))
        print(f"  {step:44s}{len(d):>9,}{c:>9,}{q:>9,}")

    print(f"  {'层级':44s}{'合计':>9s}{'认购':>9s}{'认沽':>9s}")
    p2 = p.copy()
    p2["call"] = p2.cp.str.lower().str.startswith("call")
    rec("① 港交所原始行", p2)

    p3 = p2[p2.vwap.notna() & (p2.vwap > 0)].copy()
    rec("② 能算 VWAP", p3)

    p4 = p3[p3.px_ok].copy()
    rec("③ VWAP 落在当日高低区间内", p4)

    d = dwcore.prepare(p4)
    rec("④ 有标的日线（可算 RV/S）", d)

    d5 = d[d.iv.notna()].copy()
    rec("⑤ 能反解 IV", d5)

    d6 = d5[d5.d_bs.notna()].copy()
    rec("⑥ 能算 BS delta", d6)

    d7 = d6[(d6.vwap >= dwcore.MIN_PRICE)
            & (d6.volume >= dwcore.MIN_VOLUME)].copy()
    rec("⑦ 价格≥0.03 且成交量≥20万", d7)

    d8 = d7[d7.d_bs.abs().between(0.15, 0.85)].copy()
    rec("⑧ |delta| 在 0.15~0.85", d8)

    d9 = d8[d8.dte >= 25].copy()
    rec("⑨ 剩余期限 ≥25 天", d9)

    d10 = d9.copy()
    d10["otm_abs"] = np.where(d10.call,
                              (d10.strike / d10.S - 1) * 100,
                              (1 - d10.strike / d10.S) * 100)
    d11 = d10[d10.otm_abs.abs() <= 40].copy()
    rec("⑩ |价外| ≤40%", d11)

    # ⑪ 前向收益 + 标的方向
    d11["ret"] = dwcore.forward_return(d11, 20)
    cal = sorted(d11.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d11["di"] = d11.date.map(pos)
    uv = d11.groupby(["underlying", "di"]).S.first().reset_index()
    fx = []
    for u, g in uv.groupby("underlying"):
        s = g.set_index("di").S.reindex(range(len(cal)))
        f = s.shift(-20) / s - 1
        fx.append(pd.DataFrame({"underlying": u, "di": f.index,
                                "und_fwd": f.values}))
    fx = pd.concat(fx, ignore_index=True)
    d12 = d11.merge(fx, on=["underlying", "di"], how="left")
    d12 = d12.dropna(subset=["ret", "und_fwd"]).copy()
    rec("⑪ 能算前向收益与标的方向", d12)

    # 这一步问的是「能不能算出 gap 分位」，不是「选出前 20%」。
    # 所以这里用 qcut 是**对的**，不要按"分位一律用 rank(pct)"去改——
    # 换成 rank(pct) 会把语义从「可行性」变成「选样」，数字从 100% 掉到 20%，
    # 那是在改口径而不是修 bug。
    # 实测（2026-12-07）：当日该侧唯一 gap 值 < 5 的组合 0 个，qcut 从不塌缩，
    # 所以这一步目前没有任何假阴性。
    d12["gap_q"] = d12.groupby(["date", "call"])["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d13 = d12[d12.gap_q.notna()].copy()
    rec("⑫ gap 分位可算（进入扫描）", d13)

    print()
    print("=" * 96)
    print("二、各层的流失原因")
    print("=" * 96)
    prev = total
    for step, n, _, _ in rows[1:]:
        drop = prev - n
        print(f"  {step:44s} 减少 {drop:>9,}  ({drop/prev*100:5.1f}%)")
        prev = n

    print()
    print("=" * 96)
    print("三、关键：从原始到扫描样本的保留率")
    print("=" * 96)
    fin = len(d13)
    print(f"  原始行     {total:>12,}")
    print(f"  扫描样本   {fin:>12,}")
    print(f"  保留率     {fin/total*100:>11.2f}%")

    final_c = int(d13.call.sum())
    final_p = int((~d13.call).sum())
    print(f"\n  认购 {final_c:,}（占扫描样本 {final_c/fin*100:.1f}%）   "
          f"认沽 {final_p:,}（{final_p/fin*100:.1f}%）")

    print()
    print("=" * 96)
    print("四、覆盖面：标的与权证只数")
    print("=" * 96)
    print(f"  {'层级':30s}{'权证只数':>10s}{'标的数':>8s}{'天数':>7s}")
    for lab, dd in (("原始", p2), ("扫描样本", d13)):
        print(f"  {lab:30s}{dd.code.nunique():>10,}"
              f"{dd.underlying.nunique():>8}{dd.date.nunique():>7}")

    print()
    print("=" * 96)
    print("五、被排除的是哪一类（按 DTE / 价外 分布）")
    print("=" * 96)
    excl = d8[~d8.index.isin(d11.index)]
    if len(excl):
        print(f"  被可交易性过滤排除的 {len(excl):,} 条中：")
        for lo_, hi_, lab in ((25, 60, "25-60天"), (61, 120, "61-120天"),
                              (121, 250, "121-250天"), (251, 9999, "251天+")):
            s = excl[excl.dte.between(lo_, hi_)]
            print(f"    {lab:10s}{len(s):>9,}")
        ex = excl.copy()
        ex["otm_abs"] = np.where(ex.call, (ex.strike / ex.S - 1) * 100,
                                 (1 - ex.strike / ex.S) * 100)
        print(f"    |价外|>40%  {int((ex.otm_abs.abs() > 40).sum()):>9,}")
        print(f"    |delta|<0.15 {int((ex.d_bs.abs() < 0.15).sum()):>9,}")

    d13.to_pickle(os.path.join(OUT, "coverage_final.pkl"))


if __name__ == "__main__":
    main()
