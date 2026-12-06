# -*- coding: utf-8 -*-
"""统计原语 —— 全项目唯一实现。

为什么要单独一个模块
------------------
重构前，`payoff` / `boot_ci` / `bets` / `ic_by_day` / 分位切档
在 trend_test / horizon_test / augment_test / winner_profile / verify_v5 /
sweep_full 里各写了一遍（`day_ret` 出现 9 次、`boot` 8 次）。

后果不是「代码丑」，而是**结论不可比**：
    · 同一份数据算出 R = 2.38 / 2.64 / 2.85 / 3.29 四个值，因为面板口径不同
    · `boot_ci` 用「混合所有收益」，`payoff` 用「按日平均」，两个统计量不一致，
      于是出现过 R=2.64 [2.92, 4.58] 这种下界大于点估计的错误

本模块的硬约束
-------------
**点估计与置信区间必须走同一个函数**：两者都基于 `day_stats` 得到的
每日统计量，`summarize` 是唯一的汇总函数，`bootstrap` 只是把它重复调用。

口径
----
· 先按日算 win/lose 均值，再对日**等权**平均 —— 不让权证数量多的日子主导
· 盈亏比 R = 平均盈利 / |平均亏损|，门槛 p* = 1/(R+1)
· 独立下注 = 不同 (标的, h 日块)，块号用全样本日历索引
· 相邻交易日的 h 日窗口重叠，日度观测不独立，区间偏窄（已知局限）
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RET = "ret"


# ---------------------------------------------------------------- 逐日统计

def day_stats(sub: pd.DataFrame, ret_col: str = RET) -> pd.DataFrame:
    """把样本压成「一天一行」的统计量。所有汇总都必须从这里出发。

    返回列：date, win, lose, hit, n, mret, med
    """
    rows = []
    for _d, g in sub.groupby("date"):
        if len(g) < 3:
            continue
        r = g[ret_col].values
        w, l = r[r > 0], r[r <= 0]
        if len(w) < 1 or len(l) < 1:
            continue
        rows.append({"date": _d, "win": w.mean(), "lose": l.mean(),
                     "hit": len(w) / len(g), "n": len(g),
                     "mret": r.mean(), "med": float(np.median(r))})
    if not rows:
        return pd.DataFrame(columns=["date", "win", "lose", "hit", "n",
                                     "mret", "med"])
    return pd.DataFrame(rows)


def summarize(days: pd.DataFrame) -> dict:
    """从 day_stats 的结果汇总。**这是唯一的汇总函数。**"""
    if not len(days):
        return {}
    w, l = days.win.mean(), days.lose.mean()
    if l >= 0 or w <= 0:
        return {}
    R = w / abs(l)
    return {
        "R": R,
        "win": w * 100,
        "lose": l * 100,
        "hit": days.hit.mean() * 100,
        "pstar": 1 / (1 + R) * 100,
        "mret": days.mret.mean() * 100,
        "med": days.med.mean() * 100,
        "days": len(days),
        "n": int(days.n.sum()),
    }


def bootstrap(days: pd.DataFrame, n: int = 2000, seed: int = 7,
              alpha: float = 0.05) -> tuple:
    """按日重采样，给 R 的置信区间。

    关键：每次重采样后都调用 `summarize`，与点估计用同一个函数。
    """
    if len(days) < 8:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    arr = days[["win", "lose"]].values
    Rs = []
    for _ in range(n):
        idx = rng.integers(0, len(arr), len(arr))
        a = arr[idx]
        w, l = a[:, 0].mean(), a[:, 1].mean()
        if l >= 0 or w <= 0:
            continue
        Rs.append(w / abs(l))
    if len(Rs) < 100:
        return (np.nan, np.nan)
    return (float(np.percentile(Rs, 100 * alpha / 2)),
            float(np.percentile(Rs, 100 * (1 - alpha / 2))))


def bets(sub: pd.DataFrame, cal: dict, h: int = 20) -> int:
    """独立下注 = 不同 (标的, h 日块)。

    块号必须用**全样本日历索引**切。用子集内的序号切是错的——
    区制/条件下集的日期不连续，会把相隔 5 天的两次观测算成不同块
    （曾把高波期的 10 个块误算成 5 个）。
    """
    if not len(sub):
        return 0
    blk = sub.date.map(cal) // h
    return int(pd.DataFrame({"u": sub.underlying.values,
                             "b": blk.values}).drop_duplicates().shape[0])


def blocks(sub: pd.DataFrame, cal: dict, h: int = 20) -> int:
    """样本覆盖多少个不同的 h 日块 —— 判断「是不是只靠少数几次事件」。"""
    if not len(sub):
        return 0
    return int((sub.date.map(cal) // h).nunique())


# ---------------------------------------------------------------- 一次性评估

def evaluate(sub: pd.DataFrame, cal: dict | None = None,
             h: int = 20, boot: int = 2000) -> dict:
    """样本 → 一整套指标。调用方不需要再自己拼。

    返回 R / ci / mret / med / hit / pstar / days / n / bets / blocks
    """
    if not len(sub):
        return {}
    days = day_stats(sub)
    s = summarize(days)
    if not s:
        return {}
    lo, hi = bootstrap(days, n=boot)
    s["lo"], s["hi"] = lo, hi
    if cal is not None:
        s["bets"] = bets(sub, cal, h)
        s["blocks"] = blocks(sub, cal, h)
    return s


def compare(base: pd.DataFrame, sub: pd.DataFrame, n: int = 1500,
            seed: int = 11) -> dict:
    """sub 相对 base 的 ΔR 与近似 p 值（按日配对重采样）。

    base 通常是一个更大样本（如规则全集），sub 是它的子集。
    只看两者共同出现的日期，避免日期构成差异污染比较。
    """
    bd = day_stats(base)
    sd = day_stats(sub)
    if not len(bd) or not len(sd):
        return {}
    m = bd.merge(sd, on="date", suffixes=("_b", "_s"))
    if len(m) < 15:
        return {}
    rb = summarize(m[["date", "win_b", "lose_b", "hit_b", "n_b",
                      "mret_b", "med_b"]].rename(
        columns=lambda c: c.replace("_b", "")))
    rs = summarize(m[["date", "win_s", "lose_s", "hit_s", "n_s",
                      "mret_s", "med_s"]].rename(
        columns=lambda c: c.replace("_s", "")))
    if not rb or not rs:
        return {}
    obs = rs["R"] - rb["R"]

    rng = np.random.default_rng(seed)
    arr = m[["win_b", "lose_b", "win_s", "lose_s"]].values
    diffs = []
    for _ in range(n):
        idx = rng.integers(0, len(arr), len(arr))
        a = arr[idx]
        wb, lb, ws, ls = (a[:, 0].mean(), a[:, 1].mean(),
                          a[:, 2].mean(), a[:, 3].mean())
        if lb >= 0 or wb <= 0 or ls >= 0 or ws <= 0:
            continue
        diffs.append(ws / abs(ls) - wb / abs(lb))
    if len(diffs) < 100:
        return {"delta": obs, "p": np.nan}
    d = np.array(diffs)
    sd_ = d.std(ddof=1)
    if sd_ == 0:
        return {"delta": obs, "p": np.nan}
    z = d.mean() / sd_
    return {"delta": obs, "p": 2 * norm_sf(z)}


# ---------------------------------------------------------------- 信号检验

def ic_by_day(d: pd.DataFrame, x: str, y: str = RET,
              by: tuple = ("date",), dedupe: tuple | None = None,
              minn: int = 20) -> pd.Series:
    """逐日秩相关（Spearman = 先排名再算 Pearson，不依赖 scipy）。

    dedupe：若同一个 (date, 标的) 上有多个观测共享同一个 x 值
            （例如用标的动量作 x），必须先去重，否则等于按权证数给标的加权。
            实测这个坑能把高波区的 IC 从 −0.025 变成 +0.0004，方向都变了。
    """
    u = d.dropna(subset=[x, y])
    if dedupe:
        u = u.drop_duplicates(list(dedupe))
    out = []
    for _k, g in u.groupby(list(by)):
        if len(g) < minn or g[x].nunique() < 5:
            continue
        out.append({"k": _k, "ic": g[x].rank().corr(g[y].rank())})
    if not out:
        return pd.Series(dtype=float)
    return pd.DataFrame(out).set_index("k").ic


def ic_stat(s: pd.Series) -> dict:
    """IC 均值、t 值、天数。"""
    s = s.dropna()
    if len(s) < 10:
        return {"ic": np.nan, "t": np.nan, "n": len(s)}
    ic, sd = s.mean(), s.std(ddof=1)
    t = ic / sd * np.sqrt(len(s)) if sd > 0 else np.nan
    return {"ic": ic, "t": t, "n": len(s)}


# ---------------------------------------------------------------- 分层

def strata(d: pd.DataFrame, var: str, n: int = 5,
           by: tuple = ("date",), minn: int = 20) -> pd.Series:
    """当日横截面分档，返回 0..n-1 的档号。

    用 rank(pct=True) 而不是 pd.qcut —— 后者在重复值多的时候会塌缩
    （mom20 那次 Q5 只剩 451 行，Q4 有 18,956 行）。
    NaN 保持 NaN，不参与分档。
    """
    out = pd.Series(np.nan, index=d.index, dtype="float64")
    for _k, g in d.groupby(list(by)):
        if len(g) < minn:
            continue
        out.loc[g.index] = np.floor(g[var].rank(pct=True) * n).clip(0, n - 1)
    return out


def bw_pass(pairs, q: float = 0.10) -> set:
    """Benjamini-Hochberg。pairs = [(name, pval)]，返回通过的 name 集合。"""
    m = len(pairs)
    if m == 0:
        return set()
    s = sorted(pairs, key=lambda x: x[1])
    thr = [q * (i + 1) / m for i in range(m)]
    kmax = -1
    for i, (_name, p) in enumerate(s):
        if p <= thr[i]:
            kmax = i
    return {s[i][0] for i in range(kmax + 1)} if kmax >= 0 else set()


def norm_sf(z: float) -> float:
    """标准正态上尾概率（Abramowitz-Stegun 近似，不依赖 scipy）。"""
    x = abs(z)
    t = 1.0 / (1.0 + 0.2316419 * x)
    poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937
                 + t * (-1.821255978 + t * 1.330274429))))
    p = 0.3989422804014327 * np.exp(-x * x / 2) * poly
    return max(min(p, 1.0), 0.0)
