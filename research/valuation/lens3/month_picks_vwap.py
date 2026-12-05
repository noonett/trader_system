# -*- coding: utf-8 -*-
"""修正版：用真实成交均价替代收市报价，重算 IV 并重新排序。

发现的系统性问题：
    港交所文件的 Closing Price 是「收市报价」，不是成交价。
    19.25% 的观测落在当日 [最低, 最高] 之外。
    多数只差 1 个价位（报价 vs 成交），属正常微观结构；
    但极端个案如 15823 于 2026-12-04：
        最高 0.0470  最低 0.0450  收市 0.0700  ← 高出最高价 49%
        成交额 301,325 ÷ 成交量 6,575,000 = 0.0458  ← 真实均价
        发行商买入均价 0.045833、卖出均价 0.045824  ← 与 VWAP 吻合

    以 0.0700 算出的 IV 67.95% 是错的。
    真实价格 0.0458 对应的 IV 约 72%，「便宜 6.8pp」缩水到约 2.8pp。

修正方法：
    1) 用 vwap = turnover / volume 作为真实成交价
    2) 只在 vwap 落在合理范围时使用
    3) 用 Black-Scholes 从 vwap 反解 IV（不用港交所的 IV，因为它基于错误的收市价）
    4) 重新计算 gap 与排序
"""
from __future__ import annotations

import math
import os
import re
import zipfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")
ZIP = os.path.join(OUT, "hkex_dw", "12.zip")
VOLMODEL = os.path.join(OUT, "vol_model_v2.csv")

R = 0.04          # 无风险利率
KEEP = {0: "code", 3: "date", 4: "buy_n", 5: "buy_px", 6: "sell_n",
        7: "sell_px", 8: "outstanding", 9: "out_pct", 10: "issue_size",
        11: "delta", 12: "iv", 14: "high", 15: "low", 16: "close",
        17: "volume", 18: "turnover", 19: "issuer", 20: "underlying",
        21: "cp", 25: "list_date", 27: "maturity", 29: "strike", 30: "ratio"}


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_put(S, K, T, sig, r=R):
    if T <= 0 or sig <= 0 or S <= 0:
        return max(K - S, 0.0)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    return K * math.exp(-r * T) * ncdf(-d2) - S * ncdf(-d1)


def bs_call(S, K, T, sig, r=R):
    if T <= 0 or sig <= 0 or S <= 0:
        return max(S - K, 0.0)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-r * T) * ncdf(d2)


def implied_vol(price_per_share, S, K, T, is_call, lo=0.005, hi=3.0):
    """反解 IV。

    关键陷阱：深度价外期权的价值对波动率【不是单调】的——
    随波动率上升先增后降（σ→∞ 时收敛到内在价值）。
    直接二分会失败或给出错误的根。
    做法：先在网格上扫，找到第一个跨越目标价的位置，
    再在该小区间内二分，取【最小的】匹配波动率（经济上有意义的那个）。
    """
    intrinsic = max(S - K, 0) if is_call else max(K - S, 0)
    if price_per_share < intrinsic - 1e-9:
        return None                      # 低于内在价值，无解
    f = bs_call if is_call else bs_put
    if price_per_share <= intrinsic + 1e-12:
        return lo

    # 网格扫描
    grid = [lo * (hi / lo) ** (i / 60) for i in range(61)]
    prev_v, prev_p = grid[0], f(S, K, T, grid[0])
    if prev_p >= price_per_share:
        return prev_v
    for v in grid[1:]:
        p = f(S, K, T, v)
        if p >= price_per_share:
            # 在 [prev_v, v] 内二分
            a, b = prev_v, v
            for _ in range(60):
                m = (a + b) / 2
                if f(S, K, T, m) < price_per_share:
                    a = m
                else:
                    b = m
            return (a + b) / 2
        prev_v, prev_p = v, p
    return None                          # 整条曲线都没达到目标价


def load_day():
    z = zipfile.ZipFile(ZIP)
    raw = z.read(z.namelist()[0]).decode("big5", "ignore")
    rows = re.findall(r"<tr>(.*?)</tr>", raw, flags=re.S | re.I)
    recs = []
    for r in rows[2:]:
        c = [re.sub(r"<[^>]+>", "", x).strip()
             for x in re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S | re.I)]
        if len(c) < 31:
            continue
        recs.append({v: c[k] for k, v in KEEP.items()})
    d = pd.DataFrame(recs)
    for c in list(KEEP.values()):
        if c in ("code", "date", "cp", "issuer", "underlying", "list_date",
                 "maturity"):
            continue
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d["maturity"] = pd.to_datetime(d["maturity"], errors="coerce")
    d["code"] = d.code.astype(str).str.zfill(5)
    d["underlying"] = d.underlying.astype(str).str.zfill(5)
    big = d.delta.abs() > 1.5
    d.loc[big, "delta"] = d.loc[big, "delta"] / 100
    d["delta"] = d.delta.clip(-1, 1)
    d = d.dropna(subset=["date"])
    return d[d.date == d.date.max()].copy(), d.date.max()


def stats_of(code):
    p = os.path.join(KL, f"{code}.csv")
    if not os.path.exists(p):
        return None
    try:
        d = pd.read_csv(p)
        col = "adj" if "adj" in d.columns else "px"
        px = d[col].dropna()
        if len(px) < 120:
            return None
        r = px.pct_change().dropna()
        return dict(last=float(px.iloc[-1]),
                    v20=r.tail(20).std() * math.sqrt(252) * 100,
                    v60=r.tail(60).std() * math.sqrt(252) * 100,
                    v120=r.tail(120).std() * math.sqrt(252) * 100)
    except Exception:  # noqa: BLE001
        return None


def main():
    d, day = load_day()
    print("=" * 96)
    print(f"数据日 {day.date()}   {len(d)} 只")
    print("=" * 96)

    # 真实成交价
    d["vwap"] = d.turnover / d.volume.replace(0, np.nan)
    d["px_err"] = (d.close / d.vwap - 1) * 100
    print(f"\n收市价 vs 真实成交均价（VWAP）：")
    print(f"  可用 VWAP {d.vwap.notna().sum()} / {len(d)}")
    e = d.px_err.dropna()
    print(f"  偏差中位 {e.median():+.2f}%   均值 {e.mean():+.2f}%")
    for lo, hi in ((0, 1), (1, 5), (5, 20), (20, 1e9)):
        n = ((e.abs() >= lo) & (e.abs() < hi)).sum()
        print(f"    |偏差| {lo:>2.0f}~{hi if hi<1e8 else 999:>3.0f}% : {n:5d} "
              f"({n/len(e)*100:4.1f}%)")
    big_err = (e.abs() > 20).sum()
    print(f"  → |偏差|>20% 的 {big_err} 只，收市价不可信")

    d["dte"] = (d.maturity - d.date).dt.days
    vm = pd.read_csv(VOLMODEL, dtype={"code": str})
    r2 = dict(zip(vm.code.str.zfill(5), vm.r2_har))
    uni = pd.read_csv(os.path.join(OUT, "universe.csv"), dtype={"code": str})
    uni["code"] = uni.code.str.zfill(5)
    nm = dict(zip(uni.code, uni.name))
    cache = {u: stats_of(u) for u in d.underlying.unique()}
    print(f"\n标的现价/波动可算 {sum(1 for v in cache.values() if v)} / "
          f"{d.underlying.nunique()}")

    rows = []
    for r in d.itertuples():
        s = cache.get(r.underlying)
        if not s or not np.isfinite(r.vwap) or r.vwap <= 0:
            continue
        if not (r.strike > 0 and r.ratio > 0 and r.dte > 0):
            continue
        call = str(r.cp).lower().startswith("call")
        S = s["last"]
        T = r.dte / 365.0
        # 权证价格换算成每股价格
        per_share_vwap = r.vwap * r.ratio
        per_share_close = r.close * r.ratio
        iv_vwap = implied_vol(per_share_vwap, S, r.strike, T, call)
        iv_close = implied_vol(per_share_close, S, r.strike, T, call)
        vmin = min(s["v20"], s["v60"], s["v120"])
        rows.append(dict(
            code=r.code, und=r.underlying, name=nm.get(r.underlying, ""),
            S=S, cp="认购" if call else "认沽", strike=r.strike, dte=r.dte,
            close=r.close, vwap=r.vwap, px_err=r.px_err, ratio=r.ratio,
            iv_hkex=r.iv, iv_vwap=iv_vwap, iv_close=iv_close,
            delta=r.delta, volume=r.volume, out_pct=r.out_pct,
            issuer=r.issuer,
            otm=((r.strike / S - 1) * 100) if call else ((1 - r.strike / S) * 100),
            v20=s["v20"], v60=s["v60"], v120=s["v120"], vmin=vmin,
            r2=r2.get(r.underlying),
        ))
    w = pd.DataFrame(rows)
    w = w[w.iv_vwap.notna()]
    print(f"可反解 IV 的 {len(w)} 只\n")

    # 对比三种 IV
    print("=" * 96)
    print("三种 IV 口径对比（港交所收市价 vs 收市价反解 vs 成交均价反解）")
    print("=" * 96)
    c = w.dropna(subset=["iv_hkex", "iv_vwap"])
    c = c[(c.iv_hkex < 200) & (c.iv_vwap < 200)]
    diff = (c.iv_hkex - c.iv_vwap * 100).abs()
    print(f"  样本 {len(c)}")
    print(f"  港交所 IV 与 VWAP 反解 IV 的中位差 {diff.median():.2f}pp")
    print(f"  |差| > 5pp 的占比 {(diff > 5).mean()*100:.1f}%")
    print(f"  |差| > 15pp 的占比 {(diff > 15).mean()*100:.1f}%")

    # 用 VWAP 口径重算 gap
    w["gap_vwap"] = w.vmin - w.iv_vwap * 100
    w["gap_hkex"] = w.vmin - w.iv_hkex

    base = w[(w.vwap >= 0.03) & (w.delta.abs().between(0.15, 0.85))
             & (w.otm.abs() <= 40) & (w.volume >= 500_000)
             & w.dte.between(30, 200) & w.r2.notna()].copy()
    print(f"\n可交易区间 {len(base)} 只")

    def zs(x):
        sd = x.std(ddof=0)
        return (x - x.mean()) / sd if sd and sd > 0 else x * 0

    base["z_vol"] = zs(base.gap_vwap)
    base["z_pos"] = -zs(base.out_pct)
    base["score"] = base.z_vol + base.z_pos

    print()
    print("=" * 130)
    print("修正后 Top 20（IV 由真实成交均价反解，★ = 波动率可预测 R²>0.2）")
    print("=" * 130)
    top = base.nlargest(20, "score")
    print(f"{'代码':7s}{'标的':13s}{'类':4s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
          f"{'剩':>4s}{'均价':>7s}{'IV均价':>7s}{'IV港':>7s}{'RVmin':>7s}"
          f"{'gap':>7s}{'街货':>6s}{'R²':>5s} 评")
    for r in top.itertuples():
        print(f"{r.code:7s}{str(r.name)[:11]:13s}{r.cp:4s}{r.strike:>8.2f}"
              f"{r.S:>8.2f}{r.otm:>+7.1f}{r.dte:>4d}{r.vwap:>7.3f}"
              f"{r.iv_vwap*100:>6.1f}%{(r.iv_hkex if np.isfinite(r.iv_hkex) else 0):>6.1f}%"
              f"{r.vmin:>6.1f}%{r.gap_vwap:>+6.1f}{r.out_pct:>5.1f}%"
              f"{r.r2:>5.2f} {'★' if r.r2 > 0.2 else ' '}")

    top.to_csv(os.path.join(OUT, "month_picks_vwap.csv"), index=False,
               encoding="utf-8-sig")
    print(f"\n  → out/month_picks_vwap.csv")

    strict = top[(top.r2 > 0.2) & (top.gap_vwap > 0)]
    print()
    print("=" * 96)
    print(f"双重门槛通过：{len(strict)} 只")
    print("=" * 96)
    if len(strict):
        print(strict[["code", "name", "cp", "strike", "S", "dte", "vwap",
                      "iv_vwap", "vmin", "gap_vwap", "out_pct", "r2"]]
              .round(3).to_string(index=False))
    else:
        print("  无")


if __name__ == "__main__":
    main()
