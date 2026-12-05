# -*- coding: utf-8 -*-
"""第一性原理补课：把「持仓维度」加进信号，检验是否独立于波动率。

已确认的两件事：
    ① 裸买权证整体负期望（实测年化 −74%；Duarte & Wang 2024 测出
       深度价外认购日亏 116bp）
    ② 波动率信号 RV−IV 有效（Goyal & Saretto 2009），但需 delta-hedged
       才能变现，港股权证没有对冲工具

那么正期望还能从哪来？我只剩一个未挖掘的维度：
    街货量（outstanding / issue_size）与发行商持仓行为。

初步证据：街货占比与未来权证收益的 IC = −0.057，t = −9.41。
    → 散户持有比例越高，后续跌得越多。
    → 这是「持仓拥挤度」，与波动率定价是两回事。

本脚本检验：
    1) 街货占比信号是否独立于波动率信号（相关性）
    2) 两个信号叠加后，多空价差是否更大
    3) 叠加后「买最便宜」的绝对收益是否转正
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PANEL = os.path.join(OUT, "dw_clean.pkl")
HORIZON = 20


def zscore(s):
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd and sd > 0 else s * 0


def main():
    d = pd.read_pickle(PANEL)
    print(f"面板 {len(d)} 行，{d.code.nunique()} 只权证，{d.date.nunique()} 天\n")

    d = d.dropna(subset=["gap_past", "ret_fwd", "delta", "out_pct"]).copy()
    # 可交易区间
    d = d[d.delta.abs().between(0.15, 0.85)]
    d = d[(d.close >= 0.03)]
    print(f"限定可交易区间后 {len(d)} 行\n")

    # 两个信号的横截面标准化
    d["z_vol"] = d.groupby("date")["gap_past"].transform(zscore)
    d["z_pos"] = d.groupby("date")["out_pct"].transform(lambda s: -zscore(s))
    # 注意：out_pct 越高越差，所以取负号使「越大越好」

    # 独立性
    print("=" * 84)
    print("一、两个信号是否独立")
    print("=" * 84)
    ics = []
    for dt, g in d.groupby("date"):
        if len(g) < 200:
            continue
        x, y = g.z_vol.values, g.z_pos.values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 200:
            continue
        rx = pd.Series(x[ok]).rank().values
        ry = pd.Series(y[ok]).rank().values
        if rx.std() == 0 or ry.std() == 0:
            continue
        ics.append(np.corrcoef(rx, ry)[0, 1])
    s = pd.Series(ics)
    print(f"  逐日横截面相关：均值 {s.mean():+.3f}  中位 {s.median():+.3f}")
    print(f"  → {'高度独立（可叠加）' if abs(s.mean()) < 0.2 else '相关较强（信息重叠）'}")

    # 单信号与组合信号的多空价差
    print()
    print("=" * 84)
    print("二、单独 vs 叠加，多空价差（每 20 日）")
    print("=" * 84)
    d["score_combo"] = d.z_vol + d.z_pos
    print(f"  {'信号':22s}{'天数':>5s}{'便宜组':>10s}{'贵组':>9s}"
          f"{'多空':>10s}{'t':>8s}")
    for col, name in (("gap_past", "波动率（RV−IV）"),
                      ("out_pct", "街货占比（反向）"),
                      ("score_combo", "两者叠加")):
        pr = []
        for dt, g in d.groupby("date"):
            if len(g) < 200:
                continue
            n = max(int(len(g) * 0.10), 20)
            lo = g.nsmallest(n, col).ret_fwd.mean()   # 对 out_pct 而言「小」=好
            hi = g.nlargest(n, col).ret_fwd.mean()
            if col == "out_pct":
                lo, hi = hi, lo                       # out_pct 越小越好
            pr.append(dict(good=lo if col != "out_pct" else hi,
                           bad=hi if col != "out_pct" else lo))
        P = pd.DataFrame(pr).dropna()
        # 统一：good = 分数高的组
        pr2 = []
        for dt, g in d.groupby("date"):
            if len(g) < 200:
                continue
            n = max(int(len(g) * 0.10), 20)
            if col == "out_pct":
                good = g.nsmallest(n, col).ret_fwd.mean()
                bad = g.nlargest(n, col).ret_fwd.mean()
            else:
                good = g.nlargest(n, col).ret_fwd.mean()
                bad = g.nsmallest(n, col).ret_fwd.mean()
            pr2.append(dict(good=good, bad=bad))
        P = pd.DataFrame(pr2).dropna()
        sp = P.good - P.bad
        t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
        print(f"  {name:22s}{len(P):>5d}{P.good.mean()*100:>9.2f}%"
              f"{P.bad.mean()*100:>8.2f}%{sp.mean()*100:>9.2f}%{t:>+8.2f}")

    # 叠加后绝对收益
    print()
    print("=" * 84)
    print("三、叠加后「买最好 10%」的绝对收益")
    print("=" * 84)
    pr = []
    for dt, g in d.groupby("date"):
        if len(g) < 200:
            continue
        n = max(int(len(g) * 0.10), 20)
        pr.append(dict(good=g.nlargest(n, "score_combo").ret_fwd.mean(),
                       bad=g.nsmallest(n, "score_combo").ret_fwd.mean(),
                       allm=g.ret_fwd.mean()))
    P = pd.DataFrame(pr).dropna()
    for c, lb in (("good", "买叠加最好10%"), ("allm", "全体"), ("bad", "买最差10%")):
        x = P[c]
        ann = (1 + x.mean()) ** (252 / HORIZON) - 1
        print(f"  {lb:16s} 20日均 {x.mean()*100:+7.2f}%  年化 {ann*100:+8.1f}%  "
              f"正收益 {(x>0).sum()}/{len(x)}")

    # 分月
    P["month"] = pd.to_datetime(P.index.map(lambda i: d.date.unique()[0]))
    print()
    print("=" * 84)
    print("四、按月看「买叠加最好10%」")
    print("=" * 84)
    rows = []
    dates = sorted(d.date.unique())
    idx = 0
    for dt, g in d.groupby("date"):
        if len(g) < 200:
            continue
        n = max(int(len(g) * 0.10), 20)
        rows.append(dict(date=dt,
                         good=g.nlargest(n, "score_combo").ret_fwd.mean()))
    R = pd.DataFrame(rows)
    R["month"] = pd.to_datetime(R.date).dt.to_period("M")
    gg = R.groupby("month").agg(期数=("good", "count"),
                                good=("good", "mean"))
    gg["good%"] = gg.good * 100
    print(gg[["期数", "good%"]].round(2).to_string())
    print(f"\n  正收益月份 {(gg['good%']>0).sum()}/{len(gg)}")


if __name__ == "__main__":
    main()
