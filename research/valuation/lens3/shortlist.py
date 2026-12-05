# -*- coding: utf-8 -*-
"""最终候选清单：把「值得看」的筛出来，方向由人判断。

筛选逻辑（数据侧只做这些，不做方向判断）：
    1) 定价便宜：IV < 自身均值回归后的预期波动（价差 > +5pp）
    2) 流动性：权证价格 ≥ 0.03（仙证买卖价差可吃掉 10%）
    3) 结构合理：Delta 在 0.2~0.8（既不深度价内也不深度价外）
    4) 期限：剩余 20~250 天（太短无时间，太长时间价值总量大）
    5) 标的有历史数据可算自身波动均值

输出：认购、认沽各一张表，含做判断需要的全部数字
    —— 行权价、剩余天数、价外幅度、IV、预期波动、价差、
       Delta、保本需移动多少、保本概率、±10% 情景收益、最大亏损
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")
GAP = os.path.join(OUT, "warrant_gap_final.csv")

B_REVERT = 0.5
MIN_GAP = 5.0
MIN_PX = 0.03
DELTA_LO, DELTA_HI = 0.20, 0.80


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def main():
    d = pd.read_csv(GAP, dtype={"code": str, "und": str})
    d = d.dropna(subset=["delta", "gap", "exp_rv"])
    n0 = len(d)

    f = d[(d.gap >= MIN_GAP) & (d.px >= MIN_PX)
          & (d.delta.abs().between(DELTA_LO, DELTA_HI))
          & (d.dte >= 20) & (d.dte <= 250)].copy()
    print("=" * 100)
    print("筛选漏斗")
    print("=" * 100)
    print(f"  有完整计算的权证          {n0:4d} 只")
    print(f"  定价便宜（价差 ≥ +5pp）    {(d.gap>=MIN_GAP).sum():4d} 只")
    print(f"  + 价格 ≥ 0.03            "
          f"{((d.gap>=MIN_GAP)&(d.px>=MIN_PX)).sum():4d} 只")
    print(f"  + Delta 0.2~0.8          "
          f"{((d.gap>=MIN_GAP)&(d.px>=MIN_PX)&d.delta.abs().between(DELTA_LO,DELTA_HI)).sum():4d} 只")
    print(f"  + 剩余 20~250 天          {len(f):4d} 只  ← 最终候选")

    if not len(f):
        print("\n没有符合条件的候选。")
        return

    # 计算做判断需要的一切
    R, Q = 0.04, 0.01
    rows = []
    for r in f.itertuples():
        call = r.typ == "认购"
        ratio = None
        # ratio 不在 gap 表里，从原 rank 表补
        rows.append(dict(
            code=r.code, name=r.name, typ=r.typ, und=r.und, und_name=r.und_name,
            K=r.K, S0=r.S0, dte=r.dte, px=r.px, otm=r.otm,
            iv=r.iv, exp_rv=r.exp_rv, own_mean=r.own_mean,
            gap=r.gap, delta=r.delta,
        ))
    g = pd.DataFrame(rows)

    # 补 ratio
    rank = pd.read_csv(os.path.join(OUT, "warrant_rank.csv"),
                       dtype={"code": str})
    ratio_map = dict(zip(rank.code, rank.ratio))
    g["ratio"] = g.code.map(ratio_map)

    # 保本点、保本概率、情景收益
    def enrich(r):
        call = r.typ == "认购"
        ratio = r.ratio if r.ratio and r.ratio > 0 else 1
        T = r.dte / 365
        sig = r.exp_rv / 100
        # 保本
        be = (r.K + r.px * ratio) if call else (r.K - r.px * ratio)
        need = (be / r.S0 - 1) * 100
        p_be = None
        if sig > 0 and T > 0 and be > 0:
            d2 = (math.log(r.S0 / be) + (R - Q - 0.5 * sig ** 2) * T) / (sig * math.sqrt(T))
            p_be = ncdf(d2) if call else ncdf(-d2)
        # ±10% 情景（到期）——认购与认沽的到期价值公式不同，不能混用
        if call:
            ret_up = (max(r.S0 * 1.10 - r.K, 0) / ratio) / r.px - 1
            ret_dn = (max(r.S0 * 0.90 - r.K, 0) / ratio) / r.px - 1
        else:
            ret_up = (max(r.K - r.S0 * 1.10, 0) / ratio) / r.px - 1
            ret_dn = (max(r.K - r.S0 * 0.90, 0) / ratio) / r.px - 1
        return pd.Series(dict(be=be, need=need, p_be=(p_be * 100 if p_be else None),
                              ret_up=ret_up * 100, ret_dn=ret_dn * 100))

    g = pd.concat([g, g.apply(enrich, axis=1)], axis=1)

    for typ in ("认购", "认沽"):
        s = g[g.typ == typ].sort_values("gap", ascending=False).head(10)
        print()
        print("=" * 132)
        print(f"{typ}：最便宜的 {len(s)} 只（已过滤流动性、Delta、期限）")
        print("=" * 132)
        print(f"{'代码':8s}{'标的':11s}{'行权':>8s}{'剩':>4s}{'价':>7s}"
              f"{'价外':>7s}{'IV':>6s}{'预期RV':>7s}{'价差':>8s}{'Delta':>7s}"
              f"{'保本需':>8s}{'保本率':>7s}{'+10%':>8s}{'-10%':>8s}")
        for r in s.itertuples():
            print(f"{r.code:8s}{str(r.und_name)[:10]:11s}{r.K:>8.2f}{r.dte:>4d}"
                  f"{r.px:>7.3f}{r.otm:>+6.1f}%{r.iv:>5.1f}%{r.exp_rv:>6.1f}%"
                  f"{r.gap:>+7.1f}pp{r.delta:>+7.2f}"
                  f"{r.need:>+7.1f}%"
                  f"{(f'{r.p_be:.0f}%' if r.p_be else '—'):>7s}"
                  f"{r.ret_up:>+7.0f}%{r.ret_dn:>+7.0f}%")
        print()
        print(f"  {'+10%':>6s} / {'-10%':>6s} 指到期时正股涨/跌 10% 的权证收益率")
        print(f"  {'保本需':>6s} 指正股需移动多少才不亏；{'保本率':>6s} 是达到该移动的概率")

    g.to_csv(os.path.join(OUT, "shortlist.csv"), index=False, encoding="utf-8-sig")

    # 综合评分：价差大 + 保本率合理 + 赔率高
    print()
    print("=" * 132)
    print("综合排序（价差 + 保本率 + 有利方向赔率，三者等权百分位）")
    print("=" * 132)
    h = g.dropna(subset=["p_be"]).copy()
    if len(h):
        h["s_gap"] = h.gap.rank(pct=True)
        h["s_prob"] = h.p_be.rank(pct=True)
        h["s_ret"] = h.apply(
            lambda r: r.ret_up if r.typ == "认购" else r.ret_dn, axis=1).rank(pct=True)
        h["score"] = (h.s_gap + h.s_prob + h.s_ret) / 3
        h = h.sort_values("score", ascending=False).head(12)
        print(f"{'代码':8s}{'标的':11s}{'类型':5s}{'行权':>8s}{'剩':>4s}{'价':>7s}"
              f"{'价外':>7s}{'IV':>6s}{'价差':>8s}{'Delta':>7s}"
              f"{'保本率':>7s}{'有利10%':>9s}{'评分':>7s}")
        for r in h.itertuples():
            fav = r.ret_up if r.typ == "认购" else r.ret_dn
            print(f"{r.code:8s}{str(r.und_name)[:10]:11s}{r.typ:5s}"
                  f"{r.K:>8.2f}{r.dte:>4d}{r.px:>7.3f}{r.otm:>+6.1f}%"
                  f"{r.iv:>5.1f}%{r.gap:>+7.1f}pp{r.delta:>+7.2f}"
                  f"{r.p_be:>6.0f}%{fav:>+8.0f}%{r.score:>7.2f}")
        h.to_csv(os.path.join(OUT, "shortlist_ranked.csv"), index=False,
                 encoding="utf-8-sig")


if __name__ == "__main__":
    main()
