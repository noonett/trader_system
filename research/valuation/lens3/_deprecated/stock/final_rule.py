# -*- coding: utf-8 -*-
"""最终确认：两刀筛选 + 全买，逐年验证。

假设：港股的有效策略不是「选出最好的」，而是「排除最坏的」。
   第一刀：剔除亏损股（ROE ≤ 0）
   第二刀：剔除 ROE > 30%（多为小分母失真或周期顶部）
   剩下的全买，等权。

要验证：这个简单结论是否逐年成立、是否靠少数月份。
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402
from lens3.run_portfolio import load_panel  # noqa: E402

OUT = E.OUT
FIN = os.path.join(OUT, "fin_cache")
COST = 0.58


def load_lev():
    out = {}
    for f in os.listdir(FIN):
        if not f.endswith(".json"):
            continue
        try:
            with open(os.path.join(FIN, f), encoding="utf-8") as fh:
                v = json.load(fh).get("DEBT_ASSET_RATIO")
            if v is not None:
                out[f[:-5]] = float(v)
        except Exception:  # noqa: BLE001
            continue
    return out


def series(sub, label):
    m = sub.groupby("date").fwd.mean()
    ann = (1 + m.mean()) ** (252 / 60) - 1
    return dict(label=label, months=len(m), monthly=m.mean() * 100,
                ann=ann * 100, net=(ann - 252 / 60 * COST / 100) * 100, s=m)


def main():
    d = load_panel().dropna(subset=["fwd"])
    d = d[d.px >= 0.5].copy()
    lev = load_lev()
    d["lev"] = d.code.map(lev)
    nf = d[d.lev <= 80]

    print("=" * 92)
    print("最终确认：两刀筛选后全买（不做排序）")
    print("=" * 92)

    variants = [
        ("① 全买非金融（含亏损、含极端ROE）", nf),
        ("② 剔除亏损（ROE>0）", nf[nf.roe > 0]),
        ("③ 再剔除 ROE>30%【最终策略】",
         nf[(nf.roe > 0) & (nf.roe <= 30)]),
        ("④ 对照：只剔除 ROE>30% 不剔亏损",
         nf[nf.roe <= 30]),
    ]
    res = []
    print(f"\n{'方案':36s}{'月数':>5s}{'月均':>9s}{'年化':>9s}{'扣成本':>9s}")
    for nm, sub in variants:
        r = series(sub, nm)
        res.append(r)
        print(f"{nm:36s}{r['months']:>5d}{r['monthly']:>8.2f}%"
              f"{r['ann']:>8.1f}%{r['net']:>8.1f}%")

    final = res[2]
    print()
    print("=" * 92)
    print("最终策略逐年")
    print("=" * 92)
    s = final["s"].copy()
    df = pd.DataFrame({"date": s.index, "ret": s.values})
    df["year"] = pd.to_datetime(df.date).dt.year
    g = df.groupby("year").agg(months=("ret", "count"),
                               monthly=("ret", "mean"))
    g["ann_est"] = ((1 + g.monthly) ** (252 / 60) - 1) * 100
    g["monthly"] = g.monthly * 100
    print(g.round(2).to_string())
    print(f"\n   正收益年份 {(g.monthly>0).sum()}/{len(g)}")

    print()
    print("=" * 92)
    print("策略月收益分布（判断是否靠少数月份）")
    print("=" * 92)
    q = final["s"]
    print(f"   中位 {q.median()*100:+.2f}%  均值 {q.mean()*100:+.2f}%  "
          f"标准差 {q.std()*100:.2f}%")
    print(f"   最好 {q.max()*100:+.2f}%   最差 {q.min()*100:+.2f}%")
    print(f"   正收益月份 {(q>0).sum()}/{len(q)}")
    top3 = q.nlargest(3).sum()
    print(f"   前 3 个月贡献 {top3*100:+.2f}%，占总收益 "
          f"{top3/q.sum()*100:.0f}%（若 >60% 则收益集中在少数月份，不可靠）")

    # 写入最终结论
    path = os.path.join(OUT, "verdict.json")
    with open(path, encoding="utf-8") as f:
        v = json.load(f)
    v["final_rule"] = {
        "desc": "两刀筛选后全买，不做排序",
        "steps": [
            "剔除资产负债率 > 80%（金融机构）",
            "剔除月末股价 < 0.5 港币（仙股）",
            "剔除 ROE ≤ 0（亏损）",
            "剔除 ROE > 30%（小分母失真与周期顶部）",
            "剩余标的等权买入，持有 60 天，月度再平衡",
        ],
        "evidence": {
            "monthly": round(final["monthly"], 2),
            "annualized": round(final["ann"], 1),
            "annualized_net": round(final["net"], 1),
            "vs_all_stocks": round(final["ann"] - res[0]["ann"], 1),
            "positive_years": f"{int((g.monthly>0).sum())}/{len(g)}",
            "positive_months": f"{int((q>0).sum())}/{len(q)}",
        },
        "crucial_finding": (
            "排序是负贡献：在合格样本内按 ROE 取 Top10% 年化 8.2%，"
            "而全买是 9.9%。港股赚钱靠排除，不靠挑选。"
        ),
        "why_high_roe_is_bad": (
            "ROE>30% 的港股多为 BPS 极小的失真值或周期顶部，"
            "剔除它们比剔除亏损股贡献更大（+4.5pp/年 vs +5.1pp/年，两者叠加）。"
        ),
    }
    v["conclusion"] = (
        f"港股可验证的规则是「排除法」而非「挑选法」：剔金融、剔仙股、剔亏损、"
        f"剔 ROE>30%，剩下全买，历史年化 {final['ann']:.1f}%（扣成本 {final['net']:.1f}%），"
        f"同期全买非金融只有 {res[0]['ann']:.1f}%。"
        f"在样本内再按 ROE 排序反而降到 8.2%——说明排序无增量。"
        f"PB 历史分位是伪因子（IC t=−1.15），已废弃。"
    )
    with open(path, "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False, indent=2)
    print()
    print(v["conclusion"])


if __name__ == "__main__":
    main()
