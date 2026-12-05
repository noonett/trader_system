# -*- coding: utf-8 -*-
"""港股权证研究 v2 —— 从数据源头重建，不用报价当成交价。

为什么必须重建（而不是打补丁）：
    上一版全部建立在港交所的 Closing Price 上。
    事后发现该字段是「收市报价」，不是成交价：
        866,339 条观测里 19.25% 落在当日 [最低, 最高] 之外；
        当日 6,523 只中，收市价与真实成交均价偏差中位 −3.61%，
        53.6% 偏差 5~20%，7.0% 偏差超 20%。
    报价系统性低于成交价 → IV 被系统性低估 → 所有标的看起来都更便宜。
    下游的回测、筛选、排序全部继承了这个偏差。

重建的三条第一性原理：

    ① 价格只用真实成交价
       可验证的成交价 = 成交额 / 成交量（VWAP）。
       这是当日全部成交的真实现金流加权均价，不需要任何假设。
       港交所的 buy_px / sell_px（发行商买入/卖出均价）可作交叉校验。
       Closing Price 只作参考，不参与任何计算。

    ② IV 自己算，不用港交所字段
       实测 15823（2026-12-04）：
           成交均价 0.0458 → 反解 IV 71.9%
           收市报价 0.0700 → 反解 IV 92.1%
           港交所报告值    → 67.95%
       三个数互不相符，港交所的 IV 方法论无法还原，因此不可用。

    ③ 买卖两端都用同一口径
       回测的入场价与出场价都必须用 VWAP，
       否则「买入用报价、卖出用成交价」会凭空造出收益。

附加的现实约束（必须与结果一起报告）：
    我拿不到买卖盘报价，只能用 VWAP 近似。
    真实成交会吃价差，因此任何回测结果都是上限。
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
DW = os.path.join(OUT, "hkex_dw")
KL = os.path.join(OUT, "kline_cache")

R = 0.04                 # 无风险利率
HORIZON = 20             # 前向收益的交易日数
MIN_VOLUME = 200_000     # 当日最少成交张数
MIN_PRICE = 0.03         # 最低权证价格（低于此价 1 格价差占比 >3%）

# 港交所列索引 → 字段名
COLS = {0: "code", 3: "date", 4: "buy_n", 5: "buy_px", 6: "sell_n",
        7: "sell_px", 8: "outstanding", 9: "out_pct", 10: "issue_size",
        11: "delta", 12: "iv_hkex", 14: "high", 15: "low", 16: "close",
        17: "volume", 18: "turnover", 19: "issuer", 20: "underlying",
        21: "cp", 25: "list_date", 27: "maturity", 29: "strike", 30: "ratio"}


# ---------------------------------------------------------------- 定价

def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(S, K, T, sig, is_call, r=R) -> float:
    """每股期权价值。"""
    if T <= 0 or sig <= 0 or S <= 0 or K <= 0:
        return max(S - K, 0.0) if is_call else max(K - S, 0.0)
    sq = sig * math.sqrt(T)
    d1 = (math.log(S / K) + (r + sig * sig / 2.0) * T) / sq
    d2 = d1 - sq
    if is_call:
        return S * _ncdf(d1) - K * math.exp(-r * T) * _ncdf(d2)
    return K * math.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1)


def implied_vol(price_per_share, S, K, T, is_call,
                lo=0.005, hi=4.0, iters=50):
    """从每股价格反解 IV。

    单调性说明：认购在 σ→∞ 时趋向 S；认沽趋向 K·e^(−rT)。
    两者都有限上界且单调递增，因此在 [lo, hi] 上可用二分。
    只有当目标价超出可达区间（低于内在价值或高于上界）时才返回 None。
    """
    if T <= 0 or S <= 0 or K <= 0:
        return None
    intr = max(S - K, 0.0) if is_call else max(K - S, 0.0)
    if price_per_share < intr - 1e-9:
        return None
    if bs_price(S, K, T, hi, is_call) < price_per_share:
        return None                       # 超出可解释区间
    a, b = lo, hi
    if bs_price(S, K, T, a, is_call) >= price_per_share:
        return a
    for _ in range(iters):
        m = 0.5 * (a + b)
        if bs_price(S, K, T, m, is_call) < price_per_share:
            a = m
        else:
            b = m
    return 0.5 * (a + b)


# ---------------------------------------------------------------- 数据

BASE = "https://www.hkex.com.hk/eng/dwrc/download/"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
       "Referer": "https://www.hkex.com.hk/eng/dwrc/download/dnfile.asp"}


def ensure_zip(month: int) -> bool:
    """确保本地有该月的 zip。缺则从港交所下载。

    数据层必须能自给自足：脚本应当可以从零重建全部输入，
    而不是依赖之前某次运行残留的文件。
    """
    p = os.path.join(DW, f"{month:02d}.zip")
    if os.path.exists(p) and os.path.getsize(p) > 100_000:
        return True
    import requests
    url = f"{BASE}{month:02d}.zip"
    for _ in range(3):
        try:
            r = requests.get(url, headers=HDR, timeout=180,
                             proxies={"http": None, "https": None})
            if r.status_code == 200 and r.content[:2] == b"PK":
                os.makedirs(DW, exist_ok=True)
                with open(p, "wb") as f:
                    f.write(r.content)
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def parse_month(month: int) -> pd.DataFrame | None:
    if not ensure_zip(month):
        return None
    p = os.path.join(DW, f"{month:02d}.zip")
    z = zipfile.ZipFile(p)
    raw = z.read(z.namelist()[0]).decode("big5", "ignore")
    rows = re.findall(r"<tr>(.*?)</tr>", raw, flags=re.S | re.I)
    recs = []
    for r in rows[2:]:
        c = [re.sub(r"<[^>]+>", "", x).strip()
             for x in re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S | re.I)]
        if len(c) < 31:
            continue
        recs.append({v: c[k] for k, v in COLS.items()})
    if not recs:
        return None
    d = pd.DataFrame(recs)
    for c in ("buy_n", "buy_px", "sell_n", "sell_px", "outstanding",
              "out_pct", "issue_size", "delta", "iv_hkex", "high", "low",
              "close", "volume", "turnover", "strike", "ratio"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d["maturity"] = pd.to_datetime(d["maturity"], errors="coerce")
    d["code"] = d.code.astype(str).str.zfill(5)
    d["underlying"] = d.underlying.astype(str).str.zfill(5)
    return d.dropna(subset=["date"])


def build_panel() -> pd.DataFrame:
    """解析全部月份，算出 VWAP 与自算 IV。"""
    cache = os.path.join(OUT, "panel_v2.pkl")
    if os.path.exists(cache):
        print("  读取已缓存面板…", flush=True)
        return pd.read_pickle(cache)

    parts = []
    for m in range(1, 13):
        d = parse_month(m)
        if d is not None and len(d):
            parts.append(d)
            print(f"  {m:02d} 月 {len(d):7d} 行  "
                  f"{d.date.nunique()} 天", flush=True)
    p = pd.concat(parts, ignore_index=True)
    p = p.drop_duplicates(subset=["code", "date"])

    # 真实成交价
    p["vwap"] = p.turnover / p.volume.replace(0, np.nan)
    # 发行商成交均价（交叉校验用）
    p["mkt_px"] = p[["buy_px", "sell_px"]].abs().mean(axis=1)

    # 价格合理性：VWAP 必须落在当日区间附近
    p["px_ok"] = p.vwap.between(p.low * 0.90, p.high * 1.10)
    # 报价与成交价偏差
    p["quote_err"] = (p.close / p.vwap - 1) * 100

    # Delta 规范化：不同发行商分别用小数与百分数
    big = p.delta.abs() > 1.5
    p.loc[big, "delta"] = p.loc[big, "delta"] / 100
    p["delta"] = p.delta.clip(-1, 1)

    p["dte"] = (p.maturity - p.date).dt.days
    p.to_pickle(cache)
    print(f"  合计 {len(p):,} 行 → 缓存 panel_v2.pkl")
    return p


# ---------------------------------------------------------------- 标的波动

def underlying_vols() -> pd.DataFrame:
    cache = os.path.join(OUT, "uv_v2.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    rows = []
    for f in os.listdir(KL):
        if not f.endswith(".csv"):
            continue
        try:
            d = pd.read_csv(os.path.join(KL, f))
            col = "adj" if "adj" in d.columns else "px"
            s = d.dropna(subset=[col]).copy()
            if len(s) < 130:
                continue
            s["date"] = pd.to_datetime(s["date"])
            s = s.sort_values("date").set_index("date")[col]
            r = s.pct_change()
            mm = pd.DataFrame({
                "rv20": r.rolling(20).std() * math.sqrt(252) * 100,
                "rv60": r.rolling(60).std() * math.sqrt(252) * 100,
                "rv120": r.rolling(120).std() * math.sqrt(252) * 100,
            })
            mm["underlying"] = f[:-4]
            mm["S"] = s
            rows.append(mm.reset_index())
        except Exception:  # noqa: BLE001
            continue
    uv = pd.concat(rows, ignore_index=True)
    uv.to_pickle(cache)
    return uv


# ---------------------------------------------------------------- 主流程

def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """合并标的波动、计算自算 IV 与 gap。"""
    uv = underlying_vols()
    d = df.merge(uv, on=["underlying", "date"], how="inner")
    d = d[d.vwap.notna() & (d.vwap > 0) & d.px_ok]
    d = d[d.strike > 0]
    d = d[d.ratio > 0]
    d = d[d.dte > 0]
    d["vmin"] = d[["rv20", "rv60", "rv120"]].min(axis=1)

    is_call = d.cp.str.lower().str.startswith("call")
    iv = np.full(len(d), np.nan)
    T = (d.dte / 365.0).values
    S = d.S.values
    K = d.strike.values
    px = (d.vwap * d.ratio).values
    ic = is_call.values
    for i in range(len(d)):
        if not (np.isfinite(px[i]) and np.isfinite(S[i])
                and np.isfinite(K[i]) and np.isfinite(T[i])):
            continue
        iv[i] = implied_vol(px[i], S[i], K[i], T[i], bool(ic[i])) or np.nan
    d["iv"] = iv * 100
    d["gap"] = d.vmin - d.iv
    return d


def main():
    print("=" * 88)
    print("第一步：解析全部月份")
    print("=" * 88)
    p = build_panel()
    print(f"  {len(p):,} 行   {p.code.nunique():,} 只   "
          f"{p.date.nunique()} 天   {p.underlying.nunique()} 标的")

    print()
    print("=" * 88)
    print("第二步：价格口径诊断")
    print("=" * 88)
    v = p[p.volume > 0]
    print(f"  有成交的观测           {len(v):,}")
    print(f"  可算 VWAP              {v.vwap.notna().sum():,} "
          f"({v.vwap.notna().mean()*100:.0f}%)")
    print(f"  VWAP 落在当日区间内     {v.px_ok.sum():,} "
          f"({v.px_ok.mean()*100:.0f}%)")
    print(f"  收市报价落在区间内      "
          f"{v.close.between(v.low*0.999, v.high*1.001).mean()*100:.1f}%")
    q = v.quote_err.dropna()
    print(f"  报价 vs 成交价偏差      中位 {q.median():+.2f}%  "
          f"|偏差|>20% 占 {(q.abs()>20).mean()*100:.1f}%")
    # 发行商均价与 VWAP 的一致性（独立校验）
    m = v[v.mkt_px.notna() & v.vwap.notna()]
    if len(m):
        e = ((m.mkt_px / m.vwap - 1) * 100).dropna()
        print(f"  发行商均价 vs VWAP      中位偏差 {e.median():+.2f}%  "
              f"（若接近 0 则 VWAP 可信）")

    print()
    print("=" * 88)
    print("第三步：自算 IV 与港交所 IV 的差异")
    print("=" * 88)
    d = prepare(p)
    print(f"  可算 IV 的观测 {d.iv.notna().sum():,} / {len(d):,}")
    c = d.dropna(subset=["iv", "iv_hkex"])
    c = c[(c.iv_hkex > 1) & (c.iv_hkex < 300) & (c.iv < 300)]
    diff = (c.iv - c.iv_hkex).abs()
    print(f"  两者都有值 {len(c):,}")
    print(f"  |差| 中位 {diff.median():.2f}pp   均值 {diff.mean():.2f}pp")
    for t in (5, 15, 30):
        print(f"  |差| > {t:2d}pp 占比 {(diff > t).mean()*100:5.1f}%")

    # 前向收益
    print()
    print("=" * 88)
    print("第四步：回测（买卖两端都用 VWAP）")
    print("=" * 88)
    d = d.sort_values(["code", "date"])
    d["ret_fwd"] = d.groupby("code")["vwap"].shift(-HORIZON) / d.vwap - 1
    b = d.dropna(subset=["ret_fwd", "gap", "delta"])
    b = b[b.ret_fwd.between(-0.99, 20)]
    b = b[(b.vwap >= MIN_PRICE) & (b.volume >= MIN_VOLUME)
          & b.delta.abs().between(0.15, 0.85) & (b.dte >= 25)]
    print(f"  样本 {len(b):,} 行  {b.code.nunique():,} 只  "
          f"{b.date.nunique()} 天\n")
    if not len(b):
        print("  无样本")
        return

    # 分组
    rows = []
    for dt, g in b.groupby("date"):
        if len(g) < 150:
            continue
        try:
            g = g.assign(q=pd.qcut(g.gap, 5, labels=False, duplicates="drop"))
        except Exception:  # noqa: BLE001
            continue
        if g.q.nunique() < 5:
            continue
        for q in range(5):
            s = g[g.q == q]
            if len(s):
                rows.append(dict(date=dt, q=q, ret=s.ret_fwd.mean()))
    R5 = pd.DataFrame(rows)
    if len(R5):
        piv = R5.pivot_table(index="date", columns="q", values="ret").dropna()
        print("  按 gap 分五组（Q1 = IV 最贵，Q5 = IV 最便宜）：")
        print(f"  {'组':5s}{'20日均':>10s}{'中位':>10s}{'正收益占比':>11s}")
        for q in piv.columns:
            s = piv[q]
            print(f"  Q{int(q)+1:<4d}{s.mean()*100:>9.2f}%{s.median()*100:>9.2f}%"
                  f"{(s>0).mean()*100:>10.0f}%")
        if 0 in piv.columns and 4 in piv.columns:
            sp = piv[4] - piv[0]
            t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp)))
            print(f"\n  Q5 − Q1 = {sp.mean()*100:+.2f}%   t = {t:+.2f}   "
                  f"天数 {len(sp)}")

    # 组合
    print()
    print("  可执行组合（每次买 gap 最高 10%，等权）：")
    pr = []
    for dt, g in b.groupby("date"):
        if len(g) < 150:
            continue
        n = max(int(len(g) * 0.10), 15)
        pr.append(dict(date=dt, n=n,
                       top=g.nlargest(n, "gap").ret_fwd.mean(),
                       bot=g.nsmallest(n, "gap").ret_fwd.mean(),
                       allm=g.ret_fwd.mean()))
    P = pd.DataFrame(pr).dropna()
    if len(P):
        print(f"  调仓日 {len(P)}  持仓中位 {P.n.median():.0f} 只")
        for c_, lb in (("top", "买最便宜10%"), ("allm", "全体"),
                       ("bot", "买最贵10%")):
            s = P[c_]
            ann = ((1 + s.mean()) ** (252 / HORIZON) - 1) * 100
            print(f"    {lb:14s} 20日均 {s.mean()*100:+7.2f}%  "
                  f"年化 {ann:+8.1f}%  正收益 {(s>0).sum()}/{len(s)}")
        sp = P.top - P.bot
        t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp)))
        print(f"    多空 {sp.mean()*100:+.2f}%  t = {t:+.2f}")

        print()
        print("  成本敏感性：")
        g0 = P.top.mean()
        for one in (0.0, 0.005, 0.01, 0.015, 0.02):
            net = g0 - one * 2
            ann = ((1 + net) ** (252 / HORIZON) - 1) * 100 if net > -1 else -100
            print(f"    单边 {one*100:4.1f}%  →  净20日 {net*100:+6.2f}%  "
                  f"净年化 {ann:+7.1f}%")

        print()
        print("  按月：")
        P["month"] = pd.to_datetime(P.date).dt.to_period("M")
        gg = P.groupby("month").agg(n=("top", "count"),
                                    top=("top", "mean"),
                                    allm=("allm", "mean"))
        gg["top%"] = gg.top * 100
        gg["all%"] = gg.allm * 100
        print(gg[["n", "top%", "all%"]].round(2).to_string())
        print(f"    正收益月份 {(gg['top%']>0).sum()}/{len(gg)}")

    b.to_pickle(os.path.join(OUT, "bt_v2.pkl"))
    print(f"\n  样本已存 out/bt_v2.pkl")


if __name__ == "__main__":
    main()
