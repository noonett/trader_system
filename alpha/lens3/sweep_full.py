# -*- coding: utf-8 -*-
"""全量扫描 v2：补上之前遗漏的维度，且认购认沽两侧都做。

之前扫过的（sweep3）：认沽侧 24 个变量，在 gap 前20% 的底层内。
这次要补的：
    ① 认购侧同样做一遍
    ② 八个从没测过的维度：
        spread      买卖价差率 = (卖价 − 买价) / 中价 —— 真实交易成本
        days_listed 上市天数
        turn_ratio  换手率 = 成交量 / 街货量
        oi_chg      街货量的 20 日变化率
        n_issuer    同一标的有几个发行人（竞争程度）
        n_warrant   同一标的同方向有几张权证（选择丰富度）
        iv_ts       期限结构：短到期 IV 中位 − 长到期 IV 中位
        iv_vs_rv    自算 IV 相对标的波动的溢价（与 gap 反向，做对照）
    ③ 两侧各 32 个变量 = 64 次检验，BH 校正

评分：IC（排序）+ Δ（高低差）两个互补统计量，两项都过才算有效。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT
H = 20


def build() -> pd.DataFrame:
    cache = os.path.join(OUT, "sweep_full.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)

    p = dwcore.build_panel()
    d = dwcore.prepare(p)
    d = d[d.iv.notna() & d.vwap.notna() & (d.vwap >= dwcore.MIN_PRICE)
          & (d.volume >= dwcore.MIN_VOLUME)].copy()
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)

    # ---- 新增维度
    # 买卖价差率：港交所有 buy_px / sell_px（卖价是负数，取绝对值）
    mid = (d.buy_px.abs() + d.sell_px.abs()) / 2
    d["spread"] = np.where(mid > 0,
                           (d.sell_px.abs() - d.buy_px.abs()) / mid * 100,
                           np.nan)
    d["days_listed"] = (
        d.date - pd.to_datetime(d.list_date, errors="coerce")).dt.days
    d["turn_ratio"] = np.where(d.outstanding > 0,
                               d.volume / d.outstanding, np.nan)

    # 标的层面的竞争度
    comp = d.groupby(["underlying", "date"], observed=True).agg(
        n_issuer=("issuer", "nunique"),
        n_call_w=("call", lambda s: int(s.sum())),
    ).reset_index()
    # 同方向张数
    cw = (d[d.call].groupby(["underlying", "date"], observed=True)
          .size().rename("n_war_call").reset_index())
    pw = (d[~d.call].groupby(["underlying", "date"], observed=True)
          .size().rename("n_war_put").reset_index())
    comp = comp.merge(cw, on=["underlying", "date"], how="left")
    comp = comp.merge(pw, on=["underlying", "date"], how="left")
    comp["n_warrant"] = np.where(comp.n_call_w > 0,
                                 comp.n_war_call, comp.n_war_put)
    d = d.merge(comp, on=["underlying", "date"], how="left")

    # 期限结构：同一标的当日，短到期（<=90天）IV 中位 − 长到期（>=180天）IV 中位
    d["_ivs"] = np.where(d.dte <= 90, d.iv, np.nan)
    d["_ivl"] = np.where(d.dte >= 180, d.iv, np.nan)
    ts = d.groupby(["underlying", "date"], observed=True).agg(
        iv_short=("_ivs", "median"), iv_long=("_ivl", "median")).reset_index()
    ts["iv_ts"] = ts.iv_short - ts.iv_long
    d = d.merge(ts[["underlying", "date", "iv_ts"]],
                on=["underlying", "date"], how="left")
    d["iv_vs_rv"] = d.iv - d.vmin

    # 街货量变化率
    d = d.sort_values(["code", "date"])
    d["oi_chg"] = (d.groupby("code").outstanding.pct_change(H)
                   .replace([np.inf, -np.inf], np.nan) * 100)

    # ---- PIT 财务
    slow = dwcore.build_fin_panel()
    slow = slow.rename(columns={"code": "underlying", "avail": "date"})
    slow = slow.sort_values("date").drop_duplicates(["underlying", "date"],
                                                    keep="last")
    d = d.sort_values("date")
    d = pd.merge_asof(d, slow[["underlying", "date", "eps_ttm", "bps"]],
                      on="date", by="underlying", direction="backward")
    fin = os.path.join(OUT, "slow_pit.pkl")
    if not os.path.exists(fin):
        from .sweep import load_slow
        load_slow()
    sl = pd.read_pickle(fin).rename(
        columns={"code": "underlying", "avail": "date"})
    sl = sl.sort_values("date").drop_duplicates(["underlying", "date"],
                                                keep="last")
    d = pd.merge_asof(d, sl[["underlying", "date", "net_margin", "ocf_sales",
                             "gross_margin", "yoy"]],
                      on="date", by="underlying", direction="backward")

    d["pb"] = np.where(d.bps > 0, d.S / d.bps, np.nan)
    d["pe"] = np.where(d.eps_ttm > 0, d.S / d.eps_ttm, np.nan)
    d["ep"] = np.where(d.eps_ttm.notna(), d.eps_ttm / d.S, np.nan)
    d["roe_simple"] = np.where(d.bps.abs() > 0, d.eps_ttm / d.bps * 100, np.nan)
    d["eff_lev"] = np.where(d.vwap > 0,
                            d.d_bs.abs() * d.S / (d.vwap * d.ratio), np.nan)
    d["log_turnover"] = np.log10(d.turnover.clip(lower=1))
    d = d.sort_values(["underlying", "date"])
    d["mom20"] = d.groupby("underlying").S.pct_change(20) * 100
    d["mom60"] = d.groupby("underlying").S.pct_change(60) * 100

    # ---- 宇宙与收益
    d = d[d.d_bs.abs().between(0.15, 0.85) & (d.dte >= 25)
          & d.otm.abs().le(40)].copy()
    d["ret"] = dwcore.forward_return(d, H)
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    uv = d.groupby(["underlying", "di"]).S.first().reset_index()
    fx = []
    for u, g in uv.groupby("underlying"):
        s = g.set_index("di").S.reindex(range(len(cal)))
        f = s.shift(-H) / s - 1
        fx.append(pd.DataFrame({"underlying": u, "di": f.index,
                                "und_fwd": f.values}))
    d = d.merge(pd.concat(fx, ignore_index=True), on=["underlying", "di"],
                how="left").dropna(subset=["ret", "und_fwd", "gap"])
    d["gap_q"] = d.groupby(["date", "call"])["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d = d[d.gap_q.notna()].copy()
    d.to_pickle(cache)
    return d


VARS = [
    ("d_bs", "BS delta", "权证"), ("eff_lev", "有效杠杆", "权证"),
    ("out_pct", "街货占比", "权证"), ("outstanding", "街货量", "权证"),
    ("issue_size", "发行量", "权证"), ("dte", "剩余天数", "权证"),
    ("otm_abs", "价内外幅度", "权证"), ("vwap", "绝对价格", "权证"),
    ("log_turnover", "成交额对数", "权证"), ("iv", "自算IV", "权证"),
    ("spread", "买卖价差率", "新增"), ("days_listed", "上市天数", "新增"),
    ("turn_ratio", "换手率", "新增"), ("oi_chg", "街货量变化", "新增"),
    ("n_issuer", "发行人数", "新增"), ("n_warrant", "同向权证数", "新增"),
    ("iv_ts", "IV期限结构", "新增"), ("iv_vs_rv", "IV−RV", "新增"),
    ("rv20", "RV20", "标的fast"), ("rv60", "RV60", "标的fast"),
    ("rv120", "RV120", "标的fast"), ("vmin", "三窗口最小", "标的fast"),
    ("pb", "PB", "标的fast"), ("pe", "PE", "标的fast"),
    ("ep", "E/P", "标的fast"), ("mom20", "20日动量", "标的fast"),
    ("mom60", "60日动量", "标的fast"),
    ("roe_simple", "ROE", "慢"), ("net_margin", "净利率", "慢"),
    ("ocf_sales", "现金流/营收", "慢"), ("gross_margin", "毛利率", "慢"),
    ("yoy", "净利润增速", "慢"),
]


def day_ret(sub):
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def ic_by_day(sub, col, minn=20):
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


def contrast(sub, col, n=800, seed=149):
    v = sub[col].replace([np.inf, -np.inf], np.nan)
    med = v.median()
    if not np.isfinite(med):
        return None
    hi, lo = day_ret(sub[v > med]), day_ret(sub[v <= med])
    if len(hi) < 20 or len(lo) < 20:
        return None
    delta = hi.mean() - lo.mean()
    rng = np.random.default_rng(seed)
    ia, ib = hi.values, lo.values
    o = np.array([ia[rng.integers(0, len(ia), len(ia))].mean()
                  - ib[rng.integers(0, len(ib), len(ib))].mean()
                  for _ in range(n)])
    p = (o <= 0).mean() if delta > 0 else (o >= 0).mean()
    return dict(delta=delta, lo=np.percentile(o, 2.5),
                hi=np.percentile(o, 97.5), p=p)


def bh(T, pcol="p"):
    T = T.sort_values(pcol)
    m = len(T)
    q = T[pcol].values * m / np.arange(1, m + 1)
    q = np.minimum.accumulate(q[::-1])[::-1]
    out = pd.Series(np.nan, index=T.index)
    out.loc[T.index] = np.clip(q, 0, 1)
    return out


def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def scan(d, is_call, label):
    s = d[(d.call == is_call) & (d.gap_q == 4)].copy()
    s["otm_abs"] = s.otm.abs()
    print(f"\n{'=' * 100}")
    print(f"{label}   底层 {len(s):,} 条   {s.underlying.nunique()} 标的")
    print("=" * 100)
    rows = []
    for col, lab, layer in VARS:
        if col not in s.columns:
            continue
        cov = s[col].replace([np.inf, -np.inf], np.nan).notna().mean() * 100
        if cov < 30:
            continue
        r = ic_by_day(s, col)
        c = contrast(s, col)
        if not r or not c:
            continue
        rows.append(dict(var=lab, layer=layer, ic=r[0], t=r[1], nd=r[2],
                         delta=c["delta"], dlo=c["lo"], dhi=c["hi"],
                         dp=c["p"], p=2 * (1 - _ncdf(abs(r[1])))))
    T = pd.DataFrame(rows)
    if not len(T):
        return None
    T["q_ic"] = bh(T, "p")
    T["q_d"] = bh(T, "dp")
    T["ic_ok"] = (T.q_ic < 0.05) & (T.t.abs() > 2.5)
    T["d_ok"] = T.q_d < 0.05
    T["both"] = T.ic_ok & T.d_ok
    print(f"  {'变量':14s}{'层面':9s}{'IC':>8s}{'t':>7s}{'q_ic':>7s}"
          f"{'Δ':>9s}{'q_Δ':>7s}  判定")
    for r in T.sort_values("t", key=abs, ascending=False).itertuples():
        v = "✅ 两项都过" if r.both else ("△ IC" if r.ic_ok else
                                          ("△ Δ" if r.d_ok else ""))
        print(f"  {r.var:14s}{r.layer:9s}{r.ic:>+8.3f}{r.t:>+7.2f}"
              f"{r.q_ic:>7.3f}{r.delta*100:>+8.1f}%{r.q_d:>7.3f}  {v}")
    print(f"\n  IC 通过 {int(T.ic_ok.sum())}/{len(T)}   "
          f"Δ 通过 {int(T.d_ok.sum())}/{len(T)}   "
          f"两项都过 {int(T.both.sum())}/{len(T)}")
    T["side"] = label
    return T


def main():
    d = build()
    print(f"面板 {len(d):,} 条   {d.underlying.nunique()} 标的   "
          f"{d.date.nunique()} 天")
    print(f"  认购 {len(d[d.call]):,}   认沽 {len(d[~d.call]):,}")
    print("\n新增维度的覆盖率：")
    for c, lab in (("spread", "买卖价差率"), ("days_listed", "上市天数"),
                   ("turn_ratio", "换手率"), ("oi_chg", "街货量变化"),
                   ("n_issuer", "发行人数"), ("iv_ts", "IV期限结构"),
                   ("iv_vs_rv", "IV−RV")):
        print(f"  {lab:12s} {d[c].replace([np.inf,-np.inf],np.nan).notna().mean()*100:5.1f}%")

    Tp = scan(d, False, "认沽")
    Tc = scan(d, True, "认购")

    print()
    print("=" * 100)
    print("汇总：两侧两项都通过的")
    print("=" * 100)
    for T in (Tp, Tc):
        if T is None:
            continue
        b = T[T.both].sort_values("t", key=abs, ascending=False)
        print(f"\n  【{T.side.iloc[0]}】{len(b)} 个：")
        if not len(b):
            print("    【无】")
        for r in b.itertuples():
            print(f"    {r.var:14s} IC={r.ic:+.3f}(t={r.t:+.2f})  "
                  f"Δ={r.delta*100:+.1f}%")

    if Tp is not None:
        Tp.to_csv(os.path.join(OUT, "sweep_full_put.csv"), index=False,
                  encoding="utf-8-sig")
    if Tc is not None:
        Tc.to_csv(os.path.join(OUT, "sweep_full_call.csv"), index=False,
                  encoding="utf-8-sig")
    print("\n  完整结果已存 sweep_full_put.csv / sweep_full_call.csv")


if __name__ == "__main__":
    main()
