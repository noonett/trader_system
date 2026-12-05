# -*- coding: utf-8 -*-
"""用港交所官方权证数据，直接检验「IV 低于实际波动 → 权证更赚钱」是否成立。

为什么这次是决定性的：
    以前我用「期权价格反解 IV」再与「历史 RV」比较，两个都是估计量。
    现在港交所直接给每只权证每个交易日的官方 IV 与收市价，
    而且我可以算出【未来】真正实现的波动——它就是期权应该定价的那个东西。
    不再有代理变量。

检验设计：
    对每个 (权证, 日期)：
        gap_t   = 未来 N 日的标的实际波动 − 当日 IV     ← 真正的「便宜」程度
        ret     = 权证从 t 到 t+N 的收益
    核心问题：gap_t 大（便宜）的权证，ret 是否更高？

    控制变量：Delta（决定权证收益的杠杆方向）、剩余天数、街货占比。

关键纪律：
    1) 只用当日及之前的信息做分组（gap_t 里虽然有未来波动，但那是「事后验证」，
       不是「决策依据」——这个检验的目的就是看事后验证的结果与收益是否一致）
    2) 收益窗口与波动窗口严格一致
    3) 剔除剩余天数不足、无成交的观测
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
DW = os.path.join(OUT, "hkex_dw", "dw_panel.pkl")
KL = os.path.join(OUT, "kline_cache")

HORIZON = 20        # 交易日
MIN_DTE = 25        # 剩余天数下限（避免临近到期）
MIN_VOLUME = 100000  # 当日成交张数下限（保证可交易）


def underlying_vol_panel() -> pd.DataFrame:
    """每个标的每日的「未来 N 日已实现波动」。"""
    rows = []
    for f in os.listdir(KL):
        if not f.endswith(".csv"):
            continue
        code = f[:-4]
        try:
            d = pd.read_csv(os.path.join(KL, f))
            if len(d) < 200:
                continue
            d["date"] = pd.to_datetime(d["date"])
            col = "adj" if "adj" in d.columns else "px"
            d = d.dropna(subset=[col]).sort_values("date").set_index("date")
            r = d[col].pct_change()
            # 未来 HORIZON 日的年化波动
            fwd = r.shift(-1).rolling(HORIZON).std().shift(-(HORIZON - 1)) * math.sqrt(252)
            # 过去 HORIZON 日的年化波动
            past = r.rolling(HORIZON).std() * math.sqrt(252)
            mm = pd.DataFrame({"rv_fwd": fwd, "rv_past": past}).dropna(how="all")
            mm["code"] = code
            rows.append(mm.reset_index())
        except Exception:  # noqa: BLE001
            continue
    p = pd.concat(rows, ignore_index=True)
    return p.rename(columns={"code": "underlying"})


def main():
    if not os.path.exists(DW):
        print("缺少 dw_panel.parquet，先运行 python -m lens3.hkex_dw")
        return
    print("读取权证面板…", flush=True)
    w = pd.read_pickle(DW)
    print(f"  原始 {len(w)} 行，{w.code.nunique()} 只权证，{w.date.nunique()} 天")

    # 基础过滤
    w = w[w.close > 0]
    w = w[w.iv.notna() & (w.iv > 1) & (w.iv < 400)]
    w = w[w.delta.notna()]
    w = w[w.strike > 0]
    w = w[w.ratio > 0]
    w = w[w.maturity.notna()]
    w["dte"] = (w.maturity - w.date).dt.days
    w = w[w.dte >= MIN_DTE]
    print(f"  有效条款后 {len(w)} 行")

    # 标的未来波动
    print("计算标的未来/过去已实现波动…", flush=True)
    uv = underlying_vol_panel()
    uv = uv.dropna(subset=["rv_fwd"])
    w = w.merge(uv, on=["underlying", "date"], how="inner")
    print(f"  与标的波动合并后 {len(w)} 行")

    # 权证未来收益
    print("计算权证未来收益…", flush=True)
    w = w.sort_values(["code", "date"])
    w["ret_fwd"] = w.groupby("code")["close"].shift(-HORIZON) / w["close"] - 1
    w = w[w.ret_fwd.notna()]
    # 剔除异常（拆股、数据错误）
    w = w[w.ret_fwd.between(-0.99, 20)]
    print(f"  有未来收益 {len(w)} 行")

    # 核心变量
    w["gap_fwd"] = (w.rv_fwd * 100) - w.iv        # 未来波动 − IV
    w["gap_past"] = (w.rv_past * 100) - w.iv      # 过去波动 − IV（原口径）
    w = w[w.volume >= MIN_VOLUME]
    print(f"  成交额过滤后 {len(w)} 行，{w.code.nunique()} 只，{w.date.nunique()} 天\n")
    if not len(w):
        print("样本为空")
        return

    w.to_pickle(os.path.join(OUT, "dw_backtest_panel.pkl"))

    # ---- 检验一：gap_fwd 与未来收益的关系
    print("=" * 88)
    print("检验一：IV 是否低于「未来实际波动」→ 权证未来收益（控制 Delta）")
    print("=" * 88)
    w["delta_bin"] = pd.cut(w.delta.abs(), [0, 0.15, 0.3, 0.5, 0.7, 1.0])
    res = []
    for b, g in w.groupby("delta_bin", observed=True):
        if len(g) < 500:
            continue
        try:
            g = g.assign(q=pd.qcut(g.gap_fwd, 5, labels=False, duplicates="drop"))
        except Exception:  # noqa: BLE001
            continue
        if g.q.nunique() < 4:
            continue
        row = {"delta档": str(b), "n": len(g)}
        for q in sorted(g.q.unique()):
            row[f"Q{int(q)+1}"] = g[g.q == q].ret_fwd.mean() * 100
        res.append(row)
    r1 = pd.DataFrame(res)
    if len(r1):
        print(r1.round(2).to_string(index=False))
        print("\n  Q1=gap 最小（IV 最贵）  Q5=gap 最大（IV 最便宜）")
        # Q5 - Q1
        if "Q5" in r1.columns and "Q1" in r1.columns:
            print(f"  Q5 − Q1 平均价差：{(r1['Q5'] - r1['Q1']).mean():+.2f} 个百分点"
                  f"（正数=便宜的更赚钱）")

    # ---- 检验二：分日横截面相关
    print()
    print("=" * 88)
    print("检验二：逐日横截面，gap_fwd 与未来收益的秩相关")
    print("=" * 88)
    ics = []
    for d, g in w.groupby("date"):
        if len(g) < 200:
            continue
        x = g.gap_fwd.values
        y = g.ret_fwd.values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 200:
            continue
        rx = pd.Series(x[ok]).rank().values
        ry = pd.Series(y[ok]).rank().values
        if rx.std() == 0 or ry.std() == 0:
            continue
        ics.append(np.corrcoef(rx, ry)[0, 1])
    s = pd.Series(ics)
    if len(s) > 3:
        t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
        print(f"  有效天数 {len(s)}")
        print(f"  IC 均值 {s.mean():+.4f}   中位 {s.median():+.4f}   "
              f"正比例 {(s > 0).mean()*100:.0f}%")
        print(f"  t 值 {t:+.2f}   →  {'显著' if abs(t) > 1.96 else '不显著'}")

    # ---- 检验三：原口径对比
    print()
    print("=" * 88)
    print("检验三：用「过去波动 − IV」是否也能预测（原口径）")
    print("=" * 88)
    ics2 = []
    for d, g in w.groupby("date"):
        if len(g) < 200:
            continue
        x = g.gap_past.values
        y = g.ret_fwd.values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 200:
            continue
        rx = pd.Series(x[ok]).rank().values
        ry = pd.Series(y[ok]).rank().values
        if rx.std() == 0 or ry.std() == 0:
            continue
        ics2.append(np.corrcoef(rx, ry)[0, 1])
    s2 = pd.Series(ics2)
    if len(s2) > 3:
        t2 = s2.mean() / (s2.std(ddof=1) / math.sqrt(len(s2)))
        print(f"  IC 均值 {s2.mean():+.4f}   t 值 {t2:+.2f}   "
              f"→ {'显著' if abs(t2) > 1.96 else '不显著'}")

    # ---- 检验四：街货量是否预测收益
    print()
    print("=" * 88)
    print("检验四：街货量占比（发行商存货）是否预测权证收益")
    print("=" * 88)
    if w.out_pct.notna().sum() > 1000:
        ics3 = []
        for d, g in w.groupby("date"):
            g = g.dropna(subset=["out_pct", "ret_fwd"])
            if len(g) < 200:
                continue
            rx = pd.Series(g.out_pct.values).rank().values
            ry = pd.Series(g.ret_fwd.values).rank().values
            if rx.std() == 0 or ry.std() == 0:
                continue
            ics3.append(np.corrcoef(rx, ry)[0, 1])
        s3 = pd.Series(ics3)
        if len(s3) > 3:
            t3 = s3.mean() / (s3.std(ddof=1) / math.sqrt(len(s3)))
            print(f"  IC 均值 {s3.mean():+.4f}   t 值 {t3:+.2f}   "
                  f"→ {'显著' if abs(t3) > 1.96 else '不显著'}")


if __name__ == "__main__":
    main()
