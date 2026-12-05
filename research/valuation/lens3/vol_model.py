# -*- coding: utf-8 -*-
"""波动率预测模型：先用样本外检验测「能不能预测」，再谈期权贵不贵。

为什么要重构：
    原框架比较 IV 与某个历史 RV，但每个历史窗口都藏着一个假设：
        当前 RV      → 假设波动持续
        均值回复     → 假设波动回到稳定长期均值
        匹配窗口     → 假设近期窗口代表期权存续期
    这三个假设在「波动率状态变化」的标的上互相矛盾。

新框架：
    1) 用 HAR 模型（Corsi 2009）预测未来 h 天的实际波动
       log(RV_future) = a + b1·log(RV_d) + b2·log(RV_w) + b3·log(RV_m)
       —— 日/周/月三个分量同时进入，不需要人为选窗口
    2) 严格样本外检验：只用 t 之前的数据拟合，预测 t+1 起的 h 天
    3) 与「用当前 RV 直接外推」的随机游走基准比较
    4) 只有在模型显著优于随机游走的标的上，这个预测才可信

输出 out/vol_model.csv：每个标的的样本外 R²、RMSE、是否优于基准
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")

MIN_FIT = 250          # 拟合最少样本
HORIZON = 20           # 主检验：预测未来 20 个交易日


def har_features(r: pd.Series) -> pd.DataFrame:
    """HAR 分量：日、周（5日）、月（22日）的实现方差。"""
    rv = r ** 2                              # 日实现方差代理
    d = rv
    w = rv.rolling(5).mean()
    m = rv.rolling(22).mean()
    return pd.DataFrame({"rv_d": d, "rv_w": w, "rv_m": m})


def build_dataset(code: str, horizon: int = HORIZON):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        col = "adj" if "adj" in d.columns else "px"
        s = d[col].dropna()
        if len(s) < MIN_FIT + horizon + 50:
            return None
        r = s.pct_change().dropna()
        f = har_features(r)
        # 目标：未来 horizon 天的平均实现方差
        fwd = (r ** 2).rolling(horizon).mean().shift(-horizon)
        df = pd.DataFrame({
            "y": np.log(fwd.clip(lower=1e-8)),
            "x1": np.log(f.rv_d.clip(lower=1e-10)),
            "x2": np.log(f.rv_w.clip(lower=1e-10)),
            "x3": np.log(f.rv_m.clip(lower=1e-10)),
        }).replace([np.inf, -np.inf], np.nan).dropna()
        return df if len(df) > MIN_FIT + 50 else None
    except Exception:  # noqa: BLE001
        return None


def oos_test(code: str, horizon: int = HORIZON) -> dict | None:
    """扩展窗口样本外检验：用 t 之前数据拟合，预测第 t 行。"""
    df = build_dataset(code, horizon)
    if df is None:
        return None
    n = len(df)
    start = MIN_FIT
    if n - start < 100:
        return None

    y = df.y.values
    X = df[["x1", "x2", "x3"]].values
    Xd = np.column_stack([np.ones(n), X])

    preds = np.full(n, np.nan)
    naive = np.full(n, np.nan)      # 基准：随机游走（直接用当日 RV_d）

    # 每 20 步重拟合一次，控制计算量
    for t in range(start, n, 20):
        Xf = Xd[:t]
        yf = y[:t]
        try:
            beta, *_ = np.linalg.lstsq(Xf, yf, rcond=None)
        except Exception:  # noqa: BLE001
            continue
        end = min(t + 20, n)
        preds[t:end] = Xd[t:end] @ beta
        naive[t:end] = X[t:end, 0]        # 随机游走：log(RV_d)

    ok = np.isfinite(preds) & np.isfinite(naive)
    if ok.sum() < 50:
        return None
    yt, yp, yb = y[ok], preds[ok], naive[ok]

    def r2(pred):
        ss_res = np.sum((yt - pred) ** 2)
        ss_tot = np.sum((yt - yt.mean()) ** 2)
        return 1 - ss_res / ss_tot if ss_tot > 0 else np.nan

    def rmse(pred):
        return float(np.sqrt(np.mean((yt - pred) ** 2)))

    return dict(code=code, n_oos=int(ok.sum()),
                r2_har=r2(yp), r2_naive=r2(yb),
                rmse_har=rmse(yp), rmse_naive=rmse(yb),
                bias_har=float(np.mean(yt - yp)),
                bias_naive=float(np.mean(yt - yb)),
                improve=(rmse(yb) - rmse(yp)) / rmse(yb) * 100)


def main():
    files = [f[:-4] for f in os.listdir(KL) if f.endswith(".csv")]
    print(f"检验 {len(files)} 只股票的波动率预测能力（样本外，预测未来 {HORIZON} 日）…\n",
          flush=True)

    rows = []
    for i, c in enumerate(files, 1):
        r = oos_test(c)
        if r:
            rows.append(r)
        if i % 400 == 0:
            print(f"  {i}/{len(files)}  有效 {len(rows)}", flush=True)

    o = pd.DataFrame(rows)
    o.to_csv(os.path.join(OUT, "vol_model.csv"), index=False, encoding="utf-8-sig")

    print(f"\n有效结果 {len(o)} 只\n")
    print("=" * 92)
    print("HAR 模型 vs 随机游走基准（样本外）")
    print("=" * 92)
    print(f"{'指标':20s}{'HAR':>12s}{'随机游走':>12s}  说明")
    print(f"{'平均 R²':20s}{o.r2_har.mean():>12.3f}{o.r2_naive.mean():>12.3f}")
    print(f"{'中位 R²':20s}{o.r2_har.median():>12.3f}{o.r2_naive.median():>12.3f}")
    print(f"{'平均 RMSE':20s}{o.rmse_har.mean():>12.4f}{o.rmse_naive.mean():>12.4f}")
    print(f"{'HAR 优于基准的比例':20s}{''}{''}  "
          f"{(o.improve > 0).mean()*100:.1f}%")
    print(f"{'平均改进':20s}{''}{''}  {o.improve.mean():+.1f}%")

    print()
    print("=" * 92)
    print("按标的的预测能力分层（R² 越高说明波动越可预测）")
    print("=" * 92)
    for lo, hi, label in ((0.5, 10, "强（R² > 0.5）"),
                          (0.3, 0.5, "中（0.3~0.5）"),
                          (0.0, 0.3, "弱（0~0.3）"),
                          (-10, 0.0, "无效（R² < 0）")):
        s = o[(o.r2_har >= lo) & (o.r2_har < hi)]
        print(f"  {label:18s} {len(s):4d} 只  ({len(s)/len(o)*100:.0f}%)")

    print()
    print("=" * 92)
    print("权证覆盖的 32 个标的中，哪些的波动率预测可信")
    print("=" * 92)
    unds = {"00700": "腾讯", "09988": "阿里", "00981": "中芯", "01347": "华虹",
            "01810": "小米", "00992": "联想", "09618": "京东", "09992": "泡泡玛特",
            "01211": "比亚迪", "03750": "宁德", "02015": "理想", "01299": "友邦",
            "02318": "平安", "00005": "汇丰", "00388": "港交所", "02269": "药明",
            "02020": "安踏", "02331": "李宁", "01928": "金沙", "02899": "紫金",
            "00857": "中石油", "00883": "中海油", "01024": "快手", "09999": "网易",
            "09888": "百度", "03690": "美团", "03968": "招行", "00939": "建行",
            "01398": "工行", "03988": "中行", "01288": "农行", "02018": "瑞声"}
    print(f"{'代码':8s}{'标的':10s}{'样本外R²':>9s}{'基准R²':>9s}"
          f"{'改进':>8s}  可信度")
    sub = o[o.code.isin(unds)].sort_values("r2_har", ascending=False)
    for r in sub.itertuples():
        if r.r2_har > 0.5:
            v = "✅ 高"
        elif r.r2_har > 0.3:
            v = "△ 中"
        elif r.r2_har > 0:
            v = "❌ 弱"
        else:
            v = "❌❌ 无效"
        print(f"{r.code:8s}{unds[r.code]:10s}{r.r2_har:>9.3f}{r.r2_naive:>9.3f}"
              f"{r.improve:>+7.1f}%  {v}")


if __name__ == "__main__":
    main()
