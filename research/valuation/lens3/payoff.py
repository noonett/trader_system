# -*- coding: utf-8 -*-
"""按盈亏比重算，并给出置信区间——防止小数定律。

为什么换指标：
    之前我用「月胜率」「集中度」衡量稳定性，但那些不是目标。
    决定期望的是盈亏比 R = 收益_对 / |收益_错|：
        E = p×收益_对 − (1−p)×|收益_错| = |收益_错| × [p×(R+1) − 1]
        门槛 p* = 1 / (R + 1)
    所以 R 越大越好，稳定性只是 R 的副作用。

为什么要给置信区间：
    「认购 0~5%」只有 165 个观测、40 个涨市日。
    同一天的多个观测高度相关（同一市场冲击），
    有效独立样本 ≈ 交易日数，不是观测数。
    必须按【日期】做块自举，否则会严重高估显著性。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

# (名称, 是否认购, ROE下界, ROE上界, gap档或None, 分位档或None)
RULES = [
    ("认购·ROE 0~5%", True, 0, 5, 4, None),
    ("认购·ROE <0", True, -1e9, 0, 4, None),
    ("认购·ROE 5~20%", True, 5, 20, 4, None),
    ("认沽·ROE >20%", False, 20, 1e9, 4, None),
    ("认沽·ROE 10~20%", False, 10, 20, 4, None),
    ("认沽·ROE 0~10%", False, 0, 10, 4, None),
    ("认沽·ROE <0", False, -1e9, 0, 4, None),
    ("分位·认购Q1", True, None, None, 4, 0),
    ("分位·认沽Q4", False, None, None, 4, 3),
]


def sel(d, is_call, lo, hi, gq, rq):
    s = d[d.call == is_call]
    if rq is not None:
        s = s[s.roe_q == rq]
    if lo is not None:
        s = s[(s.roe >= lo) & (s.roe < hi)]
    if gq is not None:
        s = s[s.gap_q == gq]
    return s


def daily_pair(d, is_call, lo, hi, gq, rq):
    """返回两个 Series：方向对与方向错的逐日收益。"""
    s = sel(d, is_call, lo, hi, gq, rq)
    if not len(s):
        return None, None
    ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
    no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
    return ok.groupby("date").ret.mean(), no.groupby("date").ret.mean()


def bootstrap_ratio(a: pd.Series, b: pd.Series, n=2000, seed=7):
    """按日期块自举，返回盈亏比 R 与门槛 p* 的分布。"""
    rng = np.random.default_rng(seed)
    ia = a.values
    ib = b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb >= 0:
            continue                      # 方向错还赚钱，盈亏比无意义
        R = sa / abs(sb)
        out.append(R)
    return np.array(out)


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d_eq.pkl"))
    d["date"] = pd.to_datetime(d["date"])

    print("=" * 112)
    print("按盈亏比重排（R = 方向对收益 / |方向错收益|，门槛 = 1/(R+1)）")
    print("=" * 112)
    print(f"  {'规则':20s}{'方向对':>9s}{'方向错':>9s}{'R':>7s}"
          f"{'门槛':>7s}{'对日':>5s}{'错日':>5s}{'独立下注':>8s}  R 的 95% 区间")
    rows = []
    for nm, is_call, lo, hi, gq, rq in RULES:
        a, b = daily_pair(d, is_call, lo, hi, gq, rq)
        if a is None or len(a) < 10 or len(b) < 8:
            print(f"  {nm:20s} 样本不足")
            continue
        ra, rb = a.mean(), b.mean()
        R = ra / abs(rb) if rb < 0 else np.nan
        p = 1 / (1 + R) if np.isfinite(R) and R > 0 else np.nan
        bs = bootstrap_ratio(a, b)
        lo95, hi95 = (np.percentile(bs, 2.5), np.percentile(bs, 97.5)) \
            if len(bs) > 100 else (np.nan, np.nan)
        # 独立下注数：不同标的 × 月份
        s = sel(d, is_call, lo, hi, gq, rq)
        s2 = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
        bets = s2.assign(m=s2.date.dt.to_period("M")).groupby(
            ["underlying", "m"]).ngroups if len(s2) else 0
        rows.append(dict(nm=nm, ra=ra, rb=rb, R=R, p=p, na=len(a), nb=len(b),
                         bets=bets, lo=lo95, hi=hi95))
        print(f"  {nm:20s}{ra*100:>+8.1f}%{rb*100:>+8.1f}%{R:>7.2f}"
              f"{p*100:>6.1f}%{len(a):>5d}{len(b):>5d}{bets:>8d}  "
              f"[{lo95:.2f}, {hi95:.2f}]")

    print()
    print("=" * 112)
    print("按 R 的下界排序（保守估计，只信 2.5% 分位）")
    print("=" * 112)
    ok = [r for r in rows if np.isfinite(r.get("lo", np.nan))]
    ok.sort(key=lambda r: -r["lo"])
    print(f"  {'规则':20s}{'R':>7s}{'R 下界':>8s}{'门槛(点估)':>11s}"
          f"{'门槛(保守)':>11s}{'独立下注':>9s}")
    for r in ok:
        p_cons = 1 / (1 + r["lo"]) if r["lo"] > 0 else np.nan
        print(f"  {r['nm']:20s}{r['R']:>7.2f}{r['lo']:>8.2f}"
              f"{r['p']*100:>10.1f}%{p_cons*100:>10.1f}%{r['bets']:>9d}")

    print()
    print("=" * 112)
    print("关键判断：R 的区间是否包含 1（R=1 即完全无优势）")
    print("=" * 112)
    for r in rows:
        if not np.isfinite(r.get("lo", np.nan)):
            continue
        flag = "❌ 区间含 1" if r["lo"] <= 1 <= r["hi"] else "✅ 显著>1"
        need = "样本太薄" if r["bets"] < 100 else ("偏薄" if r["bets"] < 300 else "够")
        print(f"  {r['nm']:20s} R={r['R']:5.2f}  [{r['lo']:5.2f}, {r['hi']:6.2f}]  "
              f"{flag:12s} 独立下注 {r['bets']:4d} {need}")

    print()
    print("  提示：独立下注 < 100 时，R 的点估基本不可信，只能看方向。")


if __name__ == "__main__":
    main()
