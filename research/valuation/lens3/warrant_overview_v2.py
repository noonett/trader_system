# -*- coding: utf-8 -*-
"""修正版全市场总览：用 120 日 RV 作主基准。

为什么修正：
    原用「5 日非重叠收益」算 RV，只有 24 个观测点，估计噪声极大。
    实测小米：RV20 37.1%、RV60 50.0%、RV120 51.1%，但 5日 RV 算出 64.0%。
    单一周的大幅波动就能把 5 日估计拉高 13 个百分点，
    据此判定「便宜 16pp」是伪结论。
    改用 120 个观测的日频 RV120 作主基准，5 日 RV 只作参考。
"""
from __future__ import annotations

import math
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
RANK = os.path.join(OUT, "warrant_rank.csv")
KL = os.path.join(OUT, "kline_cache")


def rv(code: str, days: int):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        r = d.adj.pct_change().dropna().tail(days)
        if len(r) < days * 0.8:
            return None
        return float(r.std() * math.sqrt(252) * 100)
    except Exception:  # noqa: BLE001
        return None


def main():
    d = pd.read_csv(RANK, dtype={"code": str, "und": str})
    d = d[d.iv.notna() & (d.px >= 0.025)]
    print(f"可用权证 {len(d)} 只，覆盖 {d.und.nunique()} 个标的\n")

    rows = []
    for (u, nm), g in d.groupby(["und", "und_name"]):
        c = g[g.typ == "认购"]
        p = g[g.typ == "认沽"]
        r120 = rv(u, 120)
        r60 = rv(u, 60)
        if r120 is None:
            continue
        rows.append(dict(
            code=u, name=nm, n=len(g),
            iv=g.iv.median(),
            iv_call=c.iv.median() if len(c) else None,
            iv_put=p.iv.median() if len(p) else None,
            rv120=r120, rv60=r60,
            gap=r120 - g.iv.median(),          # 主判据：120 日 RV − IV
            gap60=(r60 - g.iv.median()) if r60 else None,
        ))
    o = pd.DataFrame(rows).sort_values("gap", ascending=False)
    o.to_csv(os.path.join(OUT, "warrant_overview_v2.csv"), index=False,
             encoding="utf-8-sig")

    print("=" * 96)
    print("全市场期权定价（主判据：120日RV − IV；正数=便宜）")
    print("=" * 96)
    print(f"{'代码':8s}{'标的':13s}{'权证':>4s}{'IV中位':>8s}{'RV120':>8s}"
          f"{'RV60':>7s}{'价差120':>9s}{'价差60':>8s}  判定")
    for r in o.itertuples():
        g60 = f"{r.gap60:+.1f}pp" if r.gap60 is not None else "—"
        verdict = ("✅ 便宜" if r.gap > 3 else
                   "❌ 偏贵" if r.gap < -3 else "·  合理")
        print(f"{r.code:8s}{str(r.name)[:12]:13s}{r.n:>4d}{r.iv:>7.1f}%"
              f"{r.rv120:>7.1f}%{(f'{r.rv60:.1f}%' if r.rv60 else '—'):>7s}"
              f"{r.gap:>+8.1f}pp{g60:>8s}  {verdict}")

    print()
    print("=" * 96)
    print("分布")
    print("=" * 96)
    cheap = o[o.gap > 3]
    fair = o[(o.gap >= -3) & (o.gap <= 3)]
    rich = o[o.gap < -3]
    print(f"  便宜（>+3pp）: {len(cheap)} 个  {cheap.name.tolist()}")
    print(f"  合理（±3pp）:  {len(fair)} 个")
    print(f"  偏贵（<-3pp）: {len(rich)} 个  {rich.name.tolist()[:10]}")
    print()
    print(f"  中位价差 {o.gap.median():+.1f}pp  均值 {o.gap.mean():+.1f}pp")
    print("  → 中位数为负说明港股权证整体定价偏贵")


if __name__ == "__main__":
    main()
