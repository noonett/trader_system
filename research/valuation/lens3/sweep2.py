# -*- coding: utf-8 -*-
"""全变量扫描（权证级面板版）。

上一版失败原因：panel_fix_h20.pkl 是聚合后的单元格，
丢了 vwap/delta/out_pct 等权证层字段。本版从原始面板重建。

权重处理：
    选券在权证级做，但收益按 (日期, 标的) 先取均值、再按日期取均值，
    实现标的等权——避免一家发行 27 张权证的标的支配结果。

多重检验校正：
    24 个变量 × 2 方向 = 48 次检验，必须做 Benjamini-Hochberg，
    否则 5% 水平下纯靠运气就会有 2~3 个「显著」。
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT
H = 20


def load_slow() -> pd.DataFrame:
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
            rows.append(dict(code=code, avail=rd + pd.Timedelta(days=90),
                             bps=r.get("bps"), eps=r.get("eps"),
                             net_margin=r.get("net_margin"),
                             ocf_sales=r.get("ocf_sales"),
                             gross_margin=r.get("gross_margin"),
                             yoy=r.get("yoy")))
    d = pd.DataFrame(rows).sort_values("avail")
    d.to_pickle(cache)
    return d


def build() -> pd.DataFrame:
    cache = os.path.join(OUT, "sweep_warrant.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)

    p = dwcore.build_panel()
    d = dwcore.prepare(p)
    d = d[d.iv.notna() & d.vwap.notna() & (d.vwap >= dwcore.MIN_PRICE)
          & d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)
          & (d.volume >= dwcore.MIN_VOLUME)].copy()
    d["otm_abs"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                            (1 - d.strike / d.S) * 100)
    d = d[d.otm_abs.abs() <= 40].copy()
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
                how="left")

    slow = load_slow().rename(columns={"code": "underlying", "avail": "date"})
    slow = slow.drop_duplicates(["underlying", "date"], keep="last")
    d = d.sort_values("date")
    d = pd.merge_asof(d, slow[["underlying", "date", "bps", "eps",
                               "net_margin", "ocf_sales", "gross_margin",
                               "yoy"]],
                      on="date", by="underlying", direction="backward")

    d["pb"] = np.where(d.bps > 0, d.S / d.bps, np.nan)
    d["pe"] = np.where(d.eps > 0, d.S / d.eps, np.nan)
    d["ep"] = np.where(d.eps.notna(), d.eps / d.S, np.nan)
    d["roe_simple"] = np.where(d.bps.abs() > 0, d.eps / d.bps * 100, np.nan)
    d["eff_lev"] = np.where(d.vwap > 0,
                            d.delta.abs() * d.S / (d.vwap * d.ratio), np.nan)
    d["log_turnover"] = np.log10(d.turnover.clip(lower=1))

    d = d.sort_values(["underlying", "di"])
    d["mom20"] = d.groupby("underlying").S.pct_change(20) * 100
    d["mom60"] = d.groupby("underlying").S.pct_change(60) * 100

    d = d.dropna(subset=["ret", "und_fwd", "gap"])
    d["gap_q"] = d.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d = d[d.gap_q.notna()].copy()
    d.to_pickle(cache)
    return d


def day_ret(sub: pd.DataFrame) -> pd.Series:
    """标的等权的逐日收益。"""
    if not len(sub):
        return pd.Series(dtype=float)
    return (sub.groupby(["date", "underlying"]).ret.mean()
            .groupby("date").mean())


def boot_p(a, b, n=1200, seed=53):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    if len(out) < 100:
        return np.nan, np.nan, np.nan
    o = np.array(out)
    return np.median(o), np.percentile(o, 2.5), (o <= 1).mean()


def test(s):
    ok = s[s.und_fwd <= 0]
    no = s[s.und_fwd > 0]
    a, b = day_ret(ok), day_ret(no)
    if len(a) < 12 or len(b) < 10 or b.mean() >= 0:
        return None
    R = a.mean() / abs(b.mean())
    med, lo, p = boot_p(a, b)
    ok2 = ok.copy()
    ok2["per"] = ok2.di // H
    return dict(R=R, lo=lo, p=p, ra=a.mean(), rb=b.mean(),
                na=len(a), nb=len(b), nrow=len(s),
                nf=ok.underlying.nunique(),
                bets=ok2.groupby(["underlying", "per"]).ngroups)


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


def main():
    d = build()
    d["otm_abs"] = d.otm_abs.abs()
    base = d[(~d.call) & (d.gap_q == 4)].copy()
    print(f"认沽 + gap 前20%：{len(base):,} 条  标的 {base.underlying.nunique()}"
          f"  {base.date.nunique()} 天")
    bt = test(base)
    print(f"基准：R={bt['R']:.2f} [{bt['lo']:.2f}, ...]  标的 {bt['nf']}  "
          f"下注 {bt['bets']}")

    print()
    print("=" * 112)
    print(f"{'变量':16s}{'层面':10s}{'覆盖':>6s}{'高侧R':>8s}{'低侧R':>8s}"
          f"{'高侧p':>8s}{'低侧p':>8s}{'高侧标的':>9s}{'低侧标的':>9s}")
    print("=" * 112)
    rows = []
    for col, lab, layer in VARS:
        if col not in base.columns:
            continue
        v = base[col].replace([np.inf, -np.inf], np.nan)
        cov = v.notna().mean() * 100
        if cov < 30:
            print(f"{lab:16s}{layer:10s}{cov:>5.0f}%   覆盖不足")
            continue
        med = v.median()
        rh = test(base[v > med])
        rl = test(base[v <= med])
        f = lambda r, k: (f"{r[k]:>8.2f}" if r else f"{'—':>8s}")
        fn = lambda r: (f"{r['nf']:>9d}" if r else f"{'—':>9s}")
        print(f"{lab:16s}{layer:10s}{cov:>5.0f}%{f(rh,'R')}{f(rl,'R')}"
              f"{f(rh,'p')}{f(rl,'p')}{fn(rh)}{fn(rl)}")
        for side, r in (("高", rh), ("低", rl)):
            if r:
                rows.append(dict(var=lab, layer=layer, side=side,
                                 R=r["R"], lo=r["lo"], p=r["p"],
                                 nf=r["nf"], bets=r["bets"]))

    if not rows:
        return
    T = pd.DataFrame(rows).sort_values("p").reset_index(drop=True)
    m = len(T)
    T["q"] = (T.p * m / np.arange(1, m + 1)).cummin()

    print()
    print("=" * 112)
    print(f"Benjamini-Hochberg 校正（{m} 次检验）")
    print("=" * 112)
    print(f"{'变量':16s}{'方向':>4s}{'R':>7s}{'下界':>7s}{'p':>8s}{'q':>8s}"
          f"{'标的':>6s}{'下注':>6s}  判定")
    for r in T.head(14).itertuples():
        verdict = ("✅ 显著" if r.q < 0.05 else
                   "△ 边缘" if r.q < 0.10 else "❌ 不显著")
        print(f"{r.var:16s}{r.side:>4s}{r.R:>7.2f}{r.lo:>7.2f}{r.p:>8.3f}"
              f"{r.q:>8.3f}{r.nf:>6d}{r.bets:>6d}  {verdict}")

    print()
    n_raw = int((T.p < 0.05).sum())
    n_adj = int((T.q < 0.05).sum())
    print(f"  校正前 p<0.05：{n_raw} 个")
    print(f"  校正后 q<0.05：{n_adj} 个")
    print(f"  假阳性：{n_raw - n_adj} 个（纯靠运气应约 {0.05*m:.1f} 个）")

    T.to_csv(os.path.join(OUT, "sweep_result.csv"), index=False,
             encoding="utf-8-sig")
    print(f"\n  完整结果 out/sweep_result.csv（{m} 行）")


if __name__ == "__main__":
    main()
