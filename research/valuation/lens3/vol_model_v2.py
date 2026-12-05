# -*- coding: utf-8 -*-
"""波动率预测模型 v2：修正尺度错配。

v1 的错误：
    预测变量用 log(单日 r²)，目标是 log(未来 20 日均值)。
    单日 r² 的方差远大于 20 日均值，两者尺度不对齐，
    导致 R² 被稀释到 0.036、随机游走基准 R² 低到 −48——
    那是构造错误，不是市场真相。

v2 修正：
    预测变量与目标都用「日均方差」，平滑度对齐：
        y  = log(未来 h 日的日均方差)
        x1 = log(过去  5 日的日均方差)   ← 短期
        x2 = log(过去 22 日的日均方差)   ← 中期
        x3 = log(过去 66 日的日均方差)   ← 长期
    基准 = 用过去 22 日均值直接外推（随机游走）

    另外引入「已实现方差的水平」与「收益绝对值」两种代理，
    因为日频数据下 r² 是最吵的估计量。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")

MIN_FIT = 250
HORIZON = 20


def build(code: str, horizon: int = HORIZON):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        col = "adj" if "adj" in d.columns else "px"
        s = d[col].dropna()
        if len(s) < MIN_FIT + horizon + 100:
            return None
        r = s.pct_change().dropna()
        # 用绝对值收益做波动代理（比 r² 更稳健，减少极端值主导）
        v = r.abs()
        # 各期限的日均波动
        v5 = v.rolling(5).mean()
        v22 = v.rolling(22).mean()
        v66 = v.rolling(66).mean()
        # 目标：未来 horizon 日的日均波动
        fwd = v.rolling(horizon).mean().shift(-horizon)
        df = pd.DataFrame({
            "y": np.log(fwd.clip(lower=1e-8)),
            "x1": np.log(v5.clip(lower=1e-10)),
            "x2": np.log(v22.clip(lower=1e-10)),
            "x3": np.log(v66.clip(lower=1e-10)),
        }).replace([np.inf, -np.inf], np.nan).dropna()
        return df if len(df) > MIN_FIT + 100 else None
    except Exception:  # noqa: BLE001
        return None


def oos(code: str, horizon: int = HORIZON):
    df = build(code, horizon)
    if df is None:
        return None
    n = len(df)
    y = df.y.values
    X = df[["x1", "x2", "x3"]].values
    Xd = np.column_stack([np.ones(n), X])

    pred = np.full(n, np.nan)
    naive = np.full(n, np.nan)
    for t in range(MIN_FIT, n, 20):
        try:
            beta, *_ = np.linalg.lstsq(Xd[:t], y[:t], rcond=None)
        except Exception:  # noqa: BLE001
            continue
        e = min(t + 20, n)
        pred[t:e] = Xd[t:e] @ beta
        naive[t:e] = X[t:e, 1]        # 用 22 日均值直接外推

    ok = np.isfinite(pred) & np.isfinite(naive)
    if ok.sum() < 60:
        return None
    yt, yp, yb = y[ok], pred[ok], naive[ok]
    ss_tot = np.sum((yt - yt.mean()) ** 2)
    if ss_tot <= 0:
        return None

    def r2(p):
        return 1 - np.sum((yt - p) ** 2) / ss_tot

    def rmse(p):
        return float(np.sqrt(np.mean((yt - p) ** 2)))

    return dict(code=code, n_oos=int(ok.sum()),
                r2_har=r2(yp), r2_naive=r2(yb),
                rmse_har=rmse(yp), rmse_naive=rmse(yb),
                improve=(rmse(yb) - rmse(yp)) / rmse(yb) * 100)


def main():
    files = [f[:-4] for f in os.listdir(KL) if f.endswith(".csv")]
    print(f"v2 检验 {len(files)} 只（预测未来 {HORIZON} 日，尺度已对齐）…\n", flush=True)
    rows = []
    for i, c in enumerate(files, 1):
        r = oos(c)
        if r:
            rows.append(r)
        if i % 500 == 0:
            print(f"  {i}/{len(files)}  有效 {len(rows)}", flush=True)

    o = pd.DataFrame(rows)
    o.to_csv(os.path.join(OUT, "vol_model_v2.csv"), index=False, encoding="utf-8-sig")
    print(f"\n有效 {len(o)} 只\n")
    print("=" * 88)
    print("尺度对齐后的结果")
    print("=" * 88)
    print(f"  HAR 样本外 R²      均值 {o.r2_har.mean():.3f}   中位 {o.r2_har.median():.3f}")
    print(f"  随机游走基准 R²     均值 {o.r2_naive.mean():.3f}   中位 {o.r2_naive.median():.3f}")
    print(f"  HAR 优于基准比例    {(o.improve > 0).mean()*100:.1f}%")
    print(f"  平均 RMSE 改进     {o.improve.mean():+.1f}%")
    print()
    print("  分层：")
    for lo, hi, label in ((0.6, 10, "很强（R²>0.6）"), (0.4, 0.6, "强（0.4~0.6）"),
                          (0.2, 0.4, "中（0.2~0.4）"), (0.0, 0.2, "弱（0~0.2）"),
                          (-10, 0.0, "无效（<0）")):
        s = o[(o.r2_har >= lo) & (o.r2_har < hi)]
        bar = "█" * int(len(s) / len(o) * 50)
        print(f"    {label:16s} {len(s):4d} 只 ({len(s)/len(o)*100:4.0f}%) {bar}")

    print()
    print("=" * 88)
    print("权证覆盖的 32 个标的")
    print("=" * 88)
    unds = {"00700": "腾讯", "09988": "阿里", "00981": "中芯", "01347": "华虹",
            "01810": "小米", "00992": "联想", "09618": "京东", "09992": "泡泡玛特",
            "01211": "比亚迪", "03750": "宁德", "02015": "理想", "01299": "友邦",
            "02318": "平安", "00005": "汇丰", "00388": "港交所", "02269": "药明",
            "02020": "安踏", "02331": "李宁", "01928": "金沙", "02899": "紫金",
            "00857": "中石油", "00883": "中海油", "01024": "快手", "09999": "网易",
            "09888": "百度", "03690": "美团", "03968": "招行", "00939": "建行",
            "01398": "工行", "03988": "中行", "01288": "农行", "02018": "瑞声"}
    print(f"{'代码':8s}{'标的':10s}{'HAR R²':>9s}{'基准 R²':>9s}{'改进':>8s}  可信度")
    sub = o[o.code.isin(unds)].sort_values("r2_har", ascending=False)
    for r in sub.itertuples():
        v = ("✅ 可用" if r.r2_har > 0.4 else
             "△ 勉强" if r.r2_har > 0.2 else
             "❌ 不可用")
        print(f"{r.code:8s}{unds[r.code]:10s}{r.r2_har:>9.3f}{r.r2_naive:>9.3f}"
              f"{r.improve:>+7.1f}%  {v}")
    ok = (sub.r2_har > 0.2).sum()
    print(f"\n  32 个标的中，预测能力达到「勉强可用」(R²>0.2) 的：{ok} 个")


if __name__ == "__main__":
    main()
