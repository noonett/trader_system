# -*- coding: utf-8 -*-
"""全量排序：当日所有可分析权证按 gap 排序，认购/认沽分开。

为什么分开排：
    回测（dir_value）显示方向正确时信号增益 +26.09%，方向错误时 0。
    而认购侧的 IC（+0.183）比认沽侧（+0.105）更强。
    两边的定价机制不同（认购被散户推高 IV，认沽需求弱），
    混在一起排会把两个不同的分布压成一个。

排序口径：
    gap = min(RV20, RV60, RV120) − 自算IV
    正数 = 定价低于自身历史波动（便宜），负数 = 高于（贵）

标注：
    期限优  剩余 25~60 天（信号最强区间，IC 0.190）
    成本可  成交均价 ≥0.10（单边价差 ≤1%）
    R²低   标的波动率不可预测（<0.2），gap 可能是测量误差
    有成交  当日成交 ≥100 万张
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dw2

OUT = dw2.OUT


def build(day=None) -> pd.DataFrame:
    p = pd.read_pickle(os.path.join(OUT, "panel_v2.pkl"))
    if day is None:
        day = p.date.max()
    d = p[p.date == pd.Timestamp(day)].copy()
    d = dw2.prepare(d)
    d = d[d.iv.notna()].copy()
    d["call"] = d.cp.str.lower().str.startswith("call")
    d["side"] = np.where(d.call, "认购", "认沽")
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)
    vm = pd.read_csv(os.path.join(OUT, "vol_model_v2.csv"), dtype={"code": str})
    d["r2"] = d.underlying.map(dict(zip(vm.code.str.zfill(5), vm.r2_har)))
    uni = pd.read_csv(os.path.join(OUT, "universe.csv"), dtype={"code": str})
    d["name"] = d.underlying.map(dict(zip(uni.code.str.zfill(5), uni.name)))
    d["dte_ok"] = d.dte.between(25, 60)
    d["cost_ok"] = d.vwap >= 0.10
    d["liq_ok"] = d.volume >= 1_000_000
    d["r2_ok"] = d.r2 >= 0.2
    d["n_flag"] = (d.dte_ok.astype(int) + d.cost_ok.astype(int)
                   + d.liq_ok.astype(int) + d.r2_ok.astype(int))
    # 深度价内/极价外时 IV 反解不可靠：价格几乎全是内在价值，时间价值太小
    # 实证：认购在价外 50%+ 的 gap 中位 -21.2，而 0-5% 只有 -6.5，
    # 这个差异主要来自 IV 估计误差而非真实定价
    d["otm_ok"] = d.otm.abs() <= 25
    return d, day


def fmt(sub: pd.DataFrame, n: int = 30, title: str = ""):
    print()
    print("=" * 132)
    print(f"{title}   共 {len(sub)} 只，按 gap 降序，前 {min(n, len(sub))} 只")
    print("=" * 132)
    print(f"{'代码':7s}{'标的':13s}{'行权':>8s}{'现价':>8s}{'价外':>7s}{'剩':>4s}"
          f"{'均价':>8s}{'自算IV':>8s}{'最低波动':>9s}{'gap':>7s}"
          f"{'Delta':>6s}{'街货':>6s}{'成交万':>7s}{'R²':>5s}  标")
    for r in sub.head(n).itertuples():
        tags = []
        if r.dte_ok:
            tags.append("期限优")
        if r.cost_ok:
            tags.append("成本可")
        if r.liq_ok:
            tags.append("有成交")
        if pd.notna(r.r2) and r.r2 < 0.2:
            tags.append("R²低")
        rr = f"{r.r2:.2f}" if pd.notna(r.r2) else "—"
        print(f"{r.code:7s}{str(r.name)[:11]:13s}{r.strike:>8.2f}{r.S:>8.2f}"
              f"{r.otm:>+7.1f}{r.dte:>4d}{r.vwap:>8.4f}{r.iv:>7.1f}%"
              f"{r.vmin:>8.1f}%{r.gap:>+6.1f}{r.delta:>+6.2f}"
              f"{r.out_pct:>5.1f}%{r.volume/1e4:>7.0f}{rr:>5s}  "
              f"{'·'.join(tags)}")


def main():
    d, day = build()
    print("=" * 132)
    print(f"全量排序   数据日 {day.date()}   "
          f"可分析权证 {len(d)} 只   标的 {d.underlying.nunique()} 个")
    print("=" * 132)
    print(f"  认购 {(~d.call).sum() and d.call.sum()} 只   认沽 {(~d.call).sum()} 只")

    print(f"  |价外|≤25%（IV 可信区间）: {d.otm_ok.sum()} 只")
    d = d[d.otm_ok].copy()
    calls = d[d.call].sort_values("gap", ascending=False)
    puts = d[~d.call].sort_values("gap", ascending=False)

    for nm, sub in (("认购", calls), ("认沽", puts)):
        print()
        print(f"{nm} 侧 gap 分布：")
        print(f"  中位 {sub.gap.median():+.1f}pp   "
              f"均值 {sub.gap.mean():+.1f}pp   "
              f"便宜(gap>0) {(sub.gap>0).sum()} 只 "
              f"({(sub.gap>0).mean()*100:.0f}%)")

    fmt(calls, 30, "【认购】全量排序")
    fmt(puts, 30, "【认沽】全量排序")

    # 四项全过的
    best = d[d.n_flag == 4].sort_values("gap", ascending=False)
    print()
    print("=" * 132)
    print(f"【四项全过】期限优 + 成本可 + 有成交 + R²可用   共 {len(best)} 只")
    print("=" * 132)
    if len(best):
        fmt(best, 40, "")
    else:
        print("  无")
        print()
        print("  各项单独满足的数量：")
        for c, nm in (("dte_ok", "期限优(25-60天)"), ("cost_ok", "成本可(均价≥0.10)"),
                      ("liq_ok", "有成交(≥100万张)"), ("r2_ok", "R²≥0.2")):
            print(f"    {nm:22s} {d[c].sum():4d} 只")
        print()
        print("  三项过的：", len(d[d.n_flag == 3]), "只")
        three = d[d.n_flag == 3].sort_values("gap", ascending=False)
        if len(three):
            fmt(three, 25, "【三项过】")

    # 导出
    cols = ["code", "underlying", "name", "side", "strike", "S", "otm", "dte",
            "vwap", "iv", "rv20", "rv60", "rv120", "vmin", "gap", "delta",
            "out_pct", "volume", "turnover", "r2", "dte_ok", "cost_ok",
            "liq_ok", "r2_ok", "n_flag"]
    d.sort_values(["call", "gap"], ascending=[True, False])[cols].to_csv(
        os.path.join(OUT, "rank_all.csv"), index=False, encoding="utf-8-sig")
    print()
    print(f"→ 全量 {len(d)} 只已导出 out/rank_all.csv")
    print("  列：code underlying name side strike S otm dte vwap iv rv20 rv60 "
          "rv120 vmin gap delta out_pct volume turnover r2 及四个标记")


if __name__ == "__main__":
    main()
