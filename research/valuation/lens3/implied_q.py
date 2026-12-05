# -*- coding: utf-8 -*-
"""从期权平价反解每个标的的隐含股息率 q。

为什么必须做：
    warrant_rank.py 用 q=1% 是拍脑袋的。
    港股大盘股股息率差异极大（汇丰 ~5.5%、中石油 ~7%、腾讯 ~1%）。
    认购证对 q 极敏感——q 越高，远期价格越低，认购越不值钱。
    用 q=1% 会把高息股的认购证估值抬高，制造假的「便宜」。

反解方法（期权平价）：
    C − P = S·e^(−qT) − K·e^(−rT)
    → e^(−qT) = (C − P + K·e^(−rT)) / S
    → q = −ln(上式) / T

    对同一标的、同一行权价、同一到期日的认购与认沽配对求解，
    同一标的有多组配对时取中位数（稳健）。

输出 out/implied_q.csv
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
RANK = os.path.join(OUT, "warrant_rank.csv")
L2 = os.path.join(OUT, "l2.csv")
R = 0.040


def main():
    d = pd.read_csv(RANK, dtype={"code": str, "und": str})
    l2 = pd.read_csv(L2, dtype={"code": str})
    l2["code"] = l2.code.str.zfill(5)
    nm = dict(zip(l2.code, l2.l1_name))

    # 同一标的 + 同一行权价 + 同一到期 的认购/认沽配对
    # 注意：同一 (标的,K,到期) 往往有多张不同发行商的权证，
    # 必须先按组取中位价再配对，否则 .loc 返回 DataFrame 会被全部丢弃。
    key = ["und", "K", "dte"]
    agg = (d.groupby(key + ["typ"])
             .agg(px=("px", "median"), ratio=("ratio", "median"),
                  S0=("S0", "median"))
             .reset_index())
    calls = agg[agg.typ == "认购"].set_index(key)
    puts = agg[agg.typ == "认沽"].set_index(key)
    common = calls.index.intersection(puts.index)
    print(f"认购组 {len(calls)}  认沽组 {len(puts)}  "
          f"可配对（同标的+同行权价+同到期）：{len(common)} 组")

    rows = []
    for k in common:
        c = calls.loc[k]
        p = puts.loc[k]
        C = c.px * c.ratio
        P = p.px * p.ratio
        S = float(c.S0)
        K = float(c.K)
        T = float(c.dte) / 365.0
        if T <= 0 or S <= 0:
            continue
        num = C - P + K * math.exp(-R * T)
        if num <= 0:
            continue
        ratio = num / S
        if ratio <= 0:
            continue
        q = -math.log(ratio) / T
        if -0.05 <= q <= 0.30:
            rows.append(dict(und=c.name if False else k[0],
                             K=K, dte=int(c.dte), q=q * 100))

    o = pd.DataFrame(rows)
    if not len(o):
        print("没有有效配对")
        return

    g = (o.groupby(["und", "name"])
           .agg(n=("q", "count"), q_med=("q", "median"),
                q_min=("q", "min"), q_max=("q", "max"))
           .reset_index()
           .sort_values("q_med", ascending=False))
    g["q_med"] = g.q_med.round(2)
    g["q_min"] = g.q_min.round(2)
    g["q_max"] = g.q_max.round(2)
    g.to_csv(os.path.join(OUT, "implied_q.csv"), index=False, encoding="utf-8-sig")

    print(f"\n反解出 {len(g)} 个标的的隐含股息率：")
    print(f"{'代码':8s}{'名称':14s}{'组数':>5s}{'中位数':>9s}{'最小':>8s}{'最大':>8s}")
    for r in g.itertuples():
        print(f"{r.und:8s}{str(r.name)[:13]:14s}{r.n:>5d}"
              f"{r.q_med:>8.2f}%{r.q_min:>7.2f}%{r.q_max:>7.2f}%")

    print()
    print("对比 warrant_rank 里用的 q = 1.00%：")
    for r in g.itertuples():
        diff = r.q_med - 1.0
        flag = "⚠️ 显著偏离" if abs(diff) > 1.5 else ""
        print(f"  {str(r.name)[:12]:14s} 隐含 {r.q_med:5.2f}%  "
              f"vs 假设 1.00%  差 {diff:+5.2f}pp  {flag}")


if __name__ == "__main__":
    main()
