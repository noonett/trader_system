# -*- coding: utf-8 -*-
"""可交易版本：只用决策时可得的信息，做权证组合回测。

必须澄清上一版的错误：
    上一版检验一/二用了 gap_fwd = 未来波动 − IV，
    这含未来信息，属于前视偏差，不能作为信号。
    它的价值只在于证明「机制存在」——权证价格确实对实际波动有反应。

本版只用当日及之前可得的信息：
    gap_past = 过去 20 日标的实际波动 − 当日 IV
    这是决策时真实可观测的量。

设计：
    每 20 个交易日为一个调仓期
    在每个调仓日，按 gap_past 分组（同时控制 Delta 区间）
    持有 20 个交易日，统计各组平均收益
    计算可实现的年化收益与统计显著性

注意：
    权证有到期归零风险，组合内必须分散；
    本测试不含交易成本，且假设按收市价成交——实盘做不到。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PANEL = os.path.join(OUT, "dw_backtest_panel.pkl")

HORIZON = 20
N_BUCKET = 5


def main():
    if not os.path.exists(PANEL):
        print("缺少 dw_backtest_panel.pkl，先运行 python -m lens3.dw_backtest")
        return
    d = pd.read_pickle(PANEL)
    print(f"面板 {len(d)} 行，{d.code.nunique()} 只权证，{d.date.nunique()} 天\n")

    # 只用可得信息
    d = d.dropna(subset=["gap_past", "ret_fwd", "delta"]).copy()
    print(f"可用 {len(d)} 行")

    # 控制 delta：只在每个 delta 档内比较，避免「便宜的是深度价内」这种混淆
    d["dbin"] = pd.cut(d.delta.abs(), [0, 0.2, 0.4, 0.6, 0.8, 1.0])
    d = d[d.dbin.notna()]

    # ---- 全体分组（不控 delta）
    print()
    print("=" * 84)
    print("A. 不控制 Delta：按「过去波动 − IV」分五组，未来 20 日权证平均收益")
    print("=" * 84)
    rows = []
    for dt, g in d.groupby("date"):
        if len(g) < 300:
            continue
        try:
            g = g.assign(q=pd.qcut(g.gap_past, N_BUCKET, labels=False,
                                   duplicates="drop"))
        except Exception:  # noqa: BLE001
            continue
        for q in range(N_BUCKET):
            s = g[g.q == q]
            if len(s):
                rows.append(dict(date=dt, q=q, n=len(s), ret=s.ret_fwd.mean()))
    res = pd.DataFrame(rows)
    if not len(res):
        print("样本不足")
        return
    piv = res.pivot_table(index="date", columns="q", values="ret")
    piv = piv.dropna()
    print(f"  横截面天数 {len(piv)}")
    print(f"  {'组':6s}{'平均收益':>12s}{'中位':>10s}{'正收益天数占比':>14s}")
    for q in piv.columns:
        s = piv[q]
        print(f"  Q{int(q)+1:<5d}{s.mean()*100:>11.2f}%{s.median()*100:>9.2f}%"
              f"{(s>0).mean()*100:>13.0f}%")
    if 0 in piv.columns and N_BUCKET - 1 in piv.columns:
        sp = piv[N_BUCKET - 1] - piv[0]
        t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp)))
        print(f"\n  Q5 − Q1 = {sp.mean()*100:+.2f} 个百分点/20日   t = {t:+.2f}")
        ann = (1 + sp.mean()) ** (252 / HORIZON) - 1
        print(f"  若每 20 日重复此价差，年化约 {ann*100:+.0f}%（仅价差，非绝对收益）")

    # ---- 控制 delta
    print()
    print("=" * 84)
    print("B. 控制 Delta 后（每个 delta 档内各自分组）")
    print("=" * 84)
    out = []
    for db, gd in d.groupby("dbin", observed=True):
        if len(gd) < 5000:
            continue
        rr = []
        for dt, g in gd.groupby("date"):
            if len(g) < 100:
                continue
            try:
                g = g.assign(q=pd.qcut(g.gap_past, 3, labels=False, duplicates="drop"))
            except Exception:  # noqa: BLE001
                continue
            lo = g[g.q == 0].ret_fwd.mean() if (g.q == 0).any() else np.nan
            hi = g[g.q == g.q.max()].ret_fwd.mean() if len(g.q.unique()) else np.nan
            if np.isfinite(lo) and np.isfinite(hi):
                rr.append(hi - lo)
        s = pd.Series(rr).dropna()
        if len(s) < 20:
            continue
        t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s))) if s.std(ddof=1) > 0 else np.nan
        out.append(dict(delta档=str(db), n_days=len(s),
                        便宜组减贵组=s.mean() * 100, t=t))
    if out:
        r2 = pd.DataFrame(out)
        print(r2.round(2).to_string(index=False))
        print("\n  （每档内：gap_past 最高 1/3 减最低 1/3 的平均收益差）")

    # ---- 纯组合：只买最便宜的一组
    print()
    print("=" * 84)
    print("C. 可执行组合：每次只买 gap_past 最高 10% 的权证")
    print("=" * 84)
    port = []
    for dt, g in d.groupby("date"):
        if len(g) < 300:
            continue
        n = max(int(len(g) * 0.10), 20)
        top = g.nlargest(n, "gap_past")
        bot = g.nsmallest(n, "gap_past")
        port.append(dict(date=dt, n=n,
                         top=top.ret_fwd.mean(), bot=bot.ret_fwd.mean(),
                         allm=g.ret_fwd.mean()))
    P = pd.DataFrame(port).dropna()
    if len(P):
        print(f"  调仓日 {len(P)}  每次持仓 {P.n.median():.0f} 只")
        for c, lb in (("top", "买最便宜10%"), ("allm", "全体权证均值"),
                      ("bot", "买最贵10%")):
            s = P[c]
            ann = (1 + s.mean()) ** (252 / HORIZON) - 1
            print(f"  {lb:16s} 20日均收益 {s.mean()*100:+7.2f}%   "
                  f"年化 {ann*100:+8.1f}%   正收益期数 {(s>0).sum()}/{len(s)}")
        sp = P.top - P.bot
        t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp)))
        print(f"\n  多空价差 {sp.mean()*100:+.2f}%/20日   t = {t:+.2f}")
        print(f"\n  注意：权证到期归零，单个权证期望为负；")
        print(f"  上述收益是等权组合，未计交易成本与滑点。")

    # ---- 稳定性
    print()
    print("=" * 84)
    print("D. 按月看组合是否稳定")
    print("=" * 84)
    if len(P):
        P["month"] = pd.to_datetime(P.date).dt.to_period("M")
        g = P.groupby("month").agg(n=("top", "count"),
                                   top=("top", "mean"),
                                   allm=("allm", "mean"),
                                   bot=("bot", "mean"))
        g["top%"] = g.top * 100
        g["all%"] = g.allm * 100
        g["bot%"] = g.bot * 100
        g["spread"] = (g.top - g.bot) * 100
        print(g[["n", "top%", "all%", "bot%", "spread"]].round(2).to_string())
        print(f"\n  买最便宜一组的正收益月份 {(g.top>0).sum()}/{len(g)}")


if __name__ == "__main__":
    main()
