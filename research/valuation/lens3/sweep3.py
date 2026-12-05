# -*- coding: utf-8 -*-
"""修正版全变量扫描：零假设改成「高侧 == 低侧」。

上一版的致命错误：
    我把零假设设成 H0: R <= 1（该子集没有优势）。
    但基准（认沽 + gap 前20%）本身 R 已经 1.35，
    所以任何子集只要不比基准差太多，p 值都接近 0。
    结果 48 次检验全部「显著」——这在统计上不可能，
    说明测的不是「变量有没有信息」，而是「基准有没有效」。

正确的问法：
    给定底层已经选了「认沽 + gap 前20%」，
    变量 V 能不能把其中更好的和更差的分开？

两个互补统计量：
    ① IC：逐日横截面秩相关（V 的秩 vs 前向收益的秩），
       t = mean(IC)/(std/sqrt(天数))。这是排序能力。
    ② 高 vs 低 的收益差 Δ = ret(高) − ret(低)，
       bootstrap 求 Δ 的 95% 区间。这是区分能力。

多重检验：48 次，仍做 BH 校正。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20

VARS = [
    ("delta", "delta", "权证"), ("eff_lev", "有效杠杆", "权证"),
    ("out_pct", "街货占比", "权证"), ("outstanding", "街货量", "权证"),
    ("issue_size", "发行量", "权证"), ("dte", "剩余天数", "权证"),
    ("otm_abs", "价内外幅度", "权证"), ("vwap", "绝对价格", "权证"),
    ("log_turnover", "成交额对数", "权证"), ("iv", "自算IV", "权证"),
    ("rv20", "RV20", "标的fast"), ("rv60", "RV60", "标的fast"),
    ("rv120", "RV120", "标的fast"), ("vmin", "三窗口最小", "标的fast"),
    ("pb", "PB", "标的fast"), ("pe", "PE", "标的fast"),
    ("ep", "E/P", "标的fast"), ("mom20", "20日动量", "标的fast"),
    ("mom60", "60日动量", "标的fast"),
    ("roe_simple", "ROE", "慢"), ("net_margin", "净利率", "慢"),
    ("ocf_sales", "现金流/营收", "慢"), ("gross_margin", "毛利率", "慢"),
    ("yoy", "净利润增速", "慢"),
]


def ic_by_day(sub: pd.DataFrame, col: str, minn: int = 20):
    """逐日横截面秩相关。"""
    ics = []
    for _, g in sub.groupby("date"):
        v = g[col].replace([np.inf, -np.inf], np.nan)
        ok = v.notna() & g.ret.notna()
        if ok.sum() < minn:
            continue
        x = pd.Series(v[ok]).rank().values
        y = pd.Series(g.ret[ok]).rank().values
        if x.std() == 0 or y.std() == 0:
            continue
        ics.append(np.corrcoef(x, y)[0, 1])
    s = pd.Series(ics)
    if len(s) < 20:
        return None
    t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
    return s.mean(), t, len(s)


def day_ret(sub):
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def contrast(sub: pd.DataFrame, col: str, n=1200, seed=61):
    """高 vs 低 的收益差 Δ 及其 bootstrap 区间。"""
    v = sub[col].replace([np.inf, -np.inf], np.nan)
    med = v.median()
    hi = day_ret(sub[v > med])
    lo = day_ret(sub[v <= med])
    if len(hi) < 20 or len(lo) < 20:
        return None
    delta = hi.mean() - lo.mean()
    rng = np.random.default_rng(seed)
    ia, ib = hi.values, lo.values
    out = []
    for _ in range(n):
        out.append(ia[rng.integers(0, len(ia), len(ia))].mean()
                   - ib[rng.integers(0, len(ib), len(ib))].mean())
    o = np.array(out)
    p = (o <= 0).mean() if delta > 0 else (o >= 0).mean()
    return dict(delta=delta, lo=np.percentile(o, 2.5),
                hi=np.percentile(o, 97.5), p=p,
                nhi=len(hi), nlo=len(lo))


def bh(T: pd.DataFrame, pcol: str = "p") -> pd.Series:
    T = T.sort_values(pcol)
    m = len(T)
    q = (T[pcol].values * m / np.arange(1, m + 1))
    q = np.minimum.accumulate(q[::-1])[::-1]
    out = pd.Series(np.nan, index=T.index)
    out.loc[T.index] = np.clip(q, 0, 1)
    return out


def main():
    d = pd.read_pickle(os.path.join(OUT, "sweep_warrant.pkl"))
    d["otm_abs"] = d.otm_abs.abs()
    base = d[(~d.call) & (d.gap_q == 4)].copy()
    print(f"底层：认沽 + gap 前20%   {len(base):,} 条  "
          f"{base.underlying.nunique()} 标的  {base.date.nunique()} 天")
    a = day_ret(base[base.und_fwd <= 0])
    b = day_ret(base[base.und_fwd > 0])
    print(f"基准 R = {a.mean()/abs(b.mean()):.2f}  "
          f"方向对 {a.mean()*100:+.1f}%  方向错 {b.mean()*100:+.1f}%")

    print()
    print("=" * 116)
    print("① 逐日横截面 IC：变量在底层内部能否排序")
    print("=" * 116)
    print(f"  {'变量':16s}{'层面':10s}{'覆盖':>6s}{'IC':>9s}{'t':>8s}{'天数':>6s}"
          f"  判定")
    rows = []
    for col, lab, layer in VARS:
        if col not in base.columns:
            continue
        cov = base[col].replace([np.inf, -np.inf], np.nan).notna().mean() * 100
        if cov < 30:
            continue
        r = ic_by_day(base, col)
        if not r:
            print(f"  {lab:16s}{layer:10s}{cov:>5.0f}%   天数不足")
            continue
        ic, t, nd = r
        mark = "✅" if abs(t) > 2.5 else ("△" if abs(t) > 1.96 else "")
        print(f"  {lab:16s}{layer:10s}{cov:>5.0f}%{ic:>+9.3f}{t:>+8.2f}{nd:>6d}"
              f"  {mark}")
        rows.append(dict(var=lab, layer=layer, ic=ic, t=t, nd=nd,
                         p=2 * (1 - _ncdf(abs(t)))))

    T1 = pd.DataFrame(rows)
    if len(T1):
        T1["q"] = bh(T1)
        print()
        print("  经 BH 校正后 |t|>2.5 且 q<0.05 的：")
        sig = T1[(T1.q < 0.05) & (T1.t.abs() > 2.5)].sort_values(
            "t", key=abs, ascending=False)
        if not len(sig):
            print("    【无】")
        for r in sig.itertuples():
            print(f"    {r.var:16s} IC={r.ic:+.3f}  t={r.t:+.2f}  "
                  f"q={r.q:.4f}  {r.layer}")
        print(f"\n  校正前 |t|>1.96：{int((T1.t.abs()>1.96).sum())} 个    "
              f"校正后 q<0.05：{int((T1.q<0.05).sum())} 个")

    print()
    print("=" * 116)
    print("② 高 vs 低 的收益差 Δ（标的等权）")
    print("=" * 116)
    print(f"  {'变量':16s}{'层面':10s}{'Δ':>9s}{'95%区间':>20s}{'p':>8s}"
          f"{'高侧天数':>9s}{'低侧天数':>9s}")
    rows2 = []
    for col, lab, layer in VARS:
        if col not in base.columns:
            continue
        cov = base[col].replace([np.inf, -np.inf], np.nan).notna().mean() * 100
        if cov < 30:
            continue
        r = contrast(base, col)
        if not r:
            continue
        mark = "✅" if (r["lo"] > 0 or r["hi"] < 0) else ""
        print(f"  {lab:16s}{layer:10s}{r['delta']*100:>+8.1f}%"
              f"  [{r['lo']*100:>+6.1f}%, {r['hi']*100:>+6.1f}%]"
              f"{r['p']:>8.3f}{r['nhi']:>9d}{r['nlo']:>9d}  {mark}")
        rows2.append(dict(var=lab, layer=layer, delta=r["delta"],
                          lo=r["lo"], hi=r["hi"], p=r["p"]))

    T2 = pd.DataFrame(rows2)
    if len(T2):
        T2["q"] = bh(T2)
        print()
        print("  经 BH 校正后 q<0.05 的：")
        sig2 = T2[T2.q < 0.05].sort_values("delta", key=abs, ascending=False)
        if not len(sig2):
            print("    【无】")
        for r in sig2.itertuples():
            print(f"    {r.var:16s} Δ={r.delta*100:+6.1f}%  "
                  f"[{r.lo*100:+.1f}, {r.hi*100:+.1f}]  q={r.q:.4f}")
        print(f"\n  校正前区间不含 0："
              f"{int(((T2.lo>0)|(T2.hi<0)).sum())} 个    "
              f"校正后 q<0.05：{int((T2.q<0.05).sum())} 个")

        T2.to_csv(os.path.join(OUT, "sweep_contrast.csv"), index=False,
                  encoding="utf-8-sig")
    if len(T1):
        T1.to_csv(os.path.join(OUT, "sweep_ic.csv"), index=False,
                  encoding="utf-8-sig")

    print()
    print("=" * 116)
    print("结论")
    print("=" * 116)
    n1 = int((T1.q < 0.05).sum()) if len(T1) else 0
    n2 = int((T2.q < 0.05).sum()) if len(T2) else 0
    print(f"  IC 检验通过（q<0.05）：{n1} / {len(T1)}")
    print(f"  高低差检验通过（q<0.05）：{n2} / {len(T2)}")
    print("  两项都通过的才值得作为分层条件：")
    if len(T1) and len(T2):
        both = set(T1[T1.q < 0.05].var) & set(T2[T2.q < 0.05].var)
        if both:
            for v in both:
                r1 = T1[T1.var == v].iloc[0]
                r2 = T2[T2.var == v].iloc[0]
                print(f"    {v:16s} IC={r1.ic:+.3f}(t={r1.t:+.2f})  "
                      f"Δ={r2.delta*100:+.1f}%")
        else:
            print("    【无】")


def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


if __name__ == "__main__":
    main()
