# -*- coding: utf-8 -*-
"""快数据 vs 慢数据：哪个基本面变量能与 gap 同频。

框架（使用者提出）：
    跟随 gap 的变量必须是「快数据」。
    gap 每天变（VWAP、IV、RV 都是日频），
    所以配套的基本面变量也必须日频，否则两者不同步。

数据分级：
    快（日频）：PB（股价/净资产）、PE（股价/盈利）、E/P（盈利/股价）、PS（股价/营收）
    慢（半年）：ROE、净利率、经营现金流、毛利率

三个候选快变量的差别在「分母」：
    PB 的分母 BPS 稳定 → 序列平滑
    PE 的分母 EPS 会趋零 → 爆炸，亏损时无定义
    E/P 的分母是股价，分子是 EPS → 亏损时是负数，不会爆炸

本脚本：
    ① 覆盖率与自身波动性（衡量「快」的质量）
    ② 三者作为阈值层的盈亏比
    ③ PB × E/P 二维，检验是否互相增量
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20


def prep() -> pd.DataFrame:
    eq = pd.read_pickle(os.path.join(OUT, "panel_fix_h20.pkl"))
    eq["date"] = pd.to_datetime(eq.date)
    uv = pd.read_pickle(os.path.join(OUT, "uv_core.pkl"))
    uv["date"] = pd.to_datetime(uv.date)
    eq = eq.merge(uv[["underlying", "date", "S"]], on=["underlying", "date"],
                  how="left")
    fin = pd.read_pickle(os.path.join(OUT, "fin_ttm.pkl"))
    fin = fin.rename(columns={"code": "underlying", "avail": "date"})
    fin = fin.sort_values("date").drop_duplicates(["underlying", "date"],
                                                  keep="last")
    eq = eq.sort_values("date")
    eq = pd.merge_asof(eq, fin[["underlying", "date", "eps_ttm", "bps"]],
                       on="date", by="underlying", direction="backward")
    eq["pb"] = eq.S / eq.bps
    eq["pe"] = np.where(eq.eps_ttm > 0, eq.S / eq.eps_ttm, np.nan)
    eq["ep"] = np.where(eq.eps_ttm.notna() & eq.bps.notna(),
                        eq.eps_ttm / eq.S, np.nan)   # 盈利收益率
    return eq


def boot(a, b, n=1500, seed=13):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def rule(s, is_call=False):
    ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
    no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
    a = ok.groupby("date").ret.mean()
    b = no.groupby("date").ret.mean()
    if len(a) < 10 or len(b) < 8 or b.mean() >= 0:
        return None
    R = a.mean() / abs(b.mean())
    bs = boot(a, b)
    lo = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
    ok2 = ok.copy()
    ok2["per"] = ok2.di // H
    return dict(R=R, lo=lo, ra=a.mean(), rb=b.mean(), n=len(s),
                nf=ok.underlying.nunique(),
                bets=ok2.groupby(["underlying", "per"]).ngroups)


def main():
    d = prep()
    print("=" * 100)
    print("一、快变量的覆盖率与自身波动性")
    print("=" * 100)
    print(f"  {'变量':10s}{'覆盖率':>9s}{'中位':>9s}{'20日内变化中位':>15s}"
          f"{'极端值占比':>12s}")
    for col, lab, ext in (("pb", "PB", lambda x: (x > 30).mean()),
                          ("pe", "PE", lambda x: (x > 100).mean()),
                          ("ep", "E/P", lambda x: x.abs().gt(0.5).mean())):
        s = d[col].dropna()
        cov = len(s) / len(d) * 100
        # 同一标的 20 日后的相对变化
        t = d[["underlying", "date", "di", col]].dropna().sort_values(
            ["underlying", "di"])
        t["prev"] = t.groupby("underlying")[col].shift(H)
        chg = ((t[col] - t.prev) / t.prev.abs().replace(0, np.nan)).abs()
        print(f"  {lab:10s}{cov:>8.0f}%{s.median():>9.2f}"
              f"{chg.median()*100:>14.1f}%{ext(s)*100:>11.1f}%")

    print()
    print("=" * 100)
    print("二、三个变量作为阈值层（认沽 + gap 前20%）")
    print("=" * 100)
    print(f"  {'变量':16s}{'R':>6s}{'2.5%':>7s}{'97.5%':>8s}{'门槛':>7s}"
          f"{'标的':>5s}{'下注':>6s}{'样本':>7s}")
    puts = d[(~d.call) & (d.gap_q == 4)]
    cands = [
        ("PB >= 2.0", puts[puts.pb >= 2.0]),
        ("PB >= 2.5", puts[puts.pb >= 2.5]),
        ("PB >= 3.0", puts[puts.pb >= 3.0]),
        ("PE >= 20", puts[puts.pe >= 20]),
        ("PE >= 30", puts[puts.pe >= 30]),
        ("E/P <= 0.05", puts[puts.ep <= 0.05]),      # 即 PE>=20
        ("E/P <= 0.03", puts[puts.ep <= 0.03]),
        ("E/P < 0（亏损）", puts[puts.ep < 0]),
    ]
    keep = {}
    for nm, s in cands:
        r = rule(s)
        if not r:
            print(f"  {nm:16s} 样本不足或方向错为正")
            continue
        keep[nm] = r
        hi = np.percentile(boot(s[s.und_fwd <= 0].groupby("date").ret.mean(),
                                s[s.und_fwd > 0].groupby("date").ret.mean(), 800),
                           97.5)
        mark = "✅" if r["lo"] > 1 else "  "
        print(f"  {nm:16s}{r['R']:>6.2f}{r['lo']:>7.2f}{hi:>8.2f}"
              f"{100/(1+r['R']):>6.1f}%{r['nf']:>5d}{r['bets']:>6d}"
              f"{r['n']:>7d} {mark}")

    print()
    print("=" * 100)
    print("三、PB × E/P 二维（是否互相增量）")
    print("=" * 100)
    q = puts.dropna(subset=["pb", "ep"]).copy()
    q = q[q.pb.between(0.1, 50)]
    q["pbb"] = pd.cut(q.pb, [0.1, 2.5, 1e9], labels=["PB<2.5", "PB≥2.5"])
    q["epb"] = pd.cut(q.ep, [-1e9, 0, 0.03, 1e9],
                      labels=["亏损", "高估值(>33x)", "低估值(≤33x)"])
    print(f"  {'':22s}" + "".join(f"{str(c):>16s}" for c in q.epb.cat.categories))
    for bb in q.pbb.cat.categories:
        line = f"  {str(bb):22s}"
        for ee in q.epb.cat.categories:
            s = q[(q.pbb == bb) & (q.epb == ee)]
            r = rule(s)
            if r:
                line += f"{r['R']:>6.2f}({r['nf']:>2d}标){'  ' if r['lo']>1 else '  '}"
            else:
                line += f"{'—':>16s}"
        print(line)
    print()
    print("  括号内为该格的独立标的数。标的 < 6 的格子不可信。")

    print()
    print("=" * 100)
    print("四、结论判据")
    print("=" * 100)
    print("  ① 覆盖率：PB 应接近 100%，PE 因亏损缺失，E/P 应接近 PB。")
    print("  ② 自身波动性：分母越不稳，20 日内变化越大，越不适合做稳定分层。")
    print("  ③ R 的区间：下界 >1 才算显著。")
    print("  ④ 二维：若 PB≥2.5 那一行里，E/P 三档的 R 差异明显，说明 E/P 有增量。")


if __name__ == "__main__":
    main()
