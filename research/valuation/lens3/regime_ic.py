# -*- coding: utf-8 -*-
"""用统一的区制口径重算信号强度。

修正的不一致：
    dw2_time 里的「区制」= 当日可交易权证观测的 RV20 中位数，
    这是【按权证数量加权】的，会被权证多的发行人主导
    （华虹 27 只、中芯 19 只、腾讯 18 只，它们的高波动会拉高整体）。
    它衡量的不是市场环境，是「我今天能选的那些权证恰好来自谁」。

    regime_monitor 的口径 = 359 个权证标的【等权】的 RV20 中位数，
    这才是环境。

    两者在 2026-12-04 相差 6.9pp（45.8% vs 38.9%），一个判中波、一个判高波。

本脚本用统一口径（标的等权 + 5 日平滑 + 3 日确认）重算各区制下的信号强度，
并同时给出两种口径的对照，说明差异有多大。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dwcore as dw2
from . import regime_monitor as RM

OUT = dw2.OUT
HORIZONS = (5, 10, 20, 40, 60)


def ic_by(sub, ret_col, sig_col="gapmin"):
    ics = []
    for _, g in sub.groupby("date"):
        if len(g) < 80:
            continue
        x, y = g[sig_col].values, g[ret_col].values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 80:
            continue
        rx = pd.Series(x[ok]).rank().values
        ry = pd.Series(y[ok]).rank().values
        if rx.std() == 0 or ry.std() == 0:
            continue
        ics.append(np.corrcoef(rx, ry)[0, 1])
    s = pd.Series(ics)
    if len(s) < 5:
        return None
    t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
    return s.mean(), t, len(s), (s > 0).mean()


def main():
    p = os.path.join(OUT, "bt_time.pkl")
    if not os.path.exists(p):
        print("缺少 bt_time.pkl，先运行 python -m lens3.dw2_time")
        return
    base = pd.read_pickle(p)
    base["date"] = pd.to_datetime(base["date"])

    # 统一口径的区制
    wu = RM.warrant_universe()
    sw = RM.vol_series(wu, "warrant")
    lo, hi = sw.quantile(1 / 3), sw.quantile(2 / 3)
    reg = RM.stable_regime(sw, lo, hi).rename("regime_u")
    base = base.merge(reg.reset_index().rename(columns={"index": "date"}),
                      on="date", how="left")
    print(f"样本 {len(base):,} 行   有区制的 {base.regime_u.notna().sum():,} 行")
    print(f"区制阈值（标的等权）{lo:.1f}% / {hi:.1f}%\n")

    print("=" * 92)
    print("一、两种区制口径的差异")
    print("=" * 92)
    if "regime" in base.columns:
        ct = pd.crosstab(base.regime, base.regime_u)
        print("  行 = 旧口径（权证数量加权）  列 = 新口径（标的等权）")
        print(ct.to_string())
        same = (base.regime == base.regime_u).mean() * 100
        print(f"\n  一致率 {same:.0f}%  →  "
              f"{'口径差异大，旧结论不可用' if same < 90 else '差异可接受'}")

    print()
    print("=" * 92)
    print("二、统一口径下的信号强度（信号 = 三窗口最小 − IV）")
    print("=" * 92)
    print(f"  {'区制':8s}{'天数':>6s}"
          + "".join(f"{h:>16d}日" for h in HORIZONS))
    res = {}
    for rg in ("低波期", "中波期", "高波期"):
        sub = base[base.regime_u == rg]
        line = f"  {rg:8s}{sub.date.nunique():>6d}"
        for h in HORIZONS:
            c = f"ret{h}"
            if c not in sub.columns:
                line += f"{'—':>16s}"
                continue
            r = ic_by(sub.dropna(subset=[c]), c)
            if r:
                line += f"  {r[0]:+.3f}(t{r[1]:+.1f})"
                res[(rg, h)] = r
            else:
                line += f"{'—':>16s}"
        print(line)

    print()
    print("  全样本（不分区制）：")
    line = f"  {'全部':8s}{base.date.nunique():>6d}"
    for h in HORIZONS:
        c = f"ret{h}"
        if c not in base.columns:
            line += f"{'—':>16s}"
            continue
        r = ic_by(base.dropna(subset=[c]), c)
        line += f"  {r[0]:+.3f}(t{r[1]:+.1f})" if r else f"{'—':>16s}"
    print(line)

    # 结论
    print()
    print("=" * 92)
    print("三、结论：区制差异到底有多大")
    print("=" * 92)
    if ("低波期", 20) in res and ("中波期", 20) in res:
        a = res[("低波期", 20)]
        b = res[("中波期", 20)]
        c = res[("高波期", 20)] if ("高波期", 20) in res else None
        print(f"  20 日持有：低波 {a[0]:+.3f} (t{a[1]:+.1f})  "
              f"中波 {b[0]:+.3f} (t{b[1]:+.1f})"
              + (f"  高波 {c[0]:+.3f} (t{c[1]:+.1f})" if c else ""))
        ratio = a[0] / b[0] if b[0] != 0 else float("nan")
        print(f"  低波 / 中波 = {ratio:.1f} 倍")
        if abs(a[0] - b[0]) < 0.03:
            print("  → 差异不大，'低波期信号更强'的结论不成立，"
                  "之前的 2.6 倍是口径错误造成的")
        else:
            print("  → 区制差异在统一口径下依然存在")

    # 当前
    last = base.date.max()
    cur_reg = base[base.date == last].regime_u.iloc[0] if len(
        base[base.date == last]) else None
    print()
    print(f"  最新交易日 {last.date()} 的区制：{cur_reg}")
    if cur_reg and (cur_reg, 20) in res:
        r = res[(cur_reg, 20)]
        print(f"  该区制 20 日：IC {r[0]:+.3f}  t {r[1]:+.1f}  "
              f"天数 {r[2]}  正比例 {r[3]*100:.0f}%")


if __name__ == "__main__":
    main()
