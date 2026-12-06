# -*- coding: utf-8 -*-
"""用绝对 ROE 阈值替代分位：重算门槛与稳定性。

为什么必须替换：
    roe_what 的实测显示，分位口径掩盖了两种不同的公司：
        认购最强的是 ROE 0~5%（+54.9%），不是「Q1 最低」（Q1 里 82% 在亏损）
        真亏损公司（ROE<-20%）反而只有 +23.9%——有生存风险，便宜也涨不动
        认沽随 ROE 单调上升：>20% 达 +47.8%，真亏损仅 +0.9%
    分位还有两个实操问题：
        ① 需要每月重算横截面，「Q1」的边界会移动
        ② 无法在实盘直接执行「买 Q1」

本脚本用绝对条件重算三条候选规则：
    A 认购 · ROE 0~5%（微利未亏）
    B 认购 · ROE <0（亏损）
    C 认沽 · ROE >20%（优质）
    D 认沽 · ROE 10~20%
每条都配 gap 前 20% 过滤，计算方向对/错收益、门槛、分月稳定性。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

CANDS = [
    ("认购·ROE 0~5%", True, 0, 5),
    ("认购·ROE <0", True, -1e9, 0),
    ("认沽·ROE >20%", False, 20, 1e9),
    ("认沽·ROE 10~20%", False, 10, 20),
    ("对照·认购·ROE<0 全部", True, None, None),
]


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d_eq.pkl"))
    d["date"] = pd.to_datetime(d["date"])

    # 市场环境
    mkt = d.groupby("date").und_fwd.median()
    d = d.merge(mkt.rename("mkt").reset_index(), on="date", how="left")
    d["mkt_dir"] = np.where(d.mkt > 0, "涨市", "跌市")

    print("=" * 104)
    print("绝对 ROE 阈值版本的规则")
    print("=" * 104)
    print(f"  {'规则':22s}{'方向对':>10s}{'天数':>6s}{'方向错':>10s}{'天数':>6s}"
          f"{'门槛':>8s}{'p=55%':>9s}{'涨市':>9s}{'跌市':>9s}")
    res = {}
    for nm, is_call, lo, hi in CANDS:
        if lo is None:
            s = d[d.call == is_call]
        else:
            s = d[(d.call == is_call) & (d.roe >= lo) & (d.roe < hi)]
        s = s[s.gap_q == 4]
        if len(s) < 60:
            print(f"  {nm:22s} 样本不足 {len(s)}")
            continue
        ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
        no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
        a = ok.groupby("date").ret.mean()
        b = no.groupby("date").ret.mean()
        if len(a) < 10 or len(b) < 8:
            print(f"  {nm:22s} 天数不足（{len(a)}/{len(b)}）")
            continue
        ra, rb = a.mean(), b.mean()
        p = -rb / (ra - rb) if (ra - rb) != 0 else np.nan
        e55 = 0.55 * ra + 0.45 * rb
        up = ok[ok.mkt_dir == "涨市"].ret
        dn = ok[ok.mkt_dir == "跌市"].ret
        res[nm] = dict(ok=ra, no=rb, p=p, e55=e55, a=a, up=up, dn=dn)
        us = f"{up.mean()*100:+.0f}%({len(up)})" if len(up) >= 30 else f"—({len(up)})"
        ds = f"{dn.mean()*100:+.0f}%({len(dn)})" if len(dn) >= 30 else f"—({len(dn)})"
        print(f"  {nm:22s}{ra*100:>+9.1f}%{len(a):>6d}{rb*100:>+9.1f}%"
              f"{len(b):>6d}{p*100:>7.1f}%{e55*100:>+8.1f}%{us:>9s}{ds:>9s}")

    print()
    print("=" * 104)
    print("分月稳定性（方向对的那一侧）")
    print("=" * 104)
    for nm, r in res.items():
        s = r["a"]
        mm = s.groupby(s.index.to_period("M")).mean()
        tot = mm.sum()
        top3 = mm.nlargest(3).sum() / tot * 100 if abs(tot) > 1e-9 else np.nan
        print(f"  {nm:22s} 正收益 {int((mm>0).sum())}/{len(mm)}   "
              f"前3月 {top3:3.0f}%   最好 {mm.max()*100:+.0f}%   "
              f"最差 {mm.min()*100:+.0f}%")

    print()
    print("=" * 104)
    print("与分位口径的对照")
    print("=" * 104)
    print(f"  {'规则':22s}{'方向对':>10s}{'门槛':>8s}{'公司数':>8s}")
    for nm, r in res.items():
        s = d[(d.call == ("认购" in nm)) & (d.roe_q == 0)] if "Q1" in nm else None
        print(f"  {nm:22s}{r['ok']*100:>+9.1f}%{r['p']*100:>7.1f}%")
    print()
    print("  分位口径（rules_v2）：认购 Q1 +65.3%(门槛35.7%) / "
          "认沽 Q4 +46.7%(门槛32.6%)")

    print()
    print("=" * 104)
    print("结论")
    print("=" * 104)
    if "认购·ROE 0~5%" in res and "认购·ROE <0" in res:
        a = res["认购·ROE 0~5%"]
        b = res["认购·ROE <0"]
        print(f"  认购：微利(0~5%) {a['ok']*100:+.1f}% vs 亏损(<0) {b['ok']*100:+.1f}%")
        print(f"  → {'微利优于亏损，说明「能不能活下去」比「便宜」更重要' if a['ok'] > b['ok'] else '亏损公司反而更好'}")
        print(f"  门槛：微利 {a['p']*100:.1f}%  亏损 {b['p']*100:.1f}%")
    if "认沽·ROE >20%" in res:
        c = res["认沽·ROE >20%"]
        print(f"  认沽：ROE>20% 方向对 {c['ok']*100:+.1f}%，门槛 {c['p']*100:.1f}%")
        print(f"  → 高 ROE 公司的下跌尾部被低估（低波动 → 认沽便宜）")


if __name__ == "__main__":
    main()
