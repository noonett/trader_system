# -*- coding: utf-8 -*-
"""Black-Scholes —— 全项目唯一实现（向量化）。

为什么要单独一个模块
------------------
重构前有两份：
    dwcore.bs_price / bs_delta / implied_vol   标量版，用 math.*，逐条调用
    options_iv.vec_bs / vec_iv                 向量化版，用 numpy

同一个公式写两遍，就是「点估计和区间各写一遍」那个错误的同一类。
期权链有 1,000 万条合约，标量版跑不动；窝轮的日频筛选只有几千条，
用向量化版没有损失。所以只保留向量化实现，标量调用直接传标量即可。

数值精度
--------
正态 CDF 用 Abramowitz-Stegun 26.2.17 有理近似，绝对误差 < 7.5e-8。
不用 math.erf：对 1,000 万条 × 60 次二分迭代，np.vectorize(math.erf)
等于 12 亿次 Python 调用。

实测与 math.erf 版本对照：
    价格最大绝对差 4.4e-05（标的价格 300 量级，相对误差约 1e-7）
    IV 最大绝对差 1.1e-16

接口约定
--------
    输入标量 → 返回 float（失败返回 np.nan）
    输入数组 → 返回 np.ndarray（失败位置为 np.nan）
"""
from __future__ import annotations

import math

import numpy as np

R_DEFAULT = 0.04


def ncdf(x):
    """标准正态 CDF（向量化，A&S 26.2.17，误差 < 7.5e-8）."""
    x = np.asarray(x, dtype=float)
    t = 1.0 / (1.0 + 0.2316419 * np.abs(x))
    poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937
                 + t * (-1.821255978 + t * 1.330274429))))
    p = 0.3989422804014327 * np.exp(-0.5 * x * x) * poly
    return np.where(x > 0, 1.0 - p, p)


def _cdf1(x: float) -> float:
    """标量正态 CDF（纯 math，不走 numpy）。

    为什么要有这个：`dwcore.prepare()` 对 168 万行逐行调用 implied_vol，
    每次 60 次二分。如果标量路径也走 np.asarray，等于每次调用都构造数组，
    实测会把整条管线从 2 分钟拖到数小时（曾把一个进程跑到 CPU 20,561 秒）。
    数组路径和标量路径必须分开。
    """
    if x > 0:
        t = 1.0 / (1.0 + 0.2316419 * x)
        poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937
                     + t * (-1.821255978 + t * 1.330274429))))
        return 1.0 - 0.3989422804014327 * math.exp(-0.5 * x * x) * poly
    t = 1.0 / (1.0 + 0.2316419 * -x)
    poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937
                 + t * (-1.821255978 + t * 1.330274429))))
    return 0.3989422804014327 * math.exp(-0.5 * x * x) * poly


def _bs1(S: float, K: float, tau: float, sig: float, is_call: bool,
         r: float) -> float:
    """标量欧式价格。"""
    if tau <= 0 or sig <= 0 or S <= 0 or K <= 0:
        return max(S - K, 0.0) if is_call else max(K - S, 0.0)
    sq = sig * math.sqrt(tau)
    d1 = (math.log(S / K) + (r + 0.5 * sig * sig) * tau) / sq
    d2 = d1 - sq
    disc = math.exp(-r * tau)
    if is_call:
        return max(S * _cdf1(d1) - K * disc * _cdf1(d2), 0.0)
    return max(K * disc * _cdf1(-d2) - S * _cdf1(-d1), 0.0)


def _wrap(out, scalar: bool):
    if scalar:
        v = float(np.asarray(out).reshape(()))
        return v
    return out


def bs_price(S, K, tau, sig, is_call, r: float = R_DEFAULT):
    """欧式期权价格（每股）。

    到期或参数非法时退回内在价值 —— 与旧标量版行为一致。
    **标量输入走纯 math 路径**，数组输入走向量化路径。
    """
    if (isinstance(S, (int, float)) and isinstance(K, (int, float))
            and isinstance(tau, (int, float)) and isinstance(sig, (int, float))
            and isinstance(is_call, (bool, np.bool_))):
        return _bs1(float(S), float(K), float(tau), float(sig),
                    bool(is_call), r)
    S, K, tau, sig = (np.asarray(x, dtype=float) for x in (S, K, tau, sig))
    call = np.asarray(is_call, dtype=bool)
    ok = (tau > 0) & (sig > 0) & (S > 0) & (K > 0)
    sq = np.sqrt(np.where(ok, tau, 1.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(np.where(ok, S / K, 1.0))
              + (r + 0.5 * sig ** 2) * tau) / (sig * sq)
    d2 = d1 - sig * sq
    disc = np.exp(-r * np.where(ok, tau, 0.0))
    out = np.where(call,
                   S * ncdf(d1) - K * disc * ncdf(d2),
                   K * disc * ncdf(-d2) - S * ncdf(-d1))
    intr = np.where(call, np.maximum(S - K, 0.0), np.maximum(K - S, 0.0))
    return np.where(ok, np.maximum(out, 0.0), intr)


def bs_delta(S, K, tau, sig, is_call, r: float = R_DEFAULT):
    """BS 的 delta。认购 = N(d1)，认沽 = N(d1) − 1。

    为什么自己算而不用港交所的 delta 字段：
        683,790 个可比样本里，港交所 delta 与本口径的相关系数仅 0.6245，
        绝对误差中位 0.243，71% 的观测误差 >0.10。
    """
    if (isinstance(S, (int, float)) and isinstance(K, (int, float))
            and isinstance(tau, (int, float)) and isinstance(sig, (int, float))):
        if tau <= 0 or sig <= 0 or S <= 0 or K <= 0:
            return float("nan")
        sq = sig * math.sqrt(tau)
        d1 = (math.log(S / K) + (r + 0.5 * sig * sig) * tau) / sq
        return _cdf1(d1) if is_call else _cdf1(d1) - 1.0
    S, K, tau, sig = (np.asarray(x, dtype=float) for x in (S, K, tau, sig))
    call = np.asarray(is_call, dtype=bool)
    ok = (tau > 0) & (sig > 0) & (S > 0) & (K > 0)
    sq = np.sqrt(np.where(ok, tau, 1.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(np.where(ok, S / K, 1.0))
              + (r + 0.5 * sig ** 2) * tau) / (sig * sq)
    return np.where(ok, np.where(call, ncdf(d1), ncdf(d1) - 1.0), np.nan)


def implied_vol(price, S, K, tau, is_call, lo: float = 0.005,
                hi: float = 4.0, iters: int = 60):
    """从每股价格反解 IV。

    **标量走纯 math 二分（快 10 倍以上），数组走向量化二分。**
    这两条路径必须分开：dwcore.prepare 对 168 万行逐行调用，
    标量路径一旦走 numpy 就会把整条管线拖垮。

    单调性：认购在 σ→∞ 时趋向 S，认沽趋向 K·e^(−rT)，
    两者都有限上界且递增，所以二分可用。
    目标价落在 [lo, hi] 可达区间之外时返回 nan。
    """
    if (isinstance(price, (int, float)) and isinstance(S, (int, float))
            and isinstance(K, (int, float)) and isinstance(tau, (int, float))):
        p, s_, k_, t_ = float(price), float(S), float(K), float(tau)
        c = bool(is_call)
        if t_ <= 0 or s_ <= 0 or k_ <= 0 or not math.isfinite(p):
            return float("nan")
        if p < _bs1(s_, k_, t_, lo, c, R_DEFAULT) - 1e-12:
            return float("nan")
        if p > _bs1(s_, k_, t_, hi, c, R_DEFAULT) + 1e-12:
            return float("nan")
        a, b = lo, hi
        for _ in range(iters):
            m = 0.5 * (a + b)
            if _bs1(s_, k_, t_, m, c, R_DEFAULT) < p:
                a = m
            else:
                b = m
        return 0.5 * (a + b)

    price = np.asarray(price, dtype=float)
    S, K, tau = (np.asarray(x, dtype=float) for x in (S, K, tau))
    call = np.asarray(is_call, dtype=bool)
    shape = np.broadcast(price, S, K, tau).shape
    a = np.full(shape, lo, dtype=float)
    b = np.full(shape, hi, dtype=float)
    for _ in range(iters):
        m = 0.5 * (a + b)
        p = bs_price(S, K, tau, m, call)
        under = p < price
        a = np.where(under, m, a)
        b = np.where(under, b, m)
    mid = 0.5 * (a + b)
    p_lo = bs_price(S, K, tau, np.full(shape, lo), call)
    p_hi = bs_price(S, K, tau, np.full(shape, hi), call)
    bad = (~np.isfinite(price)) | (price < p_lo - 1e-12) | (price > p_hi + 1e-12)
    return np.where(bad, np.nan, mid)
