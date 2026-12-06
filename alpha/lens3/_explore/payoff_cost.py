# -*- coding: utf-8 -*-
"""扣成本后的盈亏比：决定最终该用哪个周期。

为什么必须算：
    h=5 的方向对收益只有 +30.6%，往返成本 2% 就吃掉 6.5%；
    h=20 的方向对收益 +53.7%，同样的 2% 只占 3.7%。
    但 h=5 一年换 50 次，h=20 只换 13 次。
    单看 R 或单看换手都会误判，必须算扣成本后的 R 与年化期望。

口径：
    R_net = (收益_对 − 2c) / (|收益_错| + 2c)
    门槛 = 1 / (1 + R_net)
    年化期望 = (1 + p×收益_对 − (1−p)×|收益_错| − 2c) ^ (252/h) − 1
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
HORIZONS = (5, 10, 20, 40)
BANDS = {
    "认购·ROE 0~5%": (True, 0, 5),
    "认购·ROE 5~20%": (True, 5, 20),
    "认沽·ROE 10~20%": (False, 10, 20),
    "认沽·ROE >20%": (False, 20, 1e9),
    "认沽·ROE 0~10%": (False, 0, 10),
}
COSTS = (0.005, 0.01, 0.015)     # 单边成本


def main():
    rows = []
    for h in HORIZONS:
        p = os.path.join(OUT, f"panel_h{h}.pkl")
        if not os.path.exists(p):
            continue
        eq = pd.read_pickle(p)
        eq["date"] = pd.to_datetime(eq["date"])
        if "di" not in eq.columns:
            continue
        for nm, (is_call, lo, hi) in BANDS.items():
            s = eq[(eq.call == is_call) & (eq.roe >= lo) & (eq.roe < hi)
                   & (eq.gap_q == 4)]
            ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
            no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
            a = ok.groupby("date").ret.mean()
            b = no.groupby("date").ret.mean()
            if len(a) < 8 or len(b) < 6:
                continue
            ra, rb = a.mean(), b.mean()
            if rb >= 0:
                continue
            s2 = ok.copy()
            s2["period"] = s2.di // h
            bets = s2.groupby(["underlying", "period"]).ngroups
            rows.append(dict(h=h, nm=nm, ra=ra, rb=rb, bets=bets,
                             na=len(a), R=ra / abs(rb)))
    df = pd.DataFrame(rows)
    if not len(df):
        print("无数据")
        return

    print("=" * 120)
    print("扣成本后的盈亏比（单边成本 1%）")
    print("=" * 120)
    print(f"  {'h':>3s}{'规则':20s}{'毛R':>6s}{'净R':>6s}{'净门槛':>8s}"
          f"{'p=50%期望':>11s}{'年化(p=50%)':>12s}{'年化(p=55%)':>12s}{'独立下注':>9s}")
    for r in df.sort_values(["h", "nm"]).itertuples():
        c = 0.01
        rn = (r.ra - 2 * c) / (abs(r.rb) + 2 * c) if (abs(r.rb) + 2 * c) > 0 else np.nan
        pbe = 1 / (1 + rn) if rn > 0 else np.nan
        def ev(pp):
            e = pp * r.ra + (1 - pp) * r.rb - 2 * c
            return e
        e50 = ev(0.5)
        e55 = ev(0.55)
        ann50 = ((1 + e50) ** (252 / r.h) - 1) * 100 if e50 > -1 else -100
        ann55 = ((1 + e55) ** (252 / r.h) - 1) * 100 if e55 > -1 else -100
        print(f"  {r.h:>3d}{r.nm:20s}{r.R:>6.2f}{rn:>6.2f}{pbe*100:>7.1f}%"
              f"{e50*100:>+10.1f}%{ann50:>+11.0f}%{ann55:>+11.0f}%{r.bets:>9d}")

    print()
    print("=" * 120)
    print("不同成本下，各周期的最佳规则（按净 R 排序）")
    print("=" * 120)
    for c in COSTS:
        print(f"\n  单边成本 {c*100:.1f}%（往返 {2*c*100:.1f}%）")
        print(f"    {'h':>3s}{'规则':20s}{'净R':>7s}{'净门槛':>8s}"
              f"{'p=55%年化':>12s}{'独立下注':>9s}")
        best = []
        for h in HORIZONS:
            sub = df[df.h == h]
            if not len(sub):
                continue
            sub = sub.copy()
            sub["rn"] = (sub.ra - 2 * c) / (sub.rb.abs() + 2 * c)
            b = sub.sort_values("rn", ascending=False).iloc[0]
            pbe = 1 / (1 + b.rn) if b.rn > 0 else np.nan
            e55 = 0.55 * b.ra + 0.45 * b.rb - 2 * c
            ann = ((1 + e55) ** (252 / h) - 1) * 100 if e55 > -1 else -100
            best.append((h, b.nm, b.rn, pbe, ann, b.bets))
            print(f"    {h:>3d}{b.nm:20s}{b.rn:>7.2f}{pbe*100:>7.1f}%"
                  f"{ann:>+11.0f}%{b.bets:>9d}")

    print()
    print("=" * 120)
    print("结论")
    print("=" * 120)
    print("  净 R（扣成本后）才是可比指标。")
    print("  若某周期净 R 明显最高且独立下注 > 60，则那是应选的周期。")
    print("  若所有周期净 R 都很低或独立下注都很少，说明这个方向本身证据不足。")


if __name__ == "__main__":
    main()
