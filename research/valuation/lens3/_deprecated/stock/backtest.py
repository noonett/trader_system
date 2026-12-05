# -*- coding: utf-8 -*-
"""lens3.backtest —— 对 R1/R2 做 walk-forward 历史回测。

不看未来：每个观察时点 t 的分位，只用 t 之前的数据算。

流程：
    1) 取每个标的的日线 + 年度 BPS/EPS（带本地缓存）
    2) 构造 PB(t) = price(t) * HKDCNY / BPS(当时可得)
    3) 在每个月初，用**过去 5 年**的 PB 分布算 t 时刻的分位
    4) 应用 R1/R2 → 记录信号
    5) 统计 60 日前向收益的方向命中率

用法：
    python -m lens3.backtest            # 全量
    python -m lens3.backtest --limit 8  # 只跑前 8 只（快速验证）
"""
from __future__ import annotations

import os
import sys
import time

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import data as D  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
CACHE = os.path.join(OUT, "kline_cache")
LOOKBACK = pd.Timedelta(days=365 * 5)
FWD = 60          # 前向窗口（自然日）
MIN_HIST = 400    # 分位至少需要的观测数


def get_kline(code: str) -> pd.DataFrame | None:
    """带本地缓存 —— 行情源(WAF/限流)不可靠，抓到一次就存下来。"""
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, f"{code}.csv")
    if os.path.exists(p):
        d = pd.read_csv(p)
        if len(d) > 200:
            d["date"] = pd.to_datetime(d["date"])
            return d
    d = D.l1_kline(code)
    if d is None or len(d) < 200:
        return None
    d = d.copy()
    d["date"] = pd.to_datetime(d["date"])
    d.to_csv(p, index=False, encoding="utf-8-sig")
    time.sleep(0.5)
    return d


def series_for(code: str) -> pd.DataFrame | None:
    px = get_kline(code)
    fn = D.l1_annual(code)
    if px is None or fn is None or len(fn) < 3:
        return None
    fn = fn.assign(eff=fn.rd + D.LAG)
    m = pd.merge_asof(px.sort_values("date"), fn[["eff", "bps", "eps"]],
                      left_on="date", right_on="eff", direction="backward")
    m = m.dropna(subset=["bps"]).copy()
    m["pb"] = m.px * D.HKDCNY / m.bps
    m["roe"] = (m.eps / m.bps * 100).where(m.eps.notna())
    return m[["date", "px", "pb", "roe"]]


def rule(pct: float, roe: float):
    if pct < 10 and roe > 10:
        return "up"
    if pct > 60 and roe < 5:
        return "down"
    return None


def run(limit: int | None = None) -> pd.DataFrame:
    codes = list(D.UNIVERSE) if not limit else list(D.UNIVERSE)[:limit]
    sigs = []
    for i, code in enumerate(codes, 1):
        s = series_for(code)
        if s is None or len(s) < MIN_HIST:
            print(f"  skip {code}（数据不足）", flush=True)
            continue
        s = s.reset_index(drop=True)
        # 月末观测点
        s["ym"] = s.date.dt.to_period("M")
        obs = s.groupby("ym").tail(1)
        for _, row in obs.iterrows():
            t = row["date"]
            hist = s[(s.date <= t) & (s.date > t - LOOKBACK)]
            if len(hist) < MIN_HIST or pd.isna(row["roe"]):
                continue
            pct = float((hist.pb < row["pb"]).mean() * 100)
            d = rule(pct, float(row["roe"]))
            if d is None:
                continue
            fwd = s[(s.date > t) & (s.date <= t + pd.Timedelta(days=FWD))]
            if len(fwd) < 5:
                continue
            ret = (fwd.px.iloc[-1] / row["px"] - 1) * 100
            sigs.append(dict(code=code, name=D.UNIVERSE[code][0], date=t.date(),
                             direction=d, pb_pct=round(pct, 1),
                             roe=round(float(row["roe"]), 2),
                             fwd_ret=round(ret, 2),
                             hit=(ret > 0) if d == "up" else (ret < 0)))
        if i % 10 == 0:
            print(f"  {i}/{len(codes)}  signals={len(sigs)}", flush=True)

    df = pd.DataFrame(sigs)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "rule_backtest.csv")
    df.to_csv(path, index=False, encoding="utf-8-sig")

    print()
    print("=" * 66)
    if not len(df):
        print("无信号")
        return df
    print(f"样本 {len(df)}  区间 {df.date.min()} ~ {df.date.max()}")
    print("=" * 66)
    for grp, g in df.groupby("direction"):
        print(f"  {grp:5s}  n={len(g):4d}  命中率 {g.hit.mean()*100:5.1f}%  "
              f"平均收益 {g.fwd_ret.mean():+6.2f}%  中位 {g.fwd_ret.median():+6.2f}%")
    print()
    print(f"  合计命中率 {df.hit.mean()*100:.1f}%  （50% = 抛硬币）")
    # 按年看稳定性
    df["year"] = pd.to_datetime(df.date).dt.year
    by = df.groupby("year").hit.agg(["count", "mean"])
    print()
    print("  逐年命中率：")
    for y, r in by.iterrows():
        print(f"    {y}  n={int(r['count']):4d}  {r['mean']*100:5.1f}%")
    print("=" * 66)
    print(f"[saved] {path}")
    return df


if __name__ == "__main__":
    lim = None
    if "--limit" in sys.argv:
        lim = int(sys.argv[sys.argv.index("--limit") + 1])
    run(lim)
