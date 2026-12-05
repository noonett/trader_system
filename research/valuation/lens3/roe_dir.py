# -*- coding: utf-8 -*-
"""ROE 在「方向由人判断」的前提下还有什么用。

背景纠正：
    旧结果里 ROE 的十分位价差是 +1.52%/月（t=+2.14），92% 的月份 IC 为正。
    这是有效的，不是负贡献。
    此前说的「排序是负贡献」指的是组合层面（Top10% 总收益 9.9%，
    且 69% 来自 2022-10 单月），那是组合问题，不是因子问题。

要回答的两个问题：
    ① ROE 预测的是「方向」还是「幅度」？
       旧规则表里 ROE>15 的命中率只有 46.4%（低于 50%），但平均收益 +2.58%。
       如果这是真的，ROE 就不该用来选涨跌，而该用来判断「空间」。
    ② 条件于方向正确时，ROE 高 vs 低差多少？
       这与权证 gap 的检验同构，衡量「方向对了之后，质量因子能加多少」。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    p = os.path.join(OUT, "backtest_panel.csv")
    d = pd.read_csv(p, usecols=["date", "code", "roe", "net_margin",
                                "ocf_sales", "pb", "pb_pct", "fwd"])
    d["date"] = pd.to_datetime(d["date"])
    d = d.dropna(subset=["roe", "fwd"])
    print(f"面板 {len(d)} 行  {d.code.nunique()} 只  {d.date.nunique()} 个月  "
          f"{d.date.min().date()} ~ {d.date.max().date()}")
    print(f"fwd 收益：均值 {d.fwd.mean()*100:+.2f}%  "
          f"中位 {d.fwd.median()*100:+.2f}%  上涨 {(d.fwd>0).mean()*100:.1f}%")

    # 每月按 ROE 分五档
    def q5(s):
        try:
            return pd.qcut(s, 5, labels=False, duplicates="drop")
        except Exception:  # noqa: BLE001
            return pd.Series(np.nan, index=s.index)

    d["q"] = d.groupby("date")["roe"].transform(q5)
    d = d[d.q.notna()].copy()

    print()
    print("=" * 84)
    print("一、ROE 预测方向还是幅度")
    print("=" * 84)
    t = d.groupby("q").agg(n=("fwd", "size"), roe_med=("roe", "median"),
                           ret_mean=("fwd", "mean"),
                           ret_med=("fwd", "median"),
                           up_rate=("fwd", lambda x: (x > 0).mean() * 100))
    print(f"  {'档':5s}{'样本':>7s}{'ROE中位':>9s}{'平均收益':>10s}"
          f"{'中位收益':>10s}{'上涨占比':>9s}")
    for idx, r in t.iterrows():
        print(f"  Q{int(idx)+1:<4d}{int(r.n):>7d}{r.roe_med:>8.2f}%"
              f"{r.ret_mean*100:>+9.2f}%{r.ret_med*100:>+9.2f}%"
              f"{r.up_rate:>8.1f}%")
    up = t.up_rate.max() - t.up_rate.min()
    mag = t.ret_mean.max() - t.ret_mean.min()
    print(f"\n  上涨占比的极差(方向) {up:.1f}pp     平均收益的极差(幅度) {mag:.2f}%")
    print(f"  → {'幅度差异远大于方向差异，ROE 是幅度因子' if mag / 100 > up / 100 * 2 else '两者相当'}")

    print()
    print("=" * 84)
    print("二、条件于方向：涨的股票里 ROE 高的涨更多吗")
    print("=" * 84)
    for nm, s in (("上涨样本（方向对，做多）", d[d.fwd > 0]),
                  ("下跌样本（方向对，做空）", d[d.fwd <= 0])):
        s = s.copy()
        s["qq"] = s.groupby("date")["roe"].transform(q5)
        s = s[s.qq.notna()]
        g = s.groupby("qq").fwd.agg(["size", "mean", "median"])
        print(f"\n  【{nm}】n={len(s)}")
        print(f"    {'ROE档':6s}{'样本':>8s}{'平均':>10s}{'中位':>10s}")
        for q, r in g.iterrows():
            print(f"    Q{int(q)+1:<5d}{int(r['size']):>8d}"
                  f"{r['mean']*100:>+9.2f}%{r['median']*100:>+9.2f}%")
        if 4 in g.index and 0 in g.index:
            sp = g.loc[4, "mean"] - g.loc[0, "mean"]
            print(f"    ROE 最高档 − 最低档：{sp*100:+.2f}%")

    print()
    print("=" * 84)
    print("三、换一个问法：ROE 能不能提高方向判断的胜率")
    print("=" * 84)
    print(f"  {'筛选条件':24s}{'样本':>8s}{'上涨占比':>9s}{'平均收益':>10s}")
    for nm, sub in (("全样本", d),
                    ("ROE > 15", d[d.roe > 15]),
                    ("ROE > 20", d[d.roe > 20]),
                    ("ROE 0~15", d[(d.roe > 0) & (d.roe <= 15)]),
                    ("ROE < 0（亏损）", d[d.roe < 0]),
                    ("ROE<0 且 净利率<0", d[(d.roe < 0) & (d.net_margin < 0)])):
        if len(sub) < 200:
            continue
        print(f"  {nm:24s}{len(sub):>8d}{(sub.fwd>0).mean()*100:>8.1f}%"
              f"{sub.fwd.mean()*100:>+9.2f}%")
    print()
    print("  上涨占比越高 = 越能预测方向；平均收益越高 = 越能预测幅度")


if __name__ == "__main__":
    main()
