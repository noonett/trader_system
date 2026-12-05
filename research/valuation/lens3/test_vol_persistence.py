# -*- coding: utf-8 -*-
"""波动率可预测性检验：整个「IV < RV 所以便宜」逻辑的地基。

问题：
    如果 RV（过去 120 日实际波动）不能预测未来波动，
    那么「当前 IV 低于 RV」就只是两个无关数字的比较，不构成信号。

检验：
    在每个月末 t：
        x = 过去 120 日 RV
        y = 未来 60 日 RV（用之后 60 个交易日实际算）
    看 x 与 y 的相关性、回归斜率。

    若高度正相关（>0.5）→ RV 有持续性，"IV < RV" 值得关注
    若接近 0 → RV 是噪声，这套方法不成立

附加检验：
    均值回复：把 RV 分成高/中/低三档，看未来 60 日 RV 是否向中间收敛。
    若高波动后波动下降、低波动后波动上升，说明是均值回复，
    则「买 IV 低于当前 RV 的期权」反而是买在高波动之后 → 危险。

用法：
    python -m lens3.test_vol_persistence
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")


def rv_series(adj: pd.Series, window: int) -> pd.Series:
    return adj.pct_change().rolling(window).std() * math.sqrt(252)


def main():
    rows = []
    files = [f for f in os.listdir(KL) if f.endswith(".csv")]
    print(f"处理 {len(files)} 只股票的波动率序列…", flush=True)

    for f in files:
        code = f[:-4]
        try:
            d = pd.read_csv(os.path.join(KL, f))
            if len(d) < 400:
                continue
            d["date"] = pd.to_datetime(d["date"])
            col = "adj" if "adj" in d.columns else "px"
            d = d.dropna(subset=[col]).sort_values("date").set_index("date")
            rv120 = rv_series(d[col], 120)
            # 未来 60 日 RV：在 t 之后 60 个交易日上算
            rv60 = rv_series(d[col], 60)
            fwd60 = rv60.shift(-60)          # t 之后 60 日的 60 日 RV
            mm = pd.DataFrame({"rv120": rv120, "rv_fwd": fwd60}).resample("ME").last()
            mm = mm.dropna()
            mm["code"] = code
            rows.append(mm.reset_index())
        except Exception:  # noqa: BLE001
            continue

    if not rows:
        print("无数据")
        return
    p = pd.concat(rows, ignore_index=True)
    p = p[(p.rv120 > 0.01) & (p.rv_fwd > 0.01) & (p.rv120 < 5) & (p.rv_fwd < 5)]
    print(f"面板 {len(p)} 行，{p.code.nunique()} 只，{p.date.nunique()} 个月\n")

    # ---- 1. 持续性
    x = p.rv120.values
    y = p.rv_fwd.values
    corr = np.corrcoef(x, y)[0, 1]
    # 横截面去均值（剔除市场整体波动率变化）
    p = p.copy()
    p["x_dm"] = p.rv120 - p.groupby("date").rv120.transform("mean")
    p["y_dm"] = p.rv_fwd - p.groupby("date").rv_fwd.transform("mean")
    corr_dm = p[["x_dm", "y_dm"]].corr().iloc[0, 1]
    beta = np.polyfit(x, y, 1)[0]

    print("=" * 76)
    print("1. RV 持续性：过去 120 日 RV 能否预测未来 60 日 RV")
    print("=" * 76)
    print(f"   原始相关   {corr:+.3f}")
    print(f"   横截面去均值后相关 {corr_dm:+.3f}   ← 这才是「选股」能用到的部分")
    print(f"   回归斜率   {beta:+.3f}   （=1 完全持续，=0 无持续）")
    if corr_dm > 0.5:
        print("   → 波动率有较强持续性，「IV < RV」有信息量")
    elif corr_dm > 0.25:
        print("   → 持续性中等，信号偏弱")
    else:
        print("   → ⚠️ 持续性很弱，RV 基本是噪声，不能用它判断「便宜」")

    # ---- 2. 均值回复
    print()
    print("=" * 76)
    print("2. 均值回复：按当前 RV 分三档，看未来 RV 变化")
    print("=" * 76)
    p["bucket"] = p.groupby("date").rv120.transform(
        lambda s: pd.qcut(s, 3, labels=["低波", "中波", "高波"], duplicates="drop"))
    g = p.groupby("bucket", observed=True).agg(
        n=("rv120", "count"),
        now=("rv120", "mean"),
        fut=("rv_fwd", "mean"),
    )
    g["now"] = g.now * 100
    g["fut"] = g.fut * 100
    g["chg"] = g.fut - g.now
    print(g.round(1).to_string())
    print()
    print("   解读：高波档未来波动若显著低于当前 → 均值回复，")
    print("         此时买入「IV 低于当前 RV」的期权，可能是在高波动之后接盘。")

    # ---- 3. 逐月 IC
    print()
    print("=" * 76)
    print("3. 逐月横截面相关（R V120 vs 未来 RV），看稳定性")
    print("=" * 76)
    ics = []
    for t_, g_ in p.groupby("date"):
        if len(g_) < 30:
            continue
        c = np.corrcoef(g_.rv120, g_.rv_fwd)[0, 1]
        if np.isfinite(c):
            ics.append(c)
    s = pd.Series(ics)
    print(f"   月数 {len(s)}  均值 {s.mean():+.3f}  中位 {s.median():+.3f}  "
          f"正比例 {(s>0).mean()*100:.0f}%")
    tstat = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
    print(f"   t 值 {tstat:+.2f}")


if __name__ == "__main__":
    main()
