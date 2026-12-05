# -*- coding: utf-8 -*-
"""修正版：按期权剩余期限匹配波动率窗口。

原框架的根本错误：
    把「剩余 31 天的期权 IV」与「过去 120 天的实际波动」相比。
    这两个数字的时间尺度完全不同：
        IV 是市场对未来 31 天波动的预测
        RV120 是过去 120 天的历史波动
    长窗口会把早已过去的旧波动区制混进来，与期权存续期无关。

正确做法：
    按剩余天数 DTE 选择匹配的 RV 窗口：
        DTE ≤ 15   → 用近 10 日 RV
        DTE ≤ 40   → 用近 20 日 RV
        DTE ≤ 70   → 用近 40 日 RV
        DTE ≤ 120  → 用近 60 日 RV
        DTE ≤ 200  → 用近 120 日 RV
        DTE > 200  → 用近 250 日 RV

附加检验：IV 的期限结构
    同一标的不同到期日的 IV 是否单调？
    若远月 IV 低于近月（倒挂），说明市场认为当前高波动会过去，
    此时近月看起来便宜、远月看起来更便宜，需要分辨。
"""
from __future__ import annotations

import math
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")
GAP = os.path.join(OUT, "warrant_gap_final.csv")


def rv_windows(code: str) -> dict:
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return {}
    try:
        d = pd.read_csv(p)
        col = "adj" if "adj" in d.columns else "px"
        r = d[col].pct_change().dropna()
        out = {}
        for w in (10, 20, 40, 60, 120, 250):
            if len(r) >= w:
                out[w] = float(r.tail(w).std() * math.sqrt(252) * 100)
        return out
    except Exception:  # noqa: BLE001
        return {}


def window_for(dte: int) -> int:
    if dte <= 15:
        return 10
    if dte <= 40:
        return 20
    if dte <= 70:
        return 40
    if dte <= 120:
        return 60
    if dte <= 200:
        return 120
    return 250


def main():
    d = pd.read_csv(GAP, dtype={"code": str, "und": str})
    d = d[d.iv.notna() & (d.px >= 0.025)].copy()

    cache = {}
    rows = []
    for r in d.itertuples():
        if r.und not in cache:
            cache[r.und] = rv_windows(r.und)
        vw = cache[r.und]
        if not vw:
            continue
        w = window_for(r.dte)
        # 若目标窗口缺数据，向下退
        while w not in vw and w > 10:
            w = {250: 120, 120: 60, 60: 40, 40: 20, 20: 10}.get(w, 10)
        if w not in vw:
            continue
        rv = vw[w]
        rows.append(dict(
            code=r.code, name=r.name, typ=r.typ, und=r.und, und_name=r.und_name,
            K=r.K, dte=r.dte, px=r.px, otm=r.otm, iv=r.iv,
            win=w, rv_match=rv,
            gap_matched=rv - r.iv,       # 正确口径
            gap_120=r.gap if "gap" in r._fields else None,
        ))
    o = pd.DataFrame(rows)
    o.to_csv(os.path.join(OUT, "warrant_gap_matched.csv"), index=False,
             encoding="utf-8-sig")

    print("=" * 100)
    print("期限匹配后的定价判断（RV 窗口按剩余天数选择）")
    print("=" * 100)
    print(f"可分析 {len(o)} 只，覆盖 {o.und.nunique()} 个标的\n")

    g = (o.groupby(["und", "und_name"])
           .agg(n=("code", "count"), iv=("iv", "median"),
                rv=("rv_match", "median"), gap=("gap_matched", "median"),
                dte=("dte", "median"), win=("win", "median"))
           .reset_index().sort_values("gap", ascending=False))
    print(f"{'代码':8s}{'标的':13s}{'权证':>4s}{'IV':>7s}{'匹配RV':>8s}"
          f"{'窗口':>5s}{'价差':>9s}  判定")
    for r in g.itertuples():
        v = "✅ 便宜" if r.gap > 3 else ("❌ 偏贵" if r.gap < -3 else "· 合理")
        print(f"{r.und:8s}{str(r.und_name)[:12]:13s}{r.n:>4d}{r.iv:>6.1f}%"
              f"{r.rv:>7.1f}%{int(r.win):>5d}{r.gap:>+8.1f}pp  {v}")

    cheap = (g.gap > 3).sum()
    rich = (g.gap < -3).sum()
    print(f"\n  便宜 {cheap} / 合理 {(g.gap.abs()<=3).sum()} / 偏贵 {rich}")
    print(f"  中位价差 {g.gap.median():+.1f}pp")

    # 与旧口径对比
    print()
    print("=" * 100)
    print("与原口径（固定 120 日）的差异：哪些结论被改变")
    print("=" * 100)
    if "gap" in d.columns:
        old = (d.groupby("und").gap.median().rename("old"))
        new = g.set_index("und").gap.rename("new")
        cmp = pd.concat([old, new], axis=1).dropna()
        cmp["delta"] = cmp.new - cmp.old
        cmp = cmp.reindex(cmp.delta.abs().sort_values(ascending=False).index)
        print(f"{'代码':8s}{'原口径':>9s}{'新口径':>9s}{'变化':>9s}  说明")
        for u, r in cmp.head(8).iterrows():
            note = ""
            if r.old > 3 and r.new <= 3:
                note = "← 原判便宜，现不便宜"
            elif r.old <= 3 and r.new > 3:
                note = "← 原不便宜，现便宜"
            print(f"{u:8s}{r.old:>+8.1f}pp{r.new:>+8.1f}pp{r.delta:>+8.1f}pp  {note}")

    # IV 期限结构
    print()
    print("=" * 100)
    print("IV 期限结构（同一标的不同剩余天数的 IV）")
    print("=" * 100)
    for u in ("00700", "09988", "00981", "01810"):
        s = o[o.und == u]
        if not len(s):
            continue
        s = s.sort_values("dte")
        nm = s.und_name.iloc[0]
        # 取每个期限档的 IV 中位
        s["bucket"] = pd.cut(s.dte, [0, 30, 60, 120, 250],
                             labels=["≤30天", "31-60天", "61-120天", "121-250天"])
        gg = s.groupby("bucket", observed=True).agg(
            n=("code", "count"), iv=("iv", "median"))
        line = "  ".join(f"{b}:{r.iv:.1f}%({int(r.n)})"
                         for b, r in gg.iterrows() if r.n > 0)
        print(f"  {str(nm)[:12]:13s} {line}")

    # 期限匹配后的候选
    print()
    print("=" * 100)
    print("期限匹配后，真正便宜的 Top 12")
    print("=" * 100)
    top = o.nlargest(12, "gap_matched")
    print(f"{'代码':8s}{'标的':11s}{'类型':5s}{'K':>8s}{'剩':>4s}{'窗口':>5s}"
          f"{'IV':>7s}{'匹配RV':>8s}{'价差':>9s}{'价外':>7s}{'价':>7s}")
    for r in top.itertuples():
        print(f"{r.code:8s}{str(r.und_name)[:10]:11s}{r.typ:5s}{r.K:>8.2f}"
              f"{r.dte:>4d}{r.win:>5d}{r.iv:>6.1f}%{r.rv_match:>7.1f}%"
              f"{r.gap_matched:>+8.1f}pp{r.otm:>+6.1f}%{r.px:>7.3f}")


if __name__ == "__main__":
    main()
