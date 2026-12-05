# -*- coding: utf-8 -*-
"""最终分解：收益到底来自「剔除亏损股」还是「按 ROE 排序」。

前面的检验显示：
    全样本基准              1.01%/月  → 4.3%/年
    仅盈利股（ROE>0）基准     1.68%/月  → 7.2%/年
    盈利股中再按 ROE 取 Top10% 1.89%/月  → 8.2%/年

也就是说：+2.9%/年来自「不买亏损股」，只有 +1.0%/年来自「排序」。
必须把这两件事分开验证，否则会把「过滤」误当成「选股能力」。
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402
from lens3.run_portfolio import build_scores, load_panel  # noqa: E402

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


def port(sub: pd.DataFrame, q: float, factor: str = "roe"):
    """每月取 factor 最高的 q 比例，返回月均与年化。"""
    tops = []
    for t, g in sub.groupby("date"):
        g = g.dropna(subset=[factor, "fwd"])
        if len(g) < 30:
            continue
        n = max(int(len(g) * q), 5)
        tops.append(g.nlargest(n, factor).fwd.mean())
    if not tops:
        return None
    s = pd.Series(tops)
    ann = (1 + s.mean()) ** (252 / 60) - 1
    return dict(months=len(s), monthly=s.mean() * 100, ann=ann * 100,
                net=(ann - 252 / 60 * COST / 100) * 100, series=s)


def main():
    d = load_panel().dropna(subset=["fwd"])
    d = d[d.px >= 0.5].copy()
    lev = load_lev()
    d["lev"] = d.code.map(lev)
    nonfin = d[d.lev <= 80]

    print("=" * 96)
    print("收益分解：过滤 vs 排序")
    print("=" * 96)

    groups = [
        ("全样本（含亏损股）", nonfin),
        ("仅盈利股 ROE>0", nonfin[nonfin.roe > 0]),
        ("盈利且 ROE≤30%", nonfin[(nonfin.roe > 0) & (nonfin.roe <= 30)]),
    ]
    print(f"\n{'样本':26s}{'月数':>5s}{'月均':>9s}{'年化':>9s}{'扣成本':>9s}")
    base = {}
    for nm, sub in groups:
        # 等权全买（不排序）
        m = sub.groupby("date").fwd.mean()
        ann = (1 + m.mean()) ** (252 / 60) - 1
        base[nm] = m.mean()
        print(f"{nm:26s}{len(m):>5d}{m.mean()*100:>8.2f}%{ann*100:>8.1f}%"
              f"{(ann-252/60*COST/100)*100:>8.1f}%")

    print()
    print("=" * 96)
    print("在「盈利且 ROE≤30%」样本内，按 ROE 排序还加多少")
    print("=" * 96)
    sub = nonfin[(nonfin.roe > 0) & (nonfin.roe <= 30)]
    allm = sub.groupby("date").fwd.mean().mean()
    print(f"{'持仓':>8s}{'月均':>9s}{'基准':>9s}{'超额':>9s}{'年化':>9s}{'扣成本':>9s}")
    for q in (0.1, 0.2, 0.3, 0.5, 1.0):
        r = port(sub, q)
        if not r:
            continue
        print(f"{q*100:>7.0f}%{r['monthly']:>8.2f}%{allm*100:>8.2f}%"
              f"{r['monthly']-allm*100:>+8.2f}%{r['ann']:>8.1f}%{r['net']:>8.1f}%")

    print()
    print("=" * 96)
    print("关键对照：三种做法的年化")
    print("=" * 96)
    allm_all = nonfin.groupby("date").fwd.mean().mean()
    m_pos = nonfin[nonfin.roe > 0].groupby("date").fwd.mean().mean()
    r_top = port(sub, 0.1)
    a_all = (1 + allm_all) ** (252 / 60) - 1
    a_pos = (1 + m_pos) ** (252 / 60) - 1
    print(f"  ① 全买非金融        {a_all*100:5.1f}%")
    print(f"  ② 只买盈利股        {a_pos*100:5.1f}%   （比 ① 高 {(a_pos-a_all)*100:+.1f}pp）")
    print(f"  ③ 盈利股中取 ROE Top10% {r_top['ann']:5.1f}%   "
          f"（比 ② 高 {r_top['ann']-a_pos*100:+.1f}pp）")
    print()
    print(f"  → 主要收益来自「不买亏损股」：{(a_pos-a_all)*100:+.1f}pp")
    print(f"  → 排序只贡献：{r_top['ann']-a_pos*100:+.1f}pp")

    # 逐年对照
    print()
    print("=" * 96)
    print("逐年：只买盈利股 vs 盈利+ROE Top10%")
    print("=" * 96)
    sub2 = nonfin[nonfin.roe > 0].copy()
    for t, g in sub2.groupby("date"):
        pass
    tops = {}
    for t, g in sub2.groupby("date"):
        g = g.dropna(subset=["roe", "fwd"])
        if len(g) < 30:
            continue
        n = max(int(len(g) * 0.1), 5)
        tops[t] = (g.nlargest(n, "roe").fwd.mean(), g.fwd.mean())
    tt = pd.DataFrame([(k, v[0], v[1]) for k, v in tops.items()],
                      columns=["date", "top", "bench"])
    tt["year"] = pd.to_datetime(tt.date).dt.year
    g = tt.groupby("year").agg(months=("top", "count"), top=("top", "mean"),
                               bench=("bench", "mean"))
    g["top_pp"] = g.top * 100
    g["bench_pp"] = g.bench * 100
    g["excess_pp"] = (g.top - g.bench) * 100
    print(g[["months", "top_pp", "bench_pp", "excess_pp"]].round(2).to_string())
    print(f"\n   排序正超额年份 {(g.excess_pp>0).sum()}/{len(g)}")


if __name__ == "__main__":
    main()
