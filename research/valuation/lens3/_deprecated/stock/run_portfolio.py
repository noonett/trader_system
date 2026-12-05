# -*- coding: utf-8 -*-
"""组合层回测：把显著的因子做成策略，看真实收益。

第一性原理：
    IC 显著只说明「排序有信息」，不说明「能赚钱」。
    必须看：按月换仓、等权持有 60 天，实际年化多少、最大回撤多少、逐年是否稳定。

纪律：
    1) 每个月末只用当时可见的数据排序
    2) 前向 60 日复权收益
    3) 分「全样本」与「流动性过滤」两组——后者防微盘股假象
    4) 报逐年结果，防止「全靠某一年」

用法：
    python -m lens3.run_portfolio
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402

OUT = E.OUT
PANEL = os.path.join(OUT, "backtest_panel.csv")


def load_panel() -> pd.DataFrame:
    d = pd.read_csv(PANEL, dtype={"code": str})
    d["date"] = pd.to_datetime(d["date"])
    d["code"] = d.code.str.zfill(5)
    return d


def zscore(s: pd.Series) -> pd.Series:
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd and sd > 0 else s * 0


def build_scores(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    d["z_lowpb"] = d.groupby("date")["pb"].transform(lambda s: -zscore(s))
    d["z_highroe"] = d.groupby("date")["roe"].transform(zscore)
    d["z_highmargin"] = d.groupby("date")["net_margin"].transform(zscore)
    d["z_cash"] = d.groupby("date")["ocf_sales"].transform(zscore)
    d["z_lowpct"] = d.groupby("date")["pb_pct"].transform(lambda s: -zscore(s))
    d["score_value"] = d.z_lowpb + d.z_highroe            # 低PB + 高ROE
    d["score_quality"] = d.z_highroe + d.z_highmargin + d.z_cash
    d["score_r1"] = d.z_lowpct + d.z_highroe              # 原 R1
    return d


def cohort_returns(d: pd.DataFrame, score: str, q: float = 0.1) -> pd.DataFrame:
    """每月取分数最高的 q 比例，等权，记该组前向 60 日均值。"""
    rows = []
    for t, g in d.groupby("date"):
        g = g.dropna(subset=[score, "fwd"])
        if len(g) < 60:
            continue
        n = max(int(len(g) * q), 5)
        top = g.nlargest(n, score)
        bot = g.nsmallest(n, score)
        rows.append(dict(date=t, n=len(g), top=top.fwd.mean(),
                         bot=bot.fwd.mean(), allm=g.fwd.mean()))
    return pd.DataFrame(rows)


def summarize(c: pd.DataFrame, name: str) -> dict:
    if not len(c):
        return dict(name=name, n=0)
    spread = c.top - c.allm
    # 每年 60 日窗口数 → 年化（一年约 6 个重叠 60 日窗口，用非重叠折算更保守：取 6）
    ann = (1 + c.top.mean()) ** (252 / 60) - 1
    ann_b = (1 + c.allm.mean()) ** (252 / 60) - 1
    t = spread.mean() / (spread.std(ddof=1) / np.sqrt(len(spread))) if spread.std(ddof=1) > 0 else np.nan
    return dict(name=name, months=len(c),
                top_ret=c.top.mean() * 100, bot_ret=c.bot.mean() * 100,
                bench=c.allm.mean() * 100,
                excess=(c.top.mean() - c.allm.mean()) * 100,
                t=t, ann=ann * 100, ann_b=ann_b * 100,
                hit=(c.top > c.allm).mean() * 100)


def yearly(c: pd.DataFrame) -> pd.DataFrame:
    c = c.copy()
    c["year"] = pd.to_datetime(c.date).dt.year
    g = c.groupby("year").agg(months=("top", "count"),
                              top=("top", "mean"), bench=("allm", "mean"))
    g["excess"] = (g.top - g.bench) * 100
    g["top"] = g.top * 100
    g["bench"] = g.bench * 100
    return g.round(2)


def main():
    print("=" * 88)
    print("组合层回测：每月换仓、等权、持有 60 天")
    print("=" * 88)
    d = load_panel()
    d = d.dropna(subset=["fwd"])
    print(f"面板 {len(d)} 行，{d.date.nunique()} 个月，{d.code.nunique()} 只\n")

    d = build_scores(d)

    # 流动性过滤：用当日横截面的 PB 与价格做一个粗代理
    # （没有成交额历史，只能剔除极低价股，避免仙股噪声）
    d_liq = d[d.px >= 0.5].copy()
    print(f"流动性过滤（股价≥0.5）后 {len(d_liq)} 行，"
          f"{d_liq.code.nunique()} 只\n")

    strategies = [("score_value", "低PB + 高ROE"),
                  ("score_quality", "高ROE + 高净利率 + 好现金流"),
                  ("score_r1", "原 R1（PB分位 + ROE）")]

    print("=" * 100)
    print("各组策略：Top 10% 等权 vs 全样本基准")
    print("=" * 100)
    print(f"{'策略':30s}{'样本':>5s}{'策略月均':>3s}{'基准':>8s}{'超额':>8s}"
          f"{'t值':>7s}{'年化':>8s}{'基准年化':>9s}{'胜月率':>8s}")
    res = []
    for universe, label in ((d, "全样本"), (d_liq, "流动性过滤")):
        for col, nm in strategies:
            c = cohort_returns(universe, col)
            s = summarize(c, f"{nm}｜{label}")
            res.append(s)
            if not s.get("months"):
                continue
            print(f"{s['name'][:29]:30s}{s['months']:>5d}"
                  f"{s['top_ret']:>9.2f}%{s['bench']:>7.2f}%"
                  f"{s['excess']:>+7.2f}%{(f'{s[chr(116)]:+.2f}'):>7s}"
                  f"{s['ann']:>7.1f}%{s['ann_b']:>8.1f}%{s['hit']:>7.0f}%")
    pd.DataFrame(res).to_csv(os.path.join(OUT, "portfolio_summary.csv"),
                             index=False, encoding="utf-8-sig")

    # 逐年稳定性
    print()
    for col, nm in strategies:
        for universe, label in ((d_liq, "流动性过滤"),):
            c = cohort_returns(universe, col)
            if not len(c):
                continue
            print("=" * 76)
            print(f"{nm}｜{label}：逐年超额")
            print("=" * 76)
            print(yearly(c).to_string())
            print()

    # 关键对照：Top10% 与 Bottom10% 的价差
    print("=" * 88)
    print("多空价差（Top 10% − Bottom 10%，仅作信息量参考，A股港股做空受限）")
    print("=" * 88)
    for col, nm in strategies:
        for universe, label in ((d_liq, "流动性过滤"),):
            c = cohort_returns(universe, col)
            if not len(c):
                continue
            sp = c.top - c.bot
            t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
            print(f"{nm[:28]:30s}{label:10s} "
                  f"月均价差 {sp.mean()*100:+6.2f}%  t={t:+.2f}")


if __name__ == "__main__":
    main()
