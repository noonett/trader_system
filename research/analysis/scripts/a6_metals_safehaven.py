#!/usr/bin/env python3
"""§A.6 proxy — Metals index vs SPX/US10Y (no dedicated silver monthly in mirror)."""

import csv
import statistics
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_commodity_monthly():
    rows = []
    path = ROOT / "data" / "datasets-mirror" / "commodity-prices.csv"
    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    "date": r["Date"],
                    "metals": float(r["Metals Price Index"]),
                })
            except (ValueError, KeyError):
                continue
    return rows


def load_sp500_monthly():
    rows = []
    with open(ROOT / "data" / "datasets-mirror" / "sp500.csv", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({"date": r["Date"], "close": float(r["SP500"])})
            except (ValueError, KeyError):
                continue
    return rows


def load_us10y_monthly():
    rows = []
    with open(ROOT / "data" / "datasets-mirror" / "us10y-monthly.csv", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({"date": r["Date"], "rate": float(r["Rate"])})
            except (ValueError, KeyError):
                continue
    return rows


def ym(d):
    return d[:7] if len(d) >= 7 else d


def pct_rank(series, value):
    n = len(series)
    less = sum(1 for x in series if x < value)
    equal = sum(1 for x in series if x == value)
    return (less + 0.5 * equal) / n * 100


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return float("nan")
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return num / (dx * dy) if dx > 0 and dy > 0 else float("nan")


def monthly_returns(by_month, key):
    months = sorted(by_month)
    rets = []
    for i in range(1, len(months)):
        a, b = months[i - 1], months[i]
        if key not in by_month[a] or key not in by_month[b]:
            continue
        v0, v1 = by_month[a][key], by_month[b][key]
        if v0 and v1:
            rets.append((b, math.log(v1 / v0)))
    return rets


def main():
    metals = {ym(r["date"]): r["metals"] for r in load_commodity_monthly()}
    spx = {ym(r["date"]): r["close"] for r in load_sp500_monthly()}
    us10 = {ym(r["date"]): r["rate"] for r in load_us10y_monthly()}

    common = sorted(set(metals) & set(spx) & set(us10))
    common = [m for m in common if m >= "2000-01"]
    print(f"公共月份: {len(common)} ({common[0]} → {common[-1]})")

    series = [metals[m] for m in common]
    cur_m = common[-1]
    print(f"\nMetals Price Index 当前 ({cur_m}): {metals[cur_m]:.2f}")
    print(f"  历史百分位 (2000+): {pct_rank(series, metals[cur_m]):.1f}%")
    print(f"  最小/中位/最大: {min(series):.2f} / {statistics.median(series):.2f} / {max(series):.2f}")

    by_m = {m: {"metals": metals[m], "spx": spx[m], "us10": us10[m]} for m in common}
    m_ret = dict(monthly_returns(by_m, "metals"))
    s_ret = dict(monthly_returns(by_m, "spx"))
    u_chg = {}
    months = sorted(by_m)
    for i in range(1, len(months)):
        a, b = months[i - 1], months[i]
        u_chg[b] = by_m[b]["us10"] - by_m[a]["us10"]

    overlap = sorted(set(m_ret) & set(s_ret) & set(u_chg))
    mg = [m_ret[m] for m in overlap]
    sg = [s_ret[m] for m in overlap]
    ug = [u_chg[m] for m in overlap]
    print(f"\n长期 corr(Metals ret, SPX ret) = {pearson(mg, sg):+.3f}")
    print(f"长期 corr(Metals ret, ΔUS10Y) = {pearson(mg, ug):+.3f}")

    for end in overlap[-5:]:
        win = [m for m in overlap if m <= end][-36:]
        if len(win) < 24:
            continue
        mr = [m_ret[m] for m in win]
        sr = [s_ret[m] for m in win]
        ur = [u_chg[m] for m in win]
        print(f"  滚动36月至 {end}: corr(Metals,SPX)={pearson(mr,sr):+.3f}  corr(Metals,10Y)={pearson(mr,ur):+.3f}")


if __name__ == "__main__":
    main()
