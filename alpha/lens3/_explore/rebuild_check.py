# -*- coding: utf-8 -*-
"""用修复后的 ROE 重建面板并重算盈亏比。

修复内容（check_freq 查出）：
    dwcore.build_roe_panel 原来假设财年在 12 月结束。
    实测 2,216 只里约 349 只（15.8%）不是——例如 3 月财年的公司
    （报告月份 3、9），3 月才是年报、9 月是中报。
    对这些公司，原公式把年报当成了累计中报，ROE 完全错。
    修复：先识别每只股票的财年结束月（报告最密集的月），再套 TTM 公式。

本脚本输出：
    ① 修复前后 ROE 分布的变化
    ② 各 ROE 区间涉及多少独立标的（这是样本量的真实约束）
    ③ 修复后的盈亏比 R、置信区间、独立下注数
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT
H = 20

BANDS = {
    "认购·ROE 0~5%": (True, 0, 5),
    "认购·ROE 5~20%": (True, 5, 20),
    "认沽·ROE 10~20%": (False, 10, 20),
    "认沽·ROE >20%": (False, 20, 1e9),
    "认沽·ROE 0~10%": (False, 0, 10),
    "认沽·ROE <0": (False, -1e9, 0),
}


def build() -> pd.DataFrame:
    cache = os.path.join(OUT, f"panel_fix_h{H}.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    p = dwcore.build_panel()
    d = dwcore.prepare(p)
    d = d[d.iv.notna() & d.vwap.notna() & (d.vwap >= dwcore.MIN_PRICE)
          & d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)
          & (d.volume >= dwcore.MIN_VOLUME)].copy()
    d["otm_abs"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                            (1 - d.strike / d.S) * 100)
    d = d[d.otm_abs.abs() <= 40]
    d["ret"] = dwcore.forward_return(d, H)

    roe = dwcore.build_roe_panel()
    d = d.sort_values("date")
    roe_s = (roe.rename(columns={"code": "underlying", "avail": "date"})
             [["underlying", "date", "roe"]].sort_values("date"))
    d = pd.merge_asof(d, roe_s, on="date", by="underlying",
                      direction="backward")
    d = d.dropna(subset=["roe", "ret", "gap"])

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
                how="left").dropna(subset=["und_fwd"])

    d["gap_q"] = d.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d = d[d.gap_q.notna()]

    eq = (d.groupby(["date", "di", "underlying", "call", "gap_q"],
                    observed=True)
          .agg(ret=("ret", "mean"), gap=("gap", "mean"),
               roe=("roe", "first"), und_fwd=("und_fwd", "first"),
               n=("code", "count")).reset_index())
    eq.to_pickle(cache)
    return eq


def boot(a, b, n=2000, seed=5):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def main():
    eq = build()
    eq["date"] = pd.to_datetime(eq.date)
    print(f"面板 {len(eq):,} 行  标的 {eq.underlying.nunique()}  "
          f"{eq.date.nunique()} 天")

    print()
    print("=" * 100)
    print("一、修复后的 ROE 分布（对比修复前的中位值）")
    print("=" * 100)
    per = eq.drop_duplicates(["underlying", "date"])
    old = {"<0": -7.7, "0~5": None, "5~10": None, "10~20": 17.2, ">20": 33.8}
    bands = [(-1e9, 0, "<0"), (0, 5, "0~5"), (5, 10, "5~10"),
             (10, 20, "10~20"), (20, 1e9, ">20")]
    print(f"  {'区间':10s}{'标的-日':>9s}{'标的数':>7s}{'ROE中位':>10s}")
    for lo, hi, lab in bands:
        s = per[(per.roe >= lo) & (per.roe < hi)]
        if len(s) < 20:
            continue
        print(f"  {lab:10s}{len(s):>9d}{s.underlying.nunique():>7d}"
              f"{s.roe.median():>9.1f}%")

    print()
    print("=" * 100)
    print("二、各规则的盈亏比（修复后）")
    print("=" * 100)
    print(f"  {'规则':18s}{'方向对':>9s}{'方向错':>9s}{'R':>6s}"
          f"{'R下界':>7s}{'门槛':>7s}{'独立下注':>9s}{'标的数':>7s}")
    rows = []
    for nm, (is_call, lo, hi) in BANDS.items():
        s = eq[(eq.call == is_call) & (eq.roe >= lo) & (eq.roe < hi)
               & (eq.gap_q == 4)]
        ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
        no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
        a = ok.groupby("date").ret.mean()
        b = no.groupby("date").ret.mean()
        if len(a) < 8 or len(b) < 6:
            print(f"  {nm:18s} 样本不足")
            continue
        ra, rb = a.mean(), b.mean()
        if rb >= 0:
            continue
        R = ra / abs(rb)
        bs = boot(a, b)
        lo95 = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
        s2 = ok.copy()
        s2["period"] = s2.di // H
        bets = s2.groupby(["underlying", "period"]).ngroups
        nfirm = ok.underlying.nunique()
        rows.append(dict(nm=nm, R=R, lo=lo95, bets=bets, nfirm=nfirm,
                         ra=ra, rb=rb))
        print(f"  {nm:18s}{ra*100:>+8.1f}%{rb*100:>+8.1f}%{R:>6.2f}"
              f"{lo95:>7.2f}{100/(1+R):>6.1f}%{bets:>9d}{nfirm:>7d}")

    print()
    print("=" * 100)
    print("三、R 是否显著大于 1")
    print("=" * 100)
    for r in sorted(rows, key=lambda x: -x["lo"]):
        flag = "✅" if r["lo"] > 1 else "❌"
        need = "样本太薄" if r["bets"] < 100 else "偏薄" if r["bets"] < 300 else "够"
        print(f"  {flag} {r['nm']:18s} R={r['R']:5.2f} [{r['lo']:5.2f}, ...]  "
              f"独立下注 {r['bets']:4d}  标的 {r['nfirm']:3d}  {need}")

    print()
    print("=" * 100)
    print("四、结论")
    print("=" * 100)
    ok = [r for r in rows if r["lo"] > 1]
    if ok:
        best = max(ok, key=lambda x: x["lo"])
        print(f"  修复后唯一仍显著的是：{best['nm']}")
        print(f"    R={best['R']:.2f}  下界 {best['lo']:.2f}  "
              f"独立下注 {best['bets']}  涉及 {best['nfirm']} 个标的")
        if best["nfirm"] < 20:
            print(f"    ⚠ 只涉及 {best['nfirm']} 个标的——本质上是「这几家公司的规律」")
    else:
        print("  修复后没有规则显著大于 1。")


if __name__ == "__main__":
    main()
