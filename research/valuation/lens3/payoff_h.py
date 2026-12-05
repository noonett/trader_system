# -*- coding: utf-8 -*-
"""持有期 vs 盈亏比 vs 独立样本数：找最优周期。

用户提出的思路：把周期调小，换取更多独立下注。

理论：
    非重叠持有期数 ≈ 总交易日 / h
    h 越小，期间越多，独立下注越多，R 的置信区间越窄。
    但代价：
      ① 换手率 = 252/h，h=5 时一年换 50 次，成本吃掉收益
      ② 方向在短周期内的可实现性更低（噪音占比大）

做法：
    对 h ∈ {5, 10, 20, 40} 各自重算前向收益，
    再按 (日期, 标的, 品种, ROE绝对档, gap档) 聚合成等权单元格，
    最后算 R、R 的 95% 区间、独立下注数。

独立下注的定义：
    把日期按 h 分层（floor(di/h)），每一层内同一标的只算一次。
    这样不同层之间不重叠，才是真正独立的下注。
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT
HORIZONS = (5, 10, 20, 40)

# ROE 绝对档
BANDS = {
    "认购·ROE 0~5%": (True, 0, 5),
    "认购·ROE 5~20%": (True, 5, 20),
    "认沽·ROE 10~20%": (False, 10, 20),
    "认沽·ROE >20%": (False, 20, 1e9),
    "认沽·ROE 0~10%": (False, 0, 10),
}


def build_h(h: int) -> pd.DataFrame:
    """为指定持有期构建等权单元格面板。"""
    cache = os.path.join(OUT, f"panel_h{h}.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)

    p = dwcore.build_panel()
    d = dwcore.prepare(p)
    d = d[d.iv.notna() & d.vwap.notna() & (d.vwap >= dwcore.MIN_PRICE)
          & d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)
          & (d.volume >= dwcore.MIN_VOLUME)].copy()
    d["otm_abs"] = d.otm.abs() if "otm" in d else np.where(
        d.call, (d.strike / d.S - 1) * 100, (1 - d.strike / d.S) * 100).round(0)
    d = d[d.otm_abs <= 40]

    # 前向收益（窗口最后可观测价）
    d["ret"] = dwcore.forward_return(d, h)

    # PIT ROE
    roe = dwcore.build_roe_panel()
    d = d.sort_values("date")
    roe_s = roe.rename(columns={"code": "underlying", "avail": "date"})
    roe_s = roe_s[["underlying", "date", "roe"]].sort_values("date")
    d = pd.merge_asof(d, roe_s, on="date", by="underlying",
                      direction="backward")
    d = d.dropna(subset=["roe", "ret", "gap"])

    # 标的未来方向（按日历对齐）
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    uv = d.groupby(["underlying", "di"]).S.first().reset_index()
    fx = []
    for u, g in uv.groupby("underlying"):
        s = g.set_index("di").S.reindex(range(len(cal)))
        f = s.shift(-h) / s - 1
        fx.append(pd.DataFrame({"underlying": u, "di": f.index,
                                "und_fwd": f.values}))
    d = d.merge(pd.concat(fx, ignore_index=True), on=["underlying", "di"],
                how="left")
    d = d.dropna(subset=["und_fwd"])

    # gap 分档（逐日）
    d["gap_q"] = d.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d = d[d.gap_q.notna()]

    # 等权单元格
    eq = (d.groupby(["date", "di", "underlying", "call", "gap_q"],
                    observed=True)
          .agg(ret=("ret", "mean"), gap=("gap", "mean"),
               roe=("roe", "first"), und_fwd=("und_fwd", "first"),
               n=("code", "count"))
          .reset_index())
    eq.to_pickle(cache)
    return eq


def rule_series(eq, is_call, lo, hi, h):
    s = eq[(eq.call == is_call) & (eq.roe >= lo) & (eq.roe < hi)
           & (eq.gap_q == 4)]
    ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
    no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
    a = ok.groupby("date").ret.mean()
    b = no.groupby("date").ret.mean()
    # 独立下注：按 h 分层后 (标的, 层) 去重
    s2 = ok.copy()
    s2["period"] = s2.di // h
    bets = s2.groupby(["underlying", "period"]).ngroups if len(s2) else 0
    return a, b, bets


def boot_R(a, b, n=2000, seed=11):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def main():
    print("=" * 118)
    print("持有期 × 盈亏比 × 独立样本数")
    print("=" * 118)
    print(f"  {'持有期':>5s}{'规则':20s}{'方向对':>9s}{'方向错':>9s}{'R':>6s}"
          f"{'门槛':>7s}{'R下界':>7s}{'保守门槛':>9s}{'独立下注':>9s}{'对日':>5s}")
    rows = []
    for h in HORIZONS:
        eq = build_h(h)
        for nm, (is_call, lo, hi) in BANDS.items():
            a, b, bets = rule_series(eq, is_call, lo, hi, h)
            if len(a) < 8 or len(b) < 6:
                continue
            ra, rb = a.mean(), b.mean()
            if rb >= 0:
                continue
            R = ra / abs(rb)
            p = 1 / (1 + R)
            bs = boot_R(a, b)
            lo95 = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
            p_cons = 1 / (1 + lo95) if lo95 > 0 else np.nan
            rows.append(dict(h=h, nm=nm, ra=ra, rb=rb, R=R, p=p,
                             lo=lo95, p_cons=p_cons, bets=bets, na=len(a)))
            print(f"  {h:>5d}{nm:20s}{ra*100:>+8.1f}%{rb*100:>+8.1f}%"
                  f"{R:>6.2f}{p*100:>6.1f}%{lo95:>7.2f}{p_cons*100:>8.1f}%"
                  f"{bets:>9d}{len(a):>5d}")
        print()

    if not rows:
        return
    df = pd.DataFrame(rows)

    print("=" * 118)
    print("按「保守门槛」排序（用 R 的 2.5% 分位，最保守）")
    print("=" * 118)
    df["ok"] = df.lo > 1
    top = df.sort_values("p_cons").head(12)
    print(f"  {'持有期':>5s}{'规则':20s}{'R':>6s}{'R下界':>7s}"
          f"{'保守门槛':>9s}{'独立下注':>9s}  判定")
    for r in top.itertuples():
        v = "✅ R 显著>1" if r.ok else "❌ R 与 1 不可区分"
        print(f"  {r.h:>5d}{r.nm:20s}{r.R:>6.2f}{r.lo:>7.2f}"
              f"{r.p_cons*100:>8.1f}%{r.bets:>9d}  {v}")

    print()
    print("=" * 118)
    print("周期与独立样本的关系")
    print("=" * 118)
    for h in HORIZONS:
        sub = df[df.h == h]
        if not len(sub):
            continue
        best = sub.sort_values("p_cons").iloc[0]
        print(f"  h={h:>2d} 日：最佳规则 {best.nm}，独立下注 {int(best.bets)}，"
              f"保守门槛 {best.p_cons*100:.1f}%，"
              f"年换手 {252/h:.0f} 次")

    print()
    print("  提示：")
    print("    h 越小 → 独立下注越多、区间越窄，但换手成本上升。")
    print("    年换手 50 次（h=5）时，单边 1% 成本 = 年化 100% 的摩擦，不可行。")
    print("    h=20 年换手 12.6 次，单边 1% 约 25%/年——这是成本上限。")


if __name__ == "__main__":
    main()
