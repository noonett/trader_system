# -*- coding: utf-8 -*-
"""screen —— 港股权证筛选的唯一入口。

规则来源：rules_v4（经 24 变量全量扫描 + 多重检验校正）
    看跌 → 认沽证满足 |delta| <= 0.30 且 gap 位于当日前 20%
    看涨 → 无有效规则（PB 三档 R=0.92~0.97，区间含 1）

为什么是这两个条件：
    |delta| 与 gap 的逐日秩相关仅 +0.013，完全正交。
    固定 |delta|<=0.30 后按 gap 分五档，R 从 1.14 单调升到 2.87。
    对照：全部认沽 R=0.81 → gap 前20% 1.36 → delta<=0.30 1.90 → 两者 2.67。

用法：
    python -m lens3.screen                    全量排序
    python -m lens3.screen 00700 put          单标的
    python -m lens3.screen --daily            每日/每周检查
    python -m lens3.screen --date 2026-12-04  指定数据日
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT

RULE = dict(
    delta_min=0.15, delta_max=0.30, gap_pct=0.20, horizon=20,
    R=2.85, R_lo=2.19, p_be=26.0, p_cons=31.4,
    ok_ret=50.9, bad_ret=-17.9,
    n_firm=24, n_bet=87, n_obs=3085,
    kelly_quarter=8.1,
    caveat="R 描述的是期权弹性不是 alpha；20 日必须平仓，否则深度价外会归零",
)


def tags_of(dte, vwap, r2, delta):
    t = []
    if 25 <= dte <= 60:
        t.append("期限优")
    elif 61 <= dte <= 120:
        t.append("期限可")
    elif dte > 250:
        t.append("期限过长")
    if vwap >= 0.10:
        t.append("成本可")
    elif vwap < 0.05:
        t.append("成本差")
    if pd.notna(r2) and r2 < 0.2:
        t.append("R²低")
    if abs(delta) < 0.10:
        t.append("极虚值")
    return t


def verdict(side, delta):
    if side == "认购":
        return "✗认购无规则"
    if pd.isna(delta):
        return "—"
    d = abs(float(delta))
    return "✓" if d <= RULE["delta_max"] else f"✗δ{d:.2f}"


def render(df, n, title):
    if not len(df):
        print(f"\n{title}：无")
        return
    print()
    print("=" * 132)
    print(f"{title}   共 {len(df)} 只   按 gap 降序")
    print("=" * 132)
    print(f"{'代码':7s}{'标的':14s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
          f"{'剩':>4s}{'均价':>8s}{'BSδ':>7s}{'IV':>6s}{'偏斜':>7s}"
          f"{'最低波':>7s}{'gap':>7s}{'R²':>6s}  标记")
    for r in df.head(n).itertuples():
        nm = str(getattr(r, "name", ""))[:12]
        r2 = f"{r.r2:.2f}" if pd.notna(getattr(r, "r2", np.nan)) else "—"
        sk = f"{r.iv_skew:+.1f}" if pd.notna(getattr(r, "iv_skew", np.nan)) else "—"
        tg = tags_of(r.dte, r.vwap, getattr(r, "r2", np.nan), r.d_bs)
        print(f"{r.code:7s}{nm:14s}{r.strike:>8.2f}{r.S:>8.2f}{r.otm:>+7.1f}"
              f"{r.dte:>4d}{r.vwap:>8.4f}{r.d_bs:>+7.3f}{r.iv:>5.0f}%{sk:>7s}"
              f"{r.vmin:>6.1f}%{r.gap:>+6.1f}{r2:>6s}  "
              f"{'·'.join(tg) if tg else '—'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("underlying", nargs="?", default=None)
    ap.add_argument("side", nargs="?", choices=["call", "put", "c", "p"],
                    default=None)
    ap.add_argument("--date", default=None)
    ap.add_argument("--daily", action="store_true")
    ap.add_argument("--top", type=int, default=20)
    args = ap.parse_args()

    d, day = dwcore.load_panel(args.date, with_roe=True)
    if not len(d):
        print("无数据")
        return
    d = dwcore.attach_meta(d)
    d = d[d.otm.abs() <= 25].copy()
    # 与回测宇宙一致：delta 在 [0.15, 0.85]，价外 <=40%
    d = d[d.delta.abs().between(0.15, 0.85)].copy()

    # 单标的
    if args.underlying and args.side:
        und = args.underlying.zfill(5)
        want_call = args.side in ("call", "c")
        sub = d[(d.underlying == und) & (d.call == want_call)]
        sub = sub[sub.delta.abs().between(0.05, 0.95)]
        if not len(sub):
            print(f"{und} 没有{'认购' if want_call else '认沽'}权证")
            return
        sd = "认购" if want_call else "认沽"
        nm = sub.name.iloc[0] if "name" in sub else ""
        print("=" * 132)
        print(f"{und} {nm}  {sd}   标的 {sub.S.iloc[0]:.2f}   "
              f"数据日 {day.date()}")
        print(f"规则：{sd} → " + (
            "无有效规则" if want_call else
            f"|delta|<={RULE['delta_max']} 且 gap 前{RULE['gap_pct']*100:.0f}%"))
        if not want_call:
            print(f"      R={RULE['R']} [{RULE['R_lo']}, ...]  "
                  f"门槛 {RULE['p_be']}%  方向对 {RULE['ok_ret']}% / "
                  f"错 {RULE['bad_ret']}%")
        dv = sub.delta.iloc[0]
        print(f"该标的 delta 区间 {sub.delta.abs().min():.3f}~"
              f"{sub.delta.abs().max():.3f}")
        print("=" * 132)
        render(sub.sort_values("gap", ascending=False), args.top, "")
        return

    calls = d[d.call].sort_values("gap", ascending=False)
    puts = d[~d.call].copy()

    # 池内 gap 分位
    if len(puts):
        puts["gq"] = puts.groupby("date")["gap"].transform(
            lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
            if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    else:
        puts["gq"] = np.nan

    # 三层规则：
    #   ① gap 前 20%（权证便宜）
    #   ② BS|delta| <= 0.30（深度价外，没人要）
    #   ③ IV 偏斜低于当日中位（下跌保险还没被抢）
    # 三层两两相关都在 0.02 以内，可叠加。
    hit = puts[(puts.d_bs.abs() <= RULE["delta_max"])
               & (puts.gq == 4)
               & (puts.iv_skew < puts.skew_med)
               & (puts.gap > 0)
               & (puts.vwap >= 0.05)
               & puts.dte.between(25, 250)].copy()
    hit = hit.sort_values("gap", ascending=False)

    if args.daily:
        print()
        print("=" * 132)
        print(f"数据日 {day.date()}   符合规则 {len(hit)} 只")
        print("=" * 132)
        if not len(hit):
            print("  【无】今日没有同时满足 三层条件 + 成本可 的认沽")
        else:
            render(hit, 20, "【认沽 · 符合 v5 三层规则】")
        n_d = int((puts.d_bs.abs() <= 0.30).sum())
        n_s = int(((puts.d_bs.abs() <= 0.30)
                   & (puts.iv_skew < puts.skew_med)).sum())
        print()
        print(f"[每日] {day.date()}  认购 {len(calls)} 只（无规则）  "
              f"认沽 {len(puts)} 只（BS|δ|≤0.30 的 {n_d} 只，"
              f"再叠偏斜的 {n_s} 只）  可行动 {len(hit)} 只")
        print(f"       三层规则：gap 前20% + BS|delta|<=0.30 + IV偏斜<当日中位")
        print(f"       R=2.85 [2.19]  门槛 26.0%  保守门槛 31.4%  "
              f"持有 20 日必须平仓")
        print(f"       凯利 1/4 ≈ {RULE['kelly_quarter']}%  "
              f"依据：{RULE['n_firm']} 标的 / {RULE['n_bet']} 独立下注")
        print(f"       注意：{RULE['caveat']}；腾讯单标的贡献约 19%")
        return

    print("=" * 132)
    print(f"全量排序   数据日 {day.date()}   |价外|≤25% {len(d)} 只"
          f"（认购 {len(calls)} / 认沽 {len(puts)}）")
    print(f"规则 v4：认沽 + BS|delta|<=0.30 + gap 前20%   "
          f"R=2.01 [1.69]  门槛 33.2%")
    print("=" * 132)
    render(calls, args.top, "【认购】全量（无有效规则，仅供参考）")
    render(puts.sort_values("gap", ascending=False), args.top, "【认沽】全量")
    render(hit, 30, "【合规】v4 规则命中")

    cols = ["code", "underlying", "name", "cp", "strike", "S", "otm", "dte",
            "vwap", "delta", "iv", "rv20", "rv60", "rv120", "vmin", "gap",
            "gq", "r2", "pb", "roe"]
    cols = [c for c in cols if c in d.columns]
    allr = pd.concat([calls, puts]).sort_values(["call", "gap"],
                                                ascending=[True, False])
    allr[cols].to_csv(os.path.join(OUT, "screen_all.csv"), index=False,
                      encoding="utf-8-sig")
    print(f"\n→ 全部 {len(allr)} 只已导出 out/screen_all.csv")


if __name__ == "__main__":
    main()
