# -*- coding: utf-8 -*-
"""严格版稳定性与期望：用标的等权 + 日历对齐的面板重做。

被取代的模块：
    verify_stability.py  用 bt_2d.pkl（不等权、und_fwd 有 12% 错分）
    verify_expected.py   同上

新面板 bt_2d_eq.pkl 的构造（verify_2d_strict）：
    按 (日期, 标的, 品种, ROE档, gap档) 取均值 → 每行代表一个标的单元格
    und_fwd 按完整交易日历 reindex 后计算，不做 shift 位移

检验：
    ① 三条规则的分月收益
    ② 前半段 vs 后半段
    ③ 前 3 月贡献
    ④ 方向对 / 方向错的收益 → 最低准确率 → 期望曲线
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

RULES = [("认购·Q1", True, 0, "看涨"),
         ("认沽·Q3", False, 2, "看跌"),
         ("认沽·Q4", False, 3, "看跌")]


def series_for(eq, is_call, rq):
    """该规则逐日的标的等权收益（按方向拆成对/错两侧）。"""
    s = eq[(eq.call == is_call) & (eq.roe_q == rq) & (eq.gap_q == 4)]
    if not len(s):
        return None, None
    ok = s[(s.und_fwd > 0)] if is_call else s[(s.und_fwd <= 0)]
    no = s[(s.und_fwd <= 0)] if is_call else s[(s.und_fwd > 0)]
    a = ok.groupby("date").ret.mean()
    b = no.groupby("date").ret.mean()
    return a, b


def main():
    p = os.path.join(OUT, "bt_2d_eq.pkl")
    if not os.path.exists(p):
        print("缺少 bt_2d_eq.pkl，先运行 python -m lens3.verify_2d_strict")
        return
    eq = pd.read_pickle(p)
    eq["date"] = pd.to_datetime(eq["date"])
    print(f"标的等权面板 {len(eq):,} 行  标的 {eq.underlying.nunique()}  "
          f"{eq.date.nunique()} 天   {eq.date.min().date()} ~ {eq.date.max().date()}")

    print()
    print("=" * 96)
    print("一、方向对 / 方向错 的收益与门槛")
    print("=" * 96)
    print(f"  {'规则':12s}{'方向对':>10s}{'天数':>6s}{'方向错':>10s}{'天数':>6s}"
          f"{'门槛':>9s}{'p=50%':>9s}{'p=55%':>9s}{'p=60%':>9s}")
    res = {}
    for nm, is_call, rq, _ in RULES:
        a, b = series_for(eq, is_call, rq)
        if a is None or len(a) < 15 or len(b) < 10:
            print(f"  {nm:12s} 样本不足（{0 if a is None else len(a)}/"
                  f"{0 if b is None else len(b)}）")
            continue
        ra, rb = a.mean(), b.mean()
        pbe = -rb / (ra - rb) if (ra - rb) != 0 else np.nan
        e = {q: q * ra + (1 - q) * rb for q in (0.5, 0.55, 0.6)}
        res[nm] = dict(ok=ra, no=rb, p=pbe, up=a, dn=b, **{f"e{q}": v
                                                          for q, v in e.items()})
        print(f"  {nm:12s}{ra*100:>+9.2f}%{len(a):>6d}{rb*100:>+9.2f}%"
              f"{len(b):>6d}{pbe*100:>8.1f}%{e[0.5]*100:>+8.2f}%"
              f"{e[0.55]*100:>+8.2f}%{e[0.6]*100:>+8.2f}%")

    print()
    print("=" * 96)
    print("二、分月稳定性（方向对的那一侧）")
    print("=" * 96)
    for nm, r in res.items():
        s = r["up"].copy()
        mm = s.groupby(s.index.to_period("M")).mean()
        pos = (mm > 0).sum()
        tot = mm.sum()
        top3 = mm.nlargest(3).sum() / tot * 100 if abs(tot) > 1e-9 else np.nan
        print(f"\n  【{nm}】正收益月份 {pos}/{len(mm)}   "
              f"前3月贡献 {top3:.0f}%   最好 {mm.max()*100:+.0f}%   "
              f"最差 {mm.min()*100:+.0f}%")
        line = "    "
        for m, v in mm.items():
            line += f"{str(m)[-2:]}月{v*100:+6.0f}%  "
            if len(line) > 88:
                print(line)
                line = "    "
        if line.strip():
            print(line)

    print()
    print("=" * 96)
    print("三、前半段 vs 后半段")
    print("=" * 96)
    for nm, r in res.items():
        s = r["up"].sort_index()
        mid = len(s) // 2
        a, b = s.iloc[:mid], s.iloc[mid:]
        ta = a.mean() / (a.std(ddof=1) / math.sqrt(len(a))) if len(a) > 2 else np.nan
        tb = b.mean() / (b.std(ddof=1) / math.sqrt(len(b))) if len(b) > 2 else np.nan
        print(f"  {nm:12s} 前半 {a.mean()*100:+7.2f}%(t={ta:+.2f})   "
              f"后半 {b.mean()*100:+7.2f}%(t={tb:+.2f})   "
              f"{'同号' if a.mean()*b.mean() > 0 else '★异号'}")

    print()
    print("=" * 96)
    print("四、结论")
    print("=" * 96)
    if res:
        ps = [r["p"] for r in res.values() if np.isfinite(r["p"])]
        print(f"  最低方向准确率门槛：{min(ps)*100:.1f}% ~ {max(ps)*100:.1f}%")
        best = min(res.items(), key=lambda kv: kv[1]["p"])
        print(f"  最优规则：{best[0]}（门槛 {best[1]['p']*100:.1f}%）")
        print(f"    方向对 {best[1]['ok']*100:+.2f}%   "
              f"方向错 {best[1]['no']*100:+.2f}%")
        print(f"    p=55% 时期望 {best[1]['e0.55']*100:+.2f}%  "
              f"p=60% 时期望 {best[1]['e0.6']*100:+.2f}%")
        if min(ps) > 0.5:
            print()
            print("  → 门槛高于 50%：这套规则需要真实的方向判断能力才有正期望。")
            print("    它不提供「无脑套利」，只提供「方向对时的选券放大」。")

    # 样本量
    print()
    print("  各规则的可用天数：")
    for nm, r in res.items():
        print(f"    {nm:12s} 方向对 {len(r['up']):>3} 天   方向错 {len(r['dn']):>3} 天")


if __name__ == "__main__":
    main()
