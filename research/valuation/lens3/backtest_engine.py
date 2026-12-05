# -*- coding: utf-8 -*-
"""lens3.backtest_engine —— 因子预测力的统一检验框架。

第一性原理：
    不再问「哪只股票被低估」，而问「指标 F 在时点 t 取值高/低，
    能否预测 t 之后 H 天的收益」。

    任何不能通过这个检验的指标，都不该进入 L3 观点。

纪律（违反任何一条，结论就无效）：
    1) 财务数据按公告滞后生效（LAG_DAYS=90），绝不使用「未来才知道」的财报
    2) 分位只用 t 之前的数据计算
    3) 收益用复权价（adj），PB 用不复权价（px）——两者不可混用
    4) 剔除停牌/无成交导致的零收益
    5) 同时报「含微盘全样本」与「流动性过滤后」两组，避免幸存者偏差

统计口径：
    IC      = 每月横截面上 因子秩 与 前向收益秩 的 Spearman 相关
    IC t 值 = mean(IC) / (std(IC)/sqrt(月数))
    十分位价差 = 最高十分位平均前向收益 − 最低十分位
    阈值规则命中率 = 方向正确比例，附二项检验 p 值
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KL = os.path.join(OUT, "kline_cache")
FH = os.path.join(OUT, "fin_hist")
L2 = os.path.join(OUT, "l2.csv")

HKDCNY = 6.6642 / 7.78
LAG_DAYS = 90
HORIZON = 60                 # 前向收益窗口（自然日）
MIN_PB_OBS = 120             # 算分位至少需要的 PB 观测数
START = "2022-01-01"         # 回测起点


# ---------------------------------------------------------------- 数据装载
def load_prices() -> dict[str, pd.DataFrame]:
    """返回 code -> DataFrame(date, px, adj)。px 不复权（算 PB），adj 复权（算收益）。"""
    out = {}
    if not os.path.isdir(KL):
        return out
    for f in os.listdir(KL):
        if not f.endswith(".csv"):
            continue
        code = f[:-4]
        try:
            d = pd.read_csv(os.path.join(KL, f))
            if len(d) < 250:
                continue
            d["date"] = pd.to_datetime(d["date"])
            if "adj" not in d.columns:
                d["adj"] = d["px"]
            d = d.dropna(subset=["px"]).sort_values("date")
            out[code] = d[["date", "px", "adj"]].reset_index(drop=True)
        except Exception:  # noqa: BLE001
            continue
    return out


def load_financials() -> dict[str, pd.DataFrame]:
    out = {}
    if not os.path.isdir(FH):
        return out
    for f in os.listdir(FH):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            with open(os.path.join(FH, f), encoding="utf-8") as fh:
                rows = json.load(fh)
            if not rows:
                continue
            d = pd.DataFrame(rows)
            d["rd"] = pd.to_datetime(d["rd"])
            d["eff"] = d["rd"] + pd.Timedelta(days=LAG_DAYS)   # 公告滞后生效
            out[code] = d.sort_values("eff").reset_index(drop=True)
        except Exception:  # noqa: BLE001
            continue
    return out


# ---------------------------------------------------------------- 面板构建
def build_panel(prices: dict, fins: dict) -> pd.DataFrame:
    """每只股票算出逐日的 PIT 因子，再抽样到月末。

    返回长表：date, code, px, adj, pb, roe, ocf_sales, net_margin, yoy, pb_pct
    """
    rows = []
    for code, px in prices.items():
        fin = fins.get(code)
        if fin is None or not len(fin):
            continue
        if "bps" not in fin.columns:
            continue                      # 没有每股净资产就无从算 PB
        cols = [c for c in ("bps", "eps", "ocf_sales", "net_margin", "yoy")
                if c in fin.columns]
        m = pd.merge_asof(px, fin[["eff"] + cols].sort_values("eff"),
                          left_on="date", right_on="eff", direction="backward")
        m = m.dropna(subset=["bps"])
        if len(m) < MIN_PB_OBS:
            continue
        # 不同公司的财务字段覆盖不一致，缺的列补 NaN，保证下游列名稳定
        for c in ("eps", "ocf_sales", "net_margin", "yoy"):
            if c not in m.columns:
                m[c] = np.nan
        m = m[m.bps > 0]
        if not len(m):
            continue
        m["pb"] = m.px * HKDCNY / m.bps
        if "eps" in m.columns:
            m["roe"] = m.eps / m.bps * 100
        m = m.sort_values("date").reset_index(drop=True)

        # 与财务无关的价格因子（日频先算好）
        m["mom60"] = m.adj / m.adj.shift(60) - 1
        m["mom20"] = m.adj / m.adj.shift(20) - 1
        m["vol60"] = m.adj.pct_change().rolling(60).std() * math.sqrt(252)

        # —— 只在月末算 PB 分位。
        # 若逐日算，复杂度是 O(天数 × 窗口)，全市场要跑几个小时；
        # 月末只有约 55 个点，只需算这 55 次的滚动分位。
        idx = m["date"].values                    # numpy datetime64
        pbs = m["pb"].values
        me = (m.set_index("date")
               .resample("ME").last()
               .reset_index())
        pct = np.full(len(me), np.nan)
        for k, t in enumerate(me["date"].values):
            i = np.searchsorted(idx, t, side="right")      # 只到当天为止
            if i < MIN_PB_OBS:
                continue
            lo = np.searchsorted(idx, t - np.timedelta64(1825, "D"), side="left")
            win = pbs[lo:i]
            cur = pbs[i - 1]
            if not np.isfinite(cur) or len(win) < MIN_PB_OBS:
                continue
            ok = np.isfinite(win)
            if ok.sum() < MIN_PB_OBS:
                continue
            pct[k] = (win[ok] < cur).mean() * 100
        me["pb_pct"] = pct
        me["code"] = code
        rows.append(me[["date", "code", "px", "adj", "pb", "pb_pct",
                        "roe", "ocf_sales", "net_margin", "yoy",
                        "mom60", "mom20", "vol60"]])
    if not rows:
        return pd.DataFrame()
    return pd.concat(rows, ignore_index=True)


def add_forward_returns(panel: pd.DataFrame, prices: dict) -> pd.DataFrame:
    """给每个 (code, month-end) 加前向 HORIZON 天的复权收益。"""
    fwd = []
    for code, g in panel.groupby("code"):
        px = prices[code].set_index("date")["adj"]
        dates = pd.to_datetime(g.date)
        vals = []
        for t in dates:
            later = px[px.index > t]
            if not len(later):
                vals.append(np.nan)
                continue
            cutoff = t + pd.Timedelta(days=HORIZON)
            win = later[later.index <= cutoff]
            if len(win) < 5:
                vals.append(np.nan)
                continue
            base = px[px.index <= t]
            if not len(base):
                vals.append(np.nan)
                continue
            vals.append(win.iloc[-1] / base.iloc[-1] - 1)
        fwd.extend(vals)
    panel = panel.sort_values(["code", "date"]).copy()
    panel["fwd"] = fwd
    return panel


# ---------------------------------------------------------------- 统计
def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 20:
        return np.nan
    x, y = a[ok], b[ok]
    rx = pd.Series(x).rank().values
    ry = pd.Series(y).rank().values
    if rx.std() == 0 or ry.std() == 0:
        return np.nan
    return float(np.corrcoef(rx, ry)[0, 1])


def ic_series(panel: pd.DataFrame, factor: str, min_n: int = 50) -> pd.Series:
    out = {}
    for d, g in panel.groupby("date"):
        g = g.dropna(subset=[factor, "fwd"])
        if len(g) < min_n:
            continue
        ic = spearman(g[factor].values, g["fwd"].values)
        if np.isfinite(ic):
            out[d] = ic
    return pd.Series(out).sort_index()


def ic_stats(ic: pd.Series) -> dict:
    n = len(ic)
    if n < 6:
        return dict(n=n, mean_ic=np.nan, t=np.nan, pos_ratio=np.nan)
    mean = ic.mean()
    sd = ic.std(ddof=1)
    t = mean / (sd / math.sqrt(n)) if sd > 0 else np.nan
    return dict(n=n, mean_ic=mean, t=t, pos_ratio=(ic > 0).mean())


def decile_spread(panel: pd.DataFrame, factor: str, ascending: bool = True) -> dict:
    """最高十分位减最低十分位的前向收益。ascending=True 表示因子越大越好。"""
    spreads = []
    for d, g in panel.groupby("date"):
        g = g.dropna(subset=[factor, "fwd"])
        if len(g) < 50:
            continue
        try:
            g = g.assign(q=pd.qcut(g[factor], 10, labels=False, duplicates="drop"))
        except Exception:  # noqa: BLE001
            continue
        if g.q.nunique() < 8:
            continue
        top = g[g.q == g.q.max()].fwd.mean()
        bot = g[g.q == g.q.min()].fwd.mean()
        spreads.append((top - bot) if ascending else (bot - top))
    s = pd.Series(spreads)
    if len(s) < 6:
        return dict(n=0, mean=np.nan, t=np.nan)
    t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s))) if s.std(ddof=1) > 0 else np.nan
    return dict(n=len(s), mean=s.mean(), t=t)


def binom_p(k: int, n: int, p0: float = 0.5) -> float:
    """单尾二项检验：观察 k 次成功 / n 次，原假设概率 p0。"""
    if n == 0:
        return np.nan
    # 正态近似足够（n 都很大）
    z = (k - n * p0) / math.sqrt(n * p0 * (1 - p0))
    return 0.5 * (1 - math.erf(z / math.sqrt(2)))
