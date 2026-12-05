# -*- coding: utf-8 -*-
"""全变量扫描：把手上所有变量都当作候选分层，用全量数据逐一检验。

为什么要做多重检验校正：
    26 个变量 × 2 个方向 = 52 次检验。
    在 5% 显著性水平下，纯靠运气就会有 2~3 次「显著」。
    所以必须做 Benjamini-Hochberg FDR 校正，否则会把噪声当发现。

变量清单：
    权证层面（每条观测不同，日频）
        delta 有效杠杆 out_pct 街货占比 outstanding 街货量 issue_size
        dte 剩余天数 otm 价内外 vwap 绝对价格 volume turnover
    标的 fast（日频）
        rv20 rv60 rv120 PB PE E-P mom20 mom60 r2_har
    标的 slow（半年度）
        ROE net_margin ocf_sales gross_margin yoy

方法：
    固定「认沽 + gap 前20%」为底层，
    对每个变量按中位数分成高低两组，各自算 R 与 bootstrap 置信区间，
    再用 BH 校正给出 q 值。
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20


# ---------------------------------------------------------------- 数据构造

def load_slow() -> pd.DataFrame:
    """半年度字段（PIT，+90 天）。"""
    cache = os.path.join(OUT, "slow_pit.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    rows = []
    fh = os.path.join(OUT, "fin_hist")
    for f in os.listdir(fh):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            js = json.loads(open(os.path.join(fh, f), encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(js, list):
            continue
        for r in js:
            try:
                rd = pd.Timestamp(r["rd"])
            except Exception:  # noqa: BLE001
                continue
            rows.append(dict(code=code,
                             avail=rd + pd.Timedelta(days=90),
                             bps=r.get("bps"), eps=r.get("eps"),
                             net_margin=r.get("net_margin"),
                             ocf_sales=r.get("ocf_sales"),
                             gross_margin=r.get("gross_margin"),
                             yoy=r.get("yoy")))
    d = pd.DataFrame(rows).sort_values("avail")
    d.to_pickle(cache)
    return d


def build() -> pd.DataFrame:
    cache = os.path.join(OUT, "sweep_panel.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)

    eq = pd.read_pickle(os.path.join(OUT, "panel_fix_h20.pkl"))
    eq["date"] = pd.to_datetime(eq.date)
    uv = pd.read_pickle(os.path.join(OUT, "uv_core.pkl"))
    uv["date"] = pd.to_datetime(uv.date)
    eq = eq.merge(uv[["underlying", "date", "S", "rv20", "rv60", "rv120"]],
                  on=["underlying", "date"], how="left")

    slow = load_slow().rename(columns={"code": "underlying", "avail": "date"})
    slow = slow.drop_duplicates(["underlying", "date"], keep="last")
    eq = eq.sort_values("date")
    eq = pd.merge_asof(eq, slow[["underlying", "date", "bps", "eps",
                                 "net_margin", "ocf_sales", "gross_margin",
                                 "yoy"]],
                       on="date", by="underlying", direction="backward")

    eq["pb"] = np.where(eq.bps > 0, eq.S / eq.bps, np.nan)
    eq["pe"] = np.where(eq.eps > 0, eq.S / eq.eps, np.nan)
    eq["ep"] = np.where(eq.eps.notna(), eq.eps / eq.S, np.nan)

    # ROE 用 TTM 口径需要另外算，这里用 eps/bps 近似（同报告期）
    eq["roe_simple"] = np.where(eq.bps.abs() > 0, eq.eps / eq.bps * 100, np.nan)

    # 动量
    eq = eq.sort_values(["underlying", "di"])
    eq["mom20"] = eq.groupby("underlying").S.pct_change(20) * 100
    eq["mom60"] = eq.groupby("underlying").S.pct_change(60) * 100

    # 有效杠杆：delta × S / (权证价 × 换股比率)
    eq["eff_lev"] = np.where(eq.vwap > 0,
                             eq.delta.abs() * eq.S / (eq.vwap * eq.ratio),
                             np.nan)
    # 绝对价格已在 vwap；街货占比 out_pct；成交额 turnover（对数）
    eq["log_turnover"] = np.log10(eq.turnover.clip(lower=1))

    eq.to_pickle(cache)
    return eq


# ---------------------------------------------------------------- 统计

def boot_p(a, b, n=1500, seed=41):
    """bootstrap 求 R 的分布与单边 p 值（H0: R<=1）。"""
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = np.empty(n)
    k = 0
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out[k] = sa / abs(sb)
            k += 1
    out = out[:k]
    if len(out) < 100:
        return np.nan, np.nan, np.nan, np.nan
    lo = np.percentile(out, 2.5)
    p = (out <= 1).mean()          # 单边：R 不超过 1 的概率
    return np.median(out), lo, p, len(out)


def test(s, is_call=False):
    ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
    no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
    a = ok.groupby("date").ret.mean()
    b = no.groupby("date").ret.mean()
    if len(a) < 12 or len(b) < 10 or b.mean() >= 0:
        return None
    R = a.mean() / abs(b.mean())
    med, lo, p, nb = boot_p(a, b)
    ok2 = ok.copy()
    ok2["per"] = ok2.di // H
    return dict(R=R, lo=lo, p=p, ra=a.mean(), rb=b.mean(),
                na=len(a), nb=len(b), n=len(s),
                nf=ok.underlying.nunique(),
                bets=ok2.groupby(["underlying", "per"]).ngroups)


VARS = [
    # (列名, 中文名, 层面)
    ("delta", "delta 绝对值", "权证"),
    ("eff_lev", "有效杠杆", "权证"),
    ("out_pct", "街货占比", "权证"),
    ("outstanding", "街货量", "权证"),
    ("issue_size", "发行量", "权证"),
    ("dte", "剩余天数", "权证"),
    ("otm_abs", "价内外幅度", "权证"),
    ("vwap", "绝对价格", "权证"),
    ("log_turnover", "成交额(对数)", "权证"),
    ("iv", "自算IV", "权证"),
    ("rv20", "RV20", "标的fast"),
    ("rv60", "RV60", "标的fast"),
    ("rv120", "RV120", "标的fast"),
    ("vmin", "三窗口最小波动", "标的fast"),
    ("pb", "PB", "标的fast"),
    ("pe", "PE", "标的fast"),
    ("ep", "E/P", "标的fast"),
    ("mom20", "20日动量", "标的fast"),
    ("mom60", "60日动量", "标的fast"),
    ("roe_simple", "ROE(eps/bps)", "慢"),
    ("net_margin", "净利率", "慢"),
    ("ocf_sales", "经营现金流/营收", "慢"),
    ("gross_margin", "毛利率", "慢"),
    ("yoy", "净利润增速", "慢"),
]


def main():
    d = build()
    d["otm_abs"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                            (1 - d.strike / d.S) * 100).__abs__()
    base = d[(~d.call) & (d.gap_q == 4)].copy()
    print(f"底层样本（认沽 + gap 前20%）：{len(base):,}  "
          f"{base.underlying.nunique()} 标的  {base.date.nunique()} 天")
    bt = test(base)
    print(f"基准（不额外分层）：R={bt['R']:.2f} [{bt['lo']:.2f}, ...]  "
          f"标的 {bt['nf']}  下注 {bt['bets']}")

    print()
    print("=" * 116)
    print("全变量扫描（每个变量按中位数分高低两组，取较高的一方）")
    print("=" * 116)
    print(f"  {'变量':18s}{'层面':10s}{'覆盖':>6s}{'高侧 R':>9s}{'低侧 R':>9s}"
          f"{'高侧下界':>9s}{'低侧下界':>9s}{'高侧标的':>9s}{'低侧标的':>9s}")
    rows = []
    for col, lab, layer in VARS:
        if col not in base.columns:
            continue
        v = base[col].replace([np.inf, -np.inf], np.nan)
        cov = v.notna().mean() * 100
        if cov < 30:
            print(f"  {lab:18s}{layer:10s}{cov:>5.0f}%   覆盖率不足")
            continue
        med = v.median()
        hi = base[v > med]
        lo = base[v <= med]
        rh = test(hi)
        rl = test(lo)
        hs = f"{rh['R']:>9.2f}" if rh else f"{'—':>9s}"
        ls = f"{rl['R']:>9.2f}" if rl else f"{'—':>9s}"
        hl = f"{rh['lo']:>9.2f}" if rh else f"{'—':>9s}"
        ll = f"{rl['lo']:>9.2f}" if rl else f"{'—':>9s}"
        hn = f"{rh['nf']:>9d}" if rh else f"{'—':>9s}"
        ln = f"{rl['nf']:>9d}" if rl else f"{'—':>9s}"
        print(f"  {lab:18s}{layer:10s}{cov:>5.0f}%{hs}{ls}{hl}{ll}{hn}{ln}")
        for side, r in (("高", rh), ("低", rl)):
            if r:
                rows.append(dict(var=lab, layer=layer, side=side,
                                 R=r["R"], lo=r["lo"], p=r["p"],
                                 nf=r["nf"], bets=r["bets"], n=r["n"]))

    if not rows:
        return
    T = pd.DataFrame(rows)

    # Benjamini-Hochberg
    T = T.sort_values("p").reset_index(drop=True)
    m = len(T)
    T["rank"] = np.arange(1, m + 1)
    T["q"] = (T.p * m / T["rank"]).cummin()

    print()
    print("=" * 116)
    print(f"多重检验校正（共 {m} 次检验，Benjamini-Hochberg）")
    print("=" * 116)
    print(f"  {'变量':18s}{'方向':>5s}{'R':>7s}{'下界':>7s}{'p':>8s}{'q值':>8s}"
          f"{'标的':>6s}{'下注':>6s}  判定")
    shown = T.head(16)
    for r in shown.itertuples():
        if r.q < 0.05:
            v = "✅ q<0.05 显著"
        elif r.q < 0.10:
            v = "△ q<0.10 边缘"
        else:
            v = "❌ 不显著"
        print(f"  {r.var:18s}{r.side:>5s}{r.R:>7.2f}{r.lo:>7.2f}{r.p:>8.3f}"
              f"{r.q:>8.3f}{r.nf:>6d}{r.bets:>6d}  {v}")

    print()
    print(f"  校正前 p<0.05 的有 {int((T.p < 0.05).sum())} 个")
    print(f"  校正后 q<0.05 的有 {int((T.q < 0.05).sum())} 个")
    print(f"  → 两者之差就是多重检验制造的假阳性")

    T.to_csv(os.path.join(OUT, "sweep_result.csv"), index=False,
             encoding="utf-8-sig")
    print(f"\n  完整结果已存 out/sweep_result.csv（{m} 行）")


if __name__ == "__main__":
    main()
