# -*- coding: utf-8 -*-
"""修正版权证定价判断：用「预期未来波动」而非「当前历史波动」作基准。

为什么必须改：
    实测 RV 存在显著均值回复（188k 观测，112 个月，t=+107）：
        当前 RV 98.6% 的标的，未来 60 日平均只有 83.6%（−15pp）
        当前 RV 30.0% 的标的，未来 60 日平均 34.8%（+4.9pp）
    因此用「IV < 当前 RV」判断便宜，会系统性地选中
    「刚经历高波动、即将回落」的标的——那恰恰是贵的。

正确基准：
    E[RV_fut] = a + b × RV_now   （从全市场面板回归得出）
    Gap = E[RV_fut] − IV
    Gap > 0 才是真正的「期权便宜」。

纯波动率视角（不看方向）：
    只按 Gap 排序，不按保本概率——保本概率高意味着 Delta 大，
    那是方向性头寸，不是波动率头寸。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")
RANK = os.path.join(OUT, "warrant_rank.csv")


def fit_mean_reversion() -> tuple[float, float, pd.DataFrame]:
    """回归 E[RV_fut] = a + b·RV_now，返回 (a, b, 面板)。"""
    rows = []
    for f in os.listdir(KL):
        if not f.endswith(".csv"):
            continue
        try:
            d = pd.read_csv(os.path.join(KL, f))
            if len(d) < 400:
                continue
            d["date"] = pd.to_datetime(d["date"])
            col = "adj" if "adj" in d.columns else "px"
            d = d.dropna(subset=[col]).sort_values("date").set_index("date")
            r = d[col].pct_change()
            rv120 = r.rolling(120).std() * math.sqrt(252)
            rv60 = r.rolling(60).std() * math.sqrt(252)
            fwd = rv60.shift(-60)
            mm = pd.DataFrame({"rv120": rv120, "fwd": fwd}).resample("ME").last()
            mm = mm.dropna()
            mm["code"] = f[:-4]
            rows.append(mm.reset_index())
        except Exception:  # noqa: BLE001
            continue
    p = pd.concat(rows, ignore_index=True)
    p = p[(p.rv120 > 0.01) & (p.fwd > 0.01) & (p.rv120 < 5) & (p.fwd < 5)]
    b, a = np.polyfit(p.rv120.values, p.fwd.values, 1)
    return float(a), float(b), p


def rv_now(code: str, days: int = 120):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        col = "adj" if "adj" in d.columns else "px"
        r = d[col].pct_change().dropna().tail(days)
        if len(r) < days * 0.8:
            return None
        return float(r.std() * math.sqrt(252))
    except Exception:  # noqa: BLE001
        return None


def main():
    print("拟合波动率均值回复模型…", flush=True)
    a, b, panel = fit_mean_reversion()
    print(f"E[RV_fut] = {a:.4f} + {b:.4f} × RV_now   （{len(panel)} 观测）")
    print(f"→ 长期均值 ≈ {a/(1-b)*100:.1f}%\n")

    d = pd.read_csv(RANK, dtype={"code": str, "und": str})
    d = d[d.iv.notna() & (d.px >= 0.025)]

    cache: dict[str, float | None] = {}
    out = []
    for r in d.itertuples():
        if r.und not in cache:
            cache[r.und] = rv_now(r.und)
        rn = cache[r.und]
        if not rn:
            continue
        exp_rv = a + b * rn
        gap_naive = (rn - r.iv / 100) * 100        # 原口径：当前 RV − IV
        gap_adj = (exp_rv - r.iv / 100) * 100      # 新口径：预期 RV − IV
        # Delta 估算（用于判断是否方向性）
        T = r.dte / 365
        if T > 0 and r.iv > 0:
            sig = r.iv / 100
            ratio = r.K / r.S0
            if ratio > 0:
                d1 = (math.log(r.S0 / r.K) + (0.04 - 0.01 + 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
                from math import erf, sqrt
                nd1 = 0.5 * (1 + erf(d1 / sqrt(2)))
                delta = nd1 if r.typ == "认购" else nd1 - 1
            else:
                delta = None
        else:
            delta = None
        out.append(dict(code=r.code, name=r.name, typ=r.typ, und=r.und,
                        und_name=r.und_name, K=r.K, dte=r.dte, px=r.px,
                        otm=r.otm, iv=r.iv, rv_now=rn * 100,
                        exp_rv=exp_rv * 100,
                        gap_naive=gap_naive, gap_adj=gap_adj,
                        delta=delta))
    o = pd.DataFrame(out)
    o.to_csv(os.path.join(OUT, "warrant_voladj.csv"), index=False,
             encoding="utf-8-sig")

    print("=" * 100)
    print("口径修正前后，Top10 的差异（按 gap 排序）")
    print("=" * 100)
    for col, label in (("gap_naive", "原口径（当前 RV − IV）"),
                       ("gap_adj", "新口径（预期 RV − IV）")):
        s = o.nlargest(10, col)
        print(f"\n{label}:")
        print(f"  {'代码':8s}{'标的':11s}{'类型':5s}{'K':>8s}{'剩':>5s}"
              f"{'IV':>6s}{'RV现':>7s}{'RV预期':>8s}{'价差':>8s}{'Delta':>7s}")
        for r in s.itertuples():
            print(f"  {r.code:8s}{str(r.und_name)[:10]:11s}{r.typ:5s}"
                  f"{r.K:>8.2f}{r.dte:>5d}{r.iv:>5.1f}%{r.rv_now:>6.1f}%"
                  f"{r.exp_rv:>7.1f}%{getattr(r, col):>+7.1f}pp"
                  f"{(f'{r.delta:+.2f}' if r.delta is not None else '—'):>7s}")

    # 纯波动率策略：挑 |delta| 在 0.3~0.7 且 gap_adj 最大
    print()
    print("=" * 100)
    print("纯波动率候选：|Delta| 0.3~0.7（方向中性）且 预期RV − IV 最大")
    print("=" * 100)
    atm = o[(o.delta.notna()) & (o.delta.abs().between(0.3, 0.7))]
    if len(atm):
        s = atm.nlargest(12, "gap_adj")
        print(f"{'代码':8s}{'标的':11s}{'类型':5s}{'K':>8s}{'剩':>5s}"
              f"{'IV':>6s}{'RV预期':>8s}{'价差':>8s}{'Delta':>7s}{'价':>7s}")
        for r in s.itertuples():
            print(f"{r.code:8s}{str(r.und_name)[:10]:11s}{r.typ:5s}"
                  f"{r.K:>8.2f}{r.dte:>5d}{r.iv:>5.1f}%{r.exp_rv:>7.1f}%"
                  f"{r.gap_adj:>+7.1f}pp{r.delta:>+7.2f}{r.px:>7.3f}")
    else:
        print("  无符合条件")

    # 整体分布
    print()
    print("=" * 100)
    print("整体：新口径下有多少权证是真便宜")
    print("=" * 100)
    for col, label in (("gap_naive", "原口径"), ("gap_adj", "新口径")):
        cheap = (o[col] > 3).sum()
        rich = (o[col] < -3).sum()
        print(f"  {label}: 便宜 {cheap} 只 / 偏贵 {rich} 只 / "
              f"中位 {o[col].median():+.1f}pp")


if __name__ == "__main__":
    main()
