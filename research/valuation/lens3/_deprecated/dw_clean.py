# -*- coding: utf-8 -*-
"""修正 Delta 格式混用问题后，重做权证回测。

数据缺陷：
    港交所 dw 文件的 Delta 字段同一列混两种写法：
        0.447     小数
        66.4519   百分数（= 0.664）
    原分析直接按绝对值分箱，导致 38% 的观测被错误归类，
    结论在「加不加这个过滤」之间符号翻转。

修正：
    |delta| > 1.5 时除以 100，再裁到 [-1, 1]。
    1.0~1.5 之间的（约 0.2%）视为舍入误差，直接裁到 ±1。

同时修正另一处：
    IV 字段也可能有同样问题。检查后再决定是否缩放。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
DW = os.path.join(OUT, "hkex_dw", "dw_panel.pkl")
KL = os.path.join(OUT, "kline_cache")

HORIZON = 20
MIN_DTE = 25
MIN_VOLUME = 100000


def fix_delta(s: pd.Series) -> pd.Series:
    v = s.copy()
    big = v.abs() > 1.5
    v[big] = v[big] / 100.0
    return v.clip(-1, 1)


def check_iv(s: pd.Series):
    print("  IV 分布：")
    print(f"    {s.describe(percentiles=[.01, .5, .99]).round(2).to_dict()}")
    n_big = (s > 300).sum()
    print(f"    >300 的观测 {n_big} ({n_big/len(s)*100:.2f}%)")


def underlying_vols() -> pd.DataFrame:
    rows = []
    for f in os.listdir(KL):
        if not f.endswith(".csv"):
            continue
        try:
            d = pd.read_csv(os.path.join(KL, f))
            if len(d) < 200:
                continue
            d["date"] = pd.to_datetime(d["date"])
            col = "adj" if "adj" in d.columns else "px"
            s = d.dropna(subset=[col]).sort_values("date").set_index("date")[col]
            r = s.pct_change()
            past = r.rolling(HORIZON).std() * math.sqrt(252)
            # 注意：必须先闭合括号再 .shift，
            # 否则换行会让 .shift 绑到 math.sqrt(252) 这个 float 上
            fwd = (r.shift(-1).rolling(HORIZON).std() * math.sqrt(252)
                   ).shift(-(HORIZON - 1))
            mm = pd.DataFrame({"rv_past": past, "rv_fwd": fwd})
            mm["underlying"] = f[:-4]
            rows.append(mm.reset_index())
        except Exception as e:  # noqa: BLE001
            if len(rows) == 0:
                print(f"    [debug] {f} 失败: {type(e).__name__} {e}")
            continue
    if not rows:
        print("    [debug] 所有文件都失败，检查 KL 与列名")
        print("    KL =", KL, " 存在:", os.path.isdir(KL))
        return pd.DataFrame(columns=["date", "rv_past", "rv_fwd", "underlying"])
    return pd.concat(rows, ignore_index=True)


def main():
    print("读取并清洗…", flush=True)
    w = pd.read_pickle(DW)
    print(f"  原始 {len(w)} 行")

    w["delta"] = fix_delta(w["delta"])
    print("  Delta 修正后分布：")
    print(f"    {w.delta.describe(percentiles=[.01, .5, .99]).round(3).to_dict()}")
    check_iv(w.iv.dropna())

    # IV 也检查一下是否混了小数
    # （IV 若为 30 表示 30%，若为 0.3 则是小数形式）
    small_iv = (w.iv < 3).sum()
    print(f"    IV < 3 的观测 {small_iv}（若很多则说明也有格式混用）")
    if small_iv > len(w[w.iv.notna()]) * 0.05:
        w.loc[w.iv < 3, "iv"] = w.loc[w.iv < 3, "iv"] * 100
        print("    → 已把 <3 的 IV 乘 100 修正")

    # 基础过滤
    w = w[w.close > 0]
    w = w[w.iv.between(2, 400)]
    w = w[w.delta.notna()]
    w = w[w.strike > 0]
    w = w[w.ratio > 0]
    w = w[w.maturity.notna()]
    w["dte"] = (w.maturity - w.date).dt.days
    w = w[(w.dte >= MIN_DTE) & (w.dte <= 400)]
    print(f"  条款过滤后 {len(w)} 行")

    uv = underlying_vols()
    w = w.merge(uv, on=["underlying", "date"], how="inner")
    print(f"  合并标的波动后 {len(w)} 行")

    w = w.sort_values(["code", "date"])
    w["ret_fwd"] = w.groupby("code")["close"].shift(-HORIZON) / w["close"] - 1
    w = w[w.ret_fwd.between(-0.99, 20)]
    w = w[w.volume >= MIN_VOLUME]
    print(f"  最终样本 {len(w)} 行，{w.code.nunique()} 只，{w.date.nunique()} 天\n")

    w["gap_past"] = (w.rv_past * 100) - w.iv
    w["gap_fwd"] = (w.rv_fwd * 100) - w.iv
    w.to_pickle(os.path.join(OUT, "dw_clean.pkl"))

    # ---- 分组（Delta 已修正）
    print("=" * 92)
    print("修正 Delta 后：按「过去波动 − IV」分五组，未来 20 日收益")
    print("=" * 92)
    rows = []
    for dt, g in w.groupby("date"):
        if len(g) < 300:
            continue
        try:
            g = g.assign(q=pd.qcut(g.gap_past, 5, labels=False, duplicates="drop"))
        except Exception:  # noqa: BLE001
            continue
        for q in range(5):
            s = g[g.q == q]
            if len(s):
                rows.append(dict(date=dt, q=q, ret=s.ret_fwd.mean()))
    R = pd.DataFrame(rows)
    piv = R.pivot_table(index="date", columns="q", values="ret").dropna()
    print(f"  天数 {len(piv)}")
    print(f"  {'组':5s}{'20日均收益':>12s}{'中位':>10s}{'正收益占比':>11s}")
    for q in piv.columns:
        s = piv[q]
        print(f"  Q{int(q)+1:<4d}{s.mean()*100:>11.2f}%{s.median()*100:>9.2f}%"
              f"{(s>0).mean()*100:>10.0f}%")
    if 0 in piv.columns and 4 in piv.columns:
        sp = piv[4] - piv[0]
        t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp)))
        print(f"\n  Q5 − Q1 = {sp.mean()*100:+.2f}%   t = {t:+.2f}")

    # ---- 控 Delta
    print()
    print("=" * 92)
    print("控制修正后的 Delta")
    print("=" * 92)
    w["db"] = pd.cut(w.delta.abs(), [0, 0.2, 0.4, 0.6, 0.8, 1.001])
    out = []
    for b, gd in w.groupby("db", observed=True):
        rr = []
        for dt, g in gd.groupby("date"):
            if len(g) < 80:
                continue
            try:
                g = g.assign(q=pd.qcut(g.gap_past, 3, labels=False, duplicates="drop"))
            except Exception:  # noqa: BLE001
                continue
            if len(g.q.unique()) < 3:
                continue
            rr.append(g[g.q == 2].ret_fwd.mean() - g[g.q == 0].ret_fwd.mean())
        s = pd.Series(rr).dropna()
        if len(s) < 20:
            continue
        tt = s.mean() / (s.std(ddof=1) / math.sqrt(len(s))) if s.std(ddof=1) > 0 else np.nan
        out.append(dict(delta档=str(b), 天数=len(s), 便宜减贵=s.mean() * 100, t=tt))
    if out:
        print(pd.DataFrame(out).round(2).to_string(index=False))

    # ---- 组合
    print()
    print("=" * 92)
    print("可执行组合（多口径对照，看符号是否稳定）")
    print("=" * 92)
    variants = [
        ("全样本", w),
        ("价≥0.05", w[w.close >= 0.05]),
        ("价≥0.10", w[w.close >= 0.10]),
        ("|Delta| 0.2~0.8", w[w.delta.abs().between(0.2, 0.8)]),
        ("价≥0.05 且 Delta 0.2~0.8",
         w[(w.close >= 0.05) & (w.delta.abs().between(0.2, 0.8))]),
        ("价≥0.05 且 30~120天",
         w[(w.close >= 0.05) & (w.dte.between(30, 120))]),
    ]
    print(f"  {'口径':32s}{'天数':>5s}{'便宜10%':>10s}{'全体':>9s}"
          f"{'贵10%':>9s}{'多空':>9s}{'t':>7s}")
    for name, sub in variants:
        if len(sub) < 5000:
            continue
        pr = []
        for dt, g in sub.groupby("date"):
            if len(g) < 200:
                continue
            n = max(int(len(g) * 0.10), 20)
            pr.append(dict(top=g.nlargest(n, "gap_past").ret_fwd.mean(),
                           bot=g.nsmallest(n, "gap_past").ret_fwd.mean(),
                           allm=g.ret_fwd.mean()))
        P = pd.DataFrame(pr).dropna()
        if len(P) < 20:
            continue
        sp = P.top - P.bot
        tt = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp)))
        print(f"  {name:32s}{len(P):>5d}{P.top.mean()*100:>9.2f}%"
              f"{P.allm.mean()*100:>8.2f}%{P.bot.mean()*100:>8.2f}%"
              f"{sp.mean()*100:>8.2f}%{tt:>+7.2f}")


if __name__ == "__main__":
    main()
