# -*- coding: utf-8 -*-
"""修正版：用每只股票自己的长期均值做波动率均值回复预测。

上一版的错误：
    用全市场回归 E[RV_fut] = 0.287 + 0.495 × RV_now，
    隐含长期均值 56.8%——那是被大量高波动小盘股拉高的数字。
    把它套到建设银行（自身长期波动约 20%）身上，
    算出「预期 40%」，于是建行的期权显得便宜 27pp。
    这是回归到错误的均值（regression to the wrong mean）。

正确模型：
    E[RV_fut] = own_mean + b × (RV_now − own_mean)
    own_mean = 该股自身历史 RV 的均值
    b = 0.5（从全市场估计的回复速度，作为参数）

这样：
    建行 RV_now 22.9% ≈ own_mean 22% → 预期 ≈ 22%，IV 12% → 便宜约 10pp
    华虹 RV_now 96.6% 远高于 own_mean 70% → 预期 ≈ 83%，IV 81.5% → 便宜约 1.5pp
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

B_REVERT = 0.5          # 回复速度，从全市场估计
MIN_OBS = 240           # 至少两年数据才算自己均值


def own_stats(code: str):
    """返回 (当前 RV120, 自身历史 RV120 均值, 样本数)。"""
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        col = "adj" if "adj" in d.columns else "px"
        s = d[col].dropna()
        if len(s) < MIN_OBS:
            return None
        rv = s.pct_change().rolling(120).std() * math.sqrt(252)
        rv = rv.dropna()
        rv = rv[(rv > 0.02) & (rv < 5)]
        if len(rv) < 60:
            return None
        return float(rv.iloc[-1]), float(rv.mean()), int(len(rv))
    except Exception:  # noqa: BLE001
        return None


def delta_of(S0, K, T, sig, call):
    if T <= 0 or sig <= 0 or S0 <= 0 or K <= 0:
        return None
    d1 = (math.log(S0 / K) + (0.04 - 0.01 + 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
    nd1 = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
    return nd1 if call else nd1 - 1


def main():
    d = pd.read_csv(RANK, dtype={"code": str, "und": str})
    d = d[d.iv.notna() & (d.px >= 0.025)]

    stats = {}
    rows = []
    for r in d.itertuples():
        if r.und not in stats:
            stats[r.und] = own_stats(r.und)
        st = stats[r.und]
        if st is None:
            continue
        rv_now, own_mean, nobs = st
        exp_rv = own_mean + B_REVERT * (rv_now - own_mean)
        iv = r.iv / 100
        T = r.dte / 365
        dl = delta_of(r.S0, r.K, T, iv, r.typ == "认购")
        rows.append(dict(
            code=r.code, name=r.name, typ=r.typ, und=r.und,
            und_name=r.und_name, K=r.K, S0=r.S0, dte=r.dte, px=r.px,
            otm=r.otm, iv=r.iv,
            rv_now=rv_now * 100, own_mean=own_mean * 100,
            exp_rv=exp_rv * 100,
            gap=(exp_rv - iv) * 100,        # 正确口径：预期 RV − IV
            delta=dl, nobs=nobs,
        ))
    o = pd.DataFrame(rows)
    o.to_csv(os.path.join(OUT, "warrant_gap_final.csv"), index=False,
             encoding="utf-8-sig")

    print("=" * 104)
    print(f"正确口径：E[RV] = 自身均值 + {B_REVERT} × (当前 − 自身均值)")
    print("=" * 104)
    print(f"可用权证 {len(o)} 只，覆盖 {o.und.nunique()} 个标的\n")

    # 按标的汇总
    g = (o.groupby(["und", "und_name"])
           .agg(n=("code", "count"), iv=("iv", "median"),
                rv_now=("rv_now", "first"), own_mean=("own_mean", "first"),
                exp_rv=("exp_rv", "first"), gap=("gap", "median"))
           .reset_index().sort_values("gap", ascending=False))
    print(f"{'代码':8s}{'标的':13s}{'权证':>4s}{'IV':>7s}{'RV现':>7s}"
          f"{'RV自身均值':>10s}{'RV预期':>8s}{'价差':>8s}  判定")
    for r in g.itertuples():
        v = "✅ 便宜" if r.gap > 3 else ("❌ 偏贵" if r.gap < -3 else "· 合理")
        print(f"{r.und:8s}{str(r.und_name)[:12]:13s}{r.n:>4d}{r.iv:>6.1f}%"
              f"{r.rv_now:>6.1f}%{r.own_mean:>9.1f}%{r.exp_rv:>7.1f}%"
              f"{r.gap:>+7.1f}pp  {v}")

    cheap = (g.gap > 3).sum()
    rich = (g.gap < -3).sum()
    print(f"\n  便宜 {cheap} 个 / 合理 {(g.gap.abs()<=3).sum()} 个 / 偏贵 {rich} 个")
    print(f"  中位价差 {g.gap.median():+.1f}pp")

    # 纯波动率候选：Delta 0.3~0.7
    print()
    print("=" * 104)
    print("纯波动率候选（|Delta| 0.3~0.7，方向中性，按预期 RV − IV 排序）")
    print("=" * 104)
    atm = o[(o.delta.notna()) & (o.delta.abs().between(0.3, 0.7))]
    if len(atm):
        print(f"{'代码':8s}{'标的':11s}{'类型':5s}{'K':>8s}{'剩':>5s}"
              f"{'IV':>6s}{'RV现':>7s}{'RV均值':>8s}{'RV预期':>8s}"
              f"{'价差':>8s}{'Delta':>7s}{'价':>7s}")
        for r in atm.nlargest(15, "gap").itertuples():
            print(f"{r.code:8s}{str(r.und_name)[:10]:11s}{r.typ:5s}"
                  f"{r.K:>8.2f}{r.dte:>5d}{r.iv:>5.1f}%{r.rv_now:>6.1f}%"
                  f"{r.own_mean:>7.1f}%{r.exp_rv:>7.1f}%{r.gap:>+7.1f}pp"
                  f"{r.delta:>+7.2f}{r.px:>7.3f}")
    print()
    print(f"  候选 {len(atm)} 只，其中价差 > +5pp 的 {(atm.gap>5).sum()} 只")


if __name__ == "__main__":
    main()
