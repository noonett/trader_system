# -*- coding: utf-8 -*-
"""严格版二维验证：修掉审计发现的两个问题。

审计（audit_2d）发现的问题：
    ① 标的前向方向用 groupby.shift(-20)，而标的在权证面板里平均只出现 112/228 天。
       与按日历重排相比，12% 的观测差异 >2pp。这会把「方向对」判错。
    ② 二维单元格被权证多的标的支配：前 8 个标的占 48% 的观测，
       阿里巴巴一家占 13.7%。所以「Q1 认购 +58.8%」可能主要在说一家公司。

修正：
    ① und_fwd 按完整交易日历 reindex 后再算，不用 shift 位移。
    ② 单元聚合前先按 (日期, 标的, 品种, ROE档) 取均值，实现标的等权。
    ③ 同时报告等权前后的对照，让权重影响可见。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def calendar_fwd(d: pd.DataFrame, col: str = "S", h: int = 20):
    """按完整交易日历重算标的前向收益（不给任何标的 shift 位移的机会）。"""
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d = d.copy()
    d["di"] = d.date.map(pos)
    uv = d.groupby(["underlying", "di"])[col].first().reset_index()
    out = []
    for u, g in uv.groupby("underlying"):
        s = g.set_index("di")[col].reindex(range(len(cal)))
        f = s.shift(-h) / s - 1
        out.append(pd.DataFrame({"underlying": u, "di": f.index,
                                 "und_fwd": f.values}))
    fx = pd.concat(out, ignore_index=True)
    return fx


def ic_by(sub, ret="ret", sig="gap", minn=30):
    ics = []
    for _, g in sub.groupby("date"):
        if len(g) < minn:
            continue
        x, y = g[sig].values, g[ret].values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < minn:
            continue
        rx = pd.Series(x[ok]).rank().values
        ry = pd.Series(y[ok]).rank().values
        if rx.std() == 0 or ry.std() == 0:
            continue
        ics.append(np.corrcoef(rx, ry)[0, 1])
    s = pd.Series(ics)
    if len(s) < 8:
        return None
    t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
    return s.mean(), t, len(s)


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d.pkl"))
    d["date"] = pd.to_datetime(d["date"])
    print(f"原始样本 {len(d):,}   标的 {d.underlying.nunique()}   "
          f"{d.date.nunique()} 天")

    print()
    print("=" * 92)
    print("修正① 标的前向方向：按日历重排，不用 shift")
    print("=" * 92)
    fx = calendar_fwd(d, "S", 20)
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    d = d.merge(fx, on=["underlying", "di"], how="left")
    n_ok = d.und_fwd.notna().sum()
    print(f"  重算后有方向数据的 {n_ok:,} / {len(d):,} "
          f"({n_ok/len(d)*100:.1f}%)")
    d = d.dropna(subset=["und_fwd"]).copy()

    print()
    print("=" * 92)
    print("修正② 标的等权：先按 (日期, 标的, 品种, ROE档) 取均值")
    print("=" * 92)
    eq = (d.groupby(["date", "underlying", "call", "roe_q", "gap_q"],
                    observed=True)
          .agg(ret=("ret", "mean"), gap=("gap", "mean"),
               roe=("roe", "first"), und_fwd=("und_fwd", "first"),
               n=("code", "count"))
          .reset_index())
    print(f"  {len(d):,} 条 → {len(eq):,} 条（压缩 "
          f"{100-len(eq)/len(d)*100:.0f}%）")
    c1 = d.groupby("underlying").size()
    c2 = eq.groupby("underlying").size()
    print(f"  前 3 标的占比：等权前 {c1.nlargest(3).sum()/len(d)*100:.1f}% "
          f"→ 等权后 {c2.nlargest(3).sum()/len(eq)*100:.1f}%")

    # ---------- 核心检验：条件于方向正确的二维
    print()
    print("=" * 92)
    print("核心检验：条件于方向正确，ROE 档 × gap 档 的平均收益")
    print("=" * 92)
    for tag, src in (("不等权（原口径）", d), ("标的等权（修正后）", eq)):
        print(f"\n【{tag}】")
        for side, cond, nm in ((True, src.und_fwd > 0, "认购·标的上涨"),
                               (False, src.und_fwd <= 0, "认沽·标的下跌")):
            s = src[(src.call == side) & cond]
            if len(s) < 300:
                print(f"  {nm}: 样本 {len(s)}，不足")
                continue
            piv = s.pivot_table(index="gap_q", columns="roe_q",
                                values="ret", aggfunc="mean")
            hi = s[s.gap_q == 4]
            g = hi.groupby("roe_q").ret.mean() if len(hi) > 80 else None
            line = f"  {nm:16s} n={len(s):>6,}  高gap组内 ROE Q1→Q5: "
            if g is not None and len(g) >= 3:
                line += f"{g.iloc[0]*100:+6.1f}% → {g.iloc[-1]*100:+6.1f}%  " \
                        f"差 {(g.iloc[-1]-g.iloc[0])*100:+6.1f}%"
            print(line)

    # ---------- 精确对比表
    print()
    print("=" * 92)
    print("高 gap 组内，各 ROE 档的平均收益（标的等权口径）")
    print("=" * 92)
    for side, cond, nm in ((True, eq.und_fwd > 0, "认购·涨"),
                           (False, eq.und_fwd <= 0, "认沽·跌")):
        s = eq[(eq.call == side) & cond & (eq.gap_q == 4)]
        if len(s) < 80:
            continue
        g = s.groupby("roe_q").agg(n=("ret", "size"), ret=("ret", "mean"))
        print(f"\n  【{nm}】高 gap 组 n={len(s):,}")
        print(f"    {'ROE档':6s}{'样本':>7s}{'平均收益':>10s}")
        for q, r in g.iterrows():
            print(f"    Q{int(q)+1:<5d}{int(r.n):>7d}{r.ret*100:>+9.1f}%")

    # ---------- 方向准确率门槛重算
    print()
    print("=" * 92)
    print("方向准确率门槛（标的等权口径重算）")
    print("=" * 92)
    print(f"  {'规则':18s}{'方向对':>10s}{'方向错':>10s}{'门槛':>9s}")
    for nm, is_call, rq in (("认购·Q1", True, 0), ("认沽·Q3", False, 2),
                            ("认沽·Q4", False, 3)):
        s = eq[(eq.call == is_call) & (eq.roe_q == rq)]
        if len(s) < 80:
            continue
        right = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
        wrong = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
        if len(right) < 40 or len(wrong) < 20:
            print(f"  {nm:18s} 样本不足（{len(right)}/{len(wrong)}）")
            continue
        a, b = right.ret.mean(), wrong.ret.mean()
        p = -b / (a - b) if (a - b) != 0 else np.nan
        print(f"  {nm:18s}{a*100:>+9.2f}%{b*100:>+9.2f}%{p*100:>8.1f}%")

    eq.to_pickle(os.path.join(OUT, "bt_2d_eq.pkl"))
    print()
    print("  → 等权面板已存 out/bt_2d_eq.pkl")


if __name__ == "__main__":
    main()
