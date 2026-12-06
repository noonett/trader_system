# -*- coding: utf-8 -*-
"""期权的 IV 自算与「贵/便宜」信号 —— 第一个能验证底层逻辑的实验。

要回答的问题
------------
窝轮上我们用「gap = min(RV20,60,120) − 自算 IV」找便宜的下跌保险，
得到 R=2.56。但窝轮是**发行商定价**，那个 gap 里可能混了发行商的报价行为。

期权是**交易所撮合**，如果同一个逻辑在期权上也成立，
说明「买便宜的波动率」本身有效；如果不成立，说明窝轮的结论依赖发行商。

三步
----
    ① 用结算价 + BS 自己反解 IV，与交易所给的 IV% 对比
       —— 本项目在窝轮上已证明港交所的 IV 字段不可靠，期权这边不能假设它可靠
    ② 算 gap = RV − 自算 IV
    ③ 看 gap 能不能预测期权的前向收益

数据
----
    期权：data/lens3/opt/*.csv（港交所每日市场报告，229 天）
    标的：data/lens3/kline_cache/*.csv（日线，可算 RV）

注意
----
    港交所的结算是**收盘结算价**，不是成交价。它可能含模型平滑，
    所以「用结算价反解的 IV」和「用成交价反解的 IV」本来就不是一回事。
    这一步的目的不是复现交易所口径，而是**判断交易所口径可不可用**。

用法
    python -m alpha.lens3.options_iv check      ① IV 口径对比
    python -m alpha.lens3.options_iv gap        ② + ③ gap 信号与前向收益
"""
from __future__ import annotations

import argparse
import math
import os
import re
from datetime import datetime

import numpy as np
import pandas as pd

from . import dwcore
from . import stats as st
from . import options as opt

OUT = dwcore.OUT
KL = dwcore.KL
CACHE = os.path.join(OUT, "opt_iv.pkl")

MON = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
     "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


# ---------------------------------------------------------------- 向量化 BS

def _ncdf(x):
    """标准正态 CDF —— 纯 numpy，不依赖 scipy，也不用 np.vectorize(math.erf)。

    为什么不用 math.erf：对 1,000 万合约 × 60 次二分迭代，
    np.vectorize(math.erf) 等于 12 亿次 Python 调用，会卡死。

    用 Abramowitz-Stegun 26.2.17 有理近似，绝对误差 < 7.5e-8，
    对 IV 反解（最终要乘以 100 变成百分数）绰绰有余。
    """
    x = np.asarray(x, dtype=float)
    t = 1.0 / (1.0 + 0.2316419 * np.abs(x))
    poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937
                 + t * (-1.821255978 + t * 1.330274429))))
    p = 0.3989422804014327 * np.exp(-0.5 * x * x) * poly
    return np.where(x > 0, 1.0 - p, p)


def vec_bs(S, K, tau, sig, is_call, r=dwcore.R):
    """向量化 Black-Scholes。dwcore.bs_price 是标量版，千万级调用太慢。"""
    S, K, tau, sig = (np.asarray(x, dtype=float) for x in (S, K, tau, sig))
    call = np.asarray(is_call, dtype=bool)
    ok = (tau > 0) & (sig > 0) & (S > 0) & (K > 0)
    sq = np.sqrt(np.where(ok, tau, 1.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(np.where(ok, S / K, 1.0))
              + (r + 0.5 * sig ** 2) * tau) / (sig * sq)
    d2 = d1 - sig * sq
    cdf1, cdf2 = _ncdf(d1), _ncdf(d2)
    disc = np.exp(-r * np.where(ok, tau, 0.0))
    out = np.where(call, S * cdf1 - K * disc * cdf2,
                   K * disc * (1 - cdf2) - S * (1 - cdf1))
    # 到期或参数非法时退回内在价值
    intr = np.where(call, np.maximum(S - K, 0), np.maximum(K - S, 0))
    return np.where(ok, np.maximum(out, 0.0), intr)


def vec_iv(P, S, K, tau, is_call, lo=0.005, hi=4.0, iters=60):
    """向量化二分反解 IV。"""
    P = np.asarray(P, dtype=float)
    n = len(P)
    a = np.full(n, lo)
    b = np.full(n, hi)
    for _ in range(iters):
        m = 0.5 * (a + b)
        p = vec_bs(S, K, tau, m, is_call)
        up = p < P                      # 价格被低估 → 提高 IV
        a = np.where(up, m, a)
        b = np.where(up, b, m)
    m = 0.5 * (a + b)
    # 边界处解不出来（价格低于最低 IV 的理论价，或高于最高 IV）
    p_lo = vec_bs(S, K, tau, np.full(n, lo), is_call)
    p_hi = vec_bs(S, K, tau, np.full(n, hi), is_call)
    bad = (P < p_lo) | (P > p_hi) | ~np.isfinite(P)
    return np.where(bad, np.nan, m)


def _day_of(s: str):
    """'261204' -> Timestamp"""
    return pd.Timestamp(f"20{s[:2]}-{s[2:4]}-{s[4:]}")


def _expiry_of(s: str):
    """'30DEC26' -> Timestamp"""
    m = re.fullmatch(r"(\d{1,2})([A-Z]{3})(\d{2})", str(s).strip())
    if not m:
        return pd.NaT
    d, mo, y = m.groups()
    try:
        return pd.Timestamp(2000 + int(y), MON[mo], int(d))
    except Exception:                                    # noqa: BLE001
        return pd.NaT


# ---------------------------------------------------------------- ① IV 口径

def build_iv(force: bool = False) -> pd.DataFrame:
    """给每个合约自算 IV，并与交易所 IV 对比。

    只取「能反解」的：结算价 > 内在价值，且价外程度在可控范围。
    """
    if os.path.exists(CACHE) and not force:
        return pd.read_pickle(CACHE)

    d = opt.load()
    if not len(d):
        raise SystemExit("没有期权数据，先跑 python -m alpha.lens3.options backfill")
    d["date"] = d["date"].astype(str).map(_day_of)
    d["exp_date"] = d.expiry.map(_expiry_of)
    d = d[d.exp_date.notna() & d.und_close.notna() & (d.und_close > 0)].copy()
    d["dte"] = (d.exp_date - d.date).dt.days
    d = d[(d.dte >= 5) & (d.dte <= 400)].copy()
    d["tau"] = d.dte / 365.0   # 不能叫 T：pandas 的 .T 是转置属性
    d["is_call"] = d.cp.str.upper().eq("C")
    d["otm"] = np.where(d.is_call,
                        (d.strike / d.und_close - 1) * 100,
                        (1 - d.strike / d.und_close) * 100)
    # 结算价为 0 或低于内在价值的无法反解
    intr = np.where(d.is_call, np.maximum(d.und_close - d.strike, 0),
                    np.maximum(d.strike - d.und_close, 0))
    d["intr"] = intr
    # 交易所只对有成交的合约报 IV，其余为 0 —— 比较时必须用 iv>0 的样本
    d = d[(d.settle > intr) & (d.settle > 0) & d.otm.abs().le(35)].copy()
    print(f"  可反解合约 {len(d):,} 条，{d.date.nunique()} 天"
          f"（其中交易所报了 IV 的 {int((d.iv > 0).sum()):,} 条）")
    iv = vec_iv(d.settle.values, d.und_close.values, d.strike.values,
                d.tau.values, d.is_call.values)
    d["iv_own"] = iv * 100                    # 百分数，与交易所口径一致

    # 往返一致性：用自算 IV 反推价格，应回到结算价
    back = vec_bs(d.und_close.values, d.strike.values, d.tau.values,
                  np.where(np.isfinite(iv), iv, 0.01), d.is_call.values)
    d["roundtrip_err"] = np.abs(back - d.settle.values)

    keep = ["date", "klass", "stock", "und_close", "exp_date", "dte",
            "strike", "cp", "is_call", "otm", "settle", "iv", "iv_own",
            "volume", "oi", "intr", "roundtrip_err"]
    d = d[[c for c in keep if c in d.columns]].copy()
    d.to_pickle(CACHE)
    return d


def cmd_check(args):
    d = build_iv(force=args.refresh)
    print("=" * 92)
    print("① 自算 IV vs 交易所 IV")
    print("=" * 92)
    m = d.dropna(subset=["iv", "iv_own"])
    m = m[(m.iv_own > 0) & (m.iv > 0)]      # 交易所只对有成交的报 IV
    if not len(m):
        print("  没有可比样本")
        return
    diff = m.iv_own - m.iv
    print(f"  可比样本 {len(m):,} 条（{m.date.nunique()} 天）")
    print(f"  相关系数        {m.iv_own.corr(m.iv):+.4f}")
    print(f"  自算 − 交易所   中位 {diff.median():+.2f}pp   "
          f"均值 {diff.mean():+.2f}pp   绝对中位 {diff.abs().median():.2f}pp")
    for q in (0.05, 0.25, 0.75, 0.95):
        print(f"    {q*100:>4.0f}% 分位  {diff.quantile(q):+.2f}pp")
    print()
    print(f"  |差| > 5pp 的占比  {(diff.abs() > 5).mean()*100:5.1f}%")
    print(f"  |差| > 10pp 的占比 {(diff.abs() > 10).mean()*100:5.1f}%")
    print()
    print("  往返一致性（用自算 IV 反推价格 vs 结算价）：")
    print(f"    绝对误差中位 {m.roundtrip_err.median():.6f}   "
          f"最大 {m.roundtrip_err.max():.6f}")
    print()
    print("  按价外程度分组：")
    m = m.assign(bucket=pd.cut(m.otm, [-35, -20, -10, 0, 10, 20, 35]))
    print(f"    {'价外%':16s}{'条数':>9s}{'相关':>8s}{'自算−交易所中位':>16s}")
    for k, g in m.groupby("bucket", observed=True):
        print(f"    {str(k):16s}{len(g):>9,}{g.iv_own.corr(g.iv):>+8.3f}"
              f"{ (g.iv_own-g.iv).median():>+15.2f}pp")


# ---------------------------------------------------------------- ② gap

def _rv(stock: str, day: pd.Timestamp, windows=(20, 60)) -> dict:
    """从日线缓存算标的的已实现波动率（年化百分数）。"""
    f = os.path.join(KL, f"{str(stock).zfill(5)}.csv")
    if not os.path.exists(f):
        return {}
    try:
        k = pd.read_csv(f)
    except Exception:                                    # noqa: BLE001
        return {}
    # 日线缓存的列是 date / px / adj（adj 是复权价，算收益必须用它）
    ccol = next((c for c in ("adj", "close", "Close", "adjclose") if c in k), None)
    dcol = next((c for c in ("date", "Date") if c in k), None)
    if not ccol or not dcol:
        return {}
    k = k[[dcol, ccol]].dropna()
    k[dcol] = pd.to_datetime(k[dcol], errors="coerce")
    k = k.dropna().sort_values(dcol)
    k = k[k[dcol] <= day]
    if len(k) < 25:
        return {}
    r = np.log(k[ccol].astype(float)).diff().dropna()
    out = {}
    for w in windows:
        if len(r) >= w:
            out[f"rv{w}"] = float(r.tail(w).std() * np.sqrt(252) * 100)
    return out


def cmd_gap(args):
    """在期权上重跑窝轮那套「买便宜波动率」的逻辑。

    和窝轮的关键差别：
        出场价用**结算价**（交易所每天给，即使没成交也有），
        不像窝轮只能等「窗口内最后可观测 VWAP」。
        所以这里可以要求「第 t+H 个交易日一定存在」，
        不必用「窗口内最后价」去凑，幸存者偏差比窝轮小得多。

    三个必须处理的：
        ① 合约必须活过持有期（dte >= H + 5）
        ② 结算价为 0 的（无成交且无报价）剔除
        ③ IV 用自算值（100% 覆盖），交易所 IV 只对有成交的报
    """
    H = args.h
    print("=" * 92)
    print(f"② 期权上的 gap 信号（持有 {H} 个交易日）")
    print("=" * 92)

    d = build_iv(force=False)
    cal = sorted(d.date.unique())
    print(f"  基础样本 {len(d):,} 条，{len(cal)} 个交易日")

    d = d[(d.settle > 0) & d.iv_own.notna() & (d.iv_own > 0)].copy()
    d = d[d.dte >= H + 5].copy()
    d["tau"] = d.dte / 365.0        # 缓存里没存，重算
    print(f"  结算价>0 且 IV 可算且活过持有期：{len(d):,} 条")

    # 自算 delta（BS），用自算 IV
    d["delta"] = np.where(
        d.is_call,
        _ncdf((np.log(d.und_close / d.strike)
               + (dwcore.R + 0.5 * (d.iv_own / 100) ** 2) * d.tau)
              / ((d.iv_own / 100) * np.sqrt(d.tau))),
        _ncdf((np.log(d.und_close / d.strike)
               + (dwcore.R + 0.5 * (d.iv_own / 100) ** 2) * d.tau)
              / ((d.iv_own / 100) * np.sqrt(d.tau))) - 1)

    # ---- 标的已实现波动率（按 (stock, date) 算一次）
    print("  算标的 RV …")
    key = d[["stock", "date"]].drop_duplicates()
    rvs = []
    cache = {}
    for s, day in key.itertuples(index=False):
        k = (s, day)
        if k not in cache:
            cache[k] = _rv(s, day, windows=(20, 60))
        r = cache[k]
        rvs.append({"stock": s, "date": day,
                    "rv20": r.get("rv20", np.nan),
                    "rv60": r.get("rv60", np.nan)})
    rv = pd.DataFrame(rvs)
    d = d.merge(rv, on=["stock", "date"], how="left")
    d["rvmin"] = d[["rv20", "rv60"]].min(axis=1)
    d = d[d.rvmin.notna()].copy()
    d["gap"] = d.rvmin - d.iv_own
    print(f"  有 RV 的样本 {len(d):,} 条，{d.stock.nunique()} 个标的")

    # ---- 前向收益：第 t+H 个交易日的结算价
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    d["target"] = d.di + H
    cmap = {i: x for i, x in enumerate(cal)}
    d["tdate"] = d.target.map(cmap)
    fut = d[["stock", "exp_date", "strike", "cp", "date", "settle"]].rename(
        columns={"date": "tdate", "settle": "settle_fwd"})
    d = d.merge(fut, on=["stock", "exp_date", "strike", "cp", "tdate"],
                how="left")
    d = d[d.settle_fwd.notna() & (d.settle_fwd > 0)].copy()
    d["ret"] = d.settle_fwd / d.settle - 1
    print(f"  有前向收益的样本 {len(d):,} 条 "
          f"（{d.date.nunique()} 个入场日）")

    # ---- 规则：gap 前20% + |delta|<=0.30
    d["gq"] = d.groupby(["date", "cp"]).gap.rank(pct=True)
    # stats 模块用 underlying 这个列名，期权这边叫 stock
    d = d.rename(columns={"stock": "underlying"})
    # date 在 build_iv 里已转成 Timestamp，不要重复转换
    cal_t = sorted(d.date.unique())
    calmap = {x: i for i, x in enumerate(cal_t)}
    for side, lab in (("P", "认沽"), ("C", "认购")):
        s = d[(d.cp == side) & (d.gq > 0.8) & (d.delta.abs() <= 0.30)]
        if len(s) < 100:
            print(f"\n  【{lab}】样本不足 {len(s)}")
            continue
        ev = st.evaluate(s, cal=calmap, h=H, boot=800)
        if not ev:
            continue
        print()
        print(f"  【{lab}】gap 前20% + |delta|≤0.30")
        print(f"    样本 {len(s):,} 条   标的 {s.underlying.nunique()}   "
              f"入场日 {s.date.nunique()}")
        print(f"    R={ev['R']:.2f} [{ev['lo']:.2f},{ev['hi']:.2f}]  "
              f"门槛 {ev['pstar']:.1f}%  平均 {ev['mret']:+.1f}%  "
              f"方向对 {ev['hit']:.1f}%")
        print(f"    独立下注 {ev.get('bets', 0)}   覆盖块 {ev.get('blocks', 0)}")

    # ---- 基线对照
    print()
    print("  ── 对照：同一天全部认沽 / 认购（不加 gap 条件）──")
    for side, lab in (("P", "认沽"), ("C", "认购")):
        s = d[(d.cp == side) & (d.delta.abs() <= 0.30)]
        if len(s) < 100:
            continue
        ev = st.evaluate(s, cal=calmap, h=H, boot=500)
        if ev:
            print(f"    {lab}: R={ev['R']:.2f} [{ev['lo']:.2f},{ev['hi']:.2f}] "
                  f"平均 {ev['mret']:+.1f}%  下注 {ev.get('bets', 0)}")

    # ---- 与窝轮结论对照
    print()
    print("=" * 92)
    print("③ 与窝轮的对照")
    print("=" * 92)
    print("  窝轮（v5 三层）：R=2.56 [2.07,2.99]，平均 +26.4%，方向对 47.5%")
    print("  期权（本条）：见上表")
    print()
    print("  判读：")
    print("    若期权也显著 >1，说明「买便宜波动率」不依赖品种；")
    print("    若期权不成立，说明窝轮的结论里混了发行商定价行为。")

    d[["date", "underlying", "klass", "exp_date", "strike", "cp", "dte",
       "otm", "settle", "iv_own", "delta", "rv20", "rv60", "gap",
       "gq", "ret"]].to_pickle(os.path.join(OUT, "opt_gap.pkl"))
    print()
    print(f"  明细已存 {os.path.join(OUT, 'opt_gap.pkl')}")


def main():
    ap = argparse.ArgumentParser(prog="options_iv")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="IV 口径对比")
    p.add_argument("--refresh", action="store_true")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("gap", help="gap 信号")
    p.add_argument("--h", type=int, default=20)
    p.set_defaults(func=cmd_gap)
    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
