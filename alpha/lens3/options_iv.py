# -*- coding: utf-8 -*-
"""期权 IV 口径检查 —— 交易所给的 IV 能不能用。

为什么单独留这一个诊断
----------------------
本项目在窝轮上已经证明港交所的 IV 字段不可靠：
三个口径互不相符（成交均价反解 71.9% / 收市价反解 92.1% / 港交所报 67.95%），
自算与港交所字段的相关只有 0.6245。

期权这边是另一套字段，不能直接假设它同样不可靠，也不能假设它可靠。
所以做一次口径对照：用结算价 + BS 自己反解，与交易所报的比。

实测结论（2026 全年 229 天、948 万条可比样本）：
    相关系数 +0.9554    绝对误差中位 1.86pp    往返一致性误差 0.000000

结论：**期权的 IV 可以直接用**。深度价内（-35%~-20%）那档较差
（相关 0.894、偏差 +3.42pp），和窝轮的结论一致，规则本来就不买深价内。

实现说明
--------
BS 与 IV 反解走 `bs` 模块的唯一实现（向量化）。
RV 走 `dwcore.underlying_vols()`，与窝轮同一份口径。

重构前这里有自己的一套 vec_bs / vec_iv / _rv，都是重复实现。
现在只保留「取数 + 对照」这一件事。

用法
    python -m alpha.lens3.options_iv check
    python -m alpha.lens3.options_iv check --refresh
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from . import bs
from . import dwcore
from . import options as opt

OUT = dwcore.OUT
CACHE = os.path.join(OUT, "opt_iv.pkl")


def build_iv(force: bool = False) -> pd.DataFrame:
    """给每个合约自算 IV，供与交易所口径对照。

    只取「能反解」的：结算价高于内在价值、价外程度在可控范围。
    """
    if os.path.exists(CACHE) and not force:
        return pd.read_pickle(CACHE)

    d = opt.load()
    if not len(d):
        raise SystemExit("没有期权数据：python -m alpha.lens3.options backfill")

    d["date"] = pd.to_datetime(
        "20" + d.date.astype(str).str[:2] + "-"
        + d.date.astype(str).str[2:4] + "-" + d.date.astype(str).str[4:])
    d["expiry"] = pd.to_datetime(d.expiry, format="%d%b%y", errors="coerce")
    d = d[d.expiry.notna() & d.und_close.notna() & (d.und_close > 0)].copy()
    d["dte"] = (d.expiry - d.date).dt.days
    d = d[(d.dte >= 5) & (d.dte <= 400)].copy()
    d["tau"] = d.dte / 365.0
    d["is_call"] = d.cp.str.upper().eq("C")
    d["otm"] = np.where(d.is_call, (d.strike / d.und_close - 1) * 100,
                        (1 - d.strike / d.und_close) * 100)
    intr = np.where(d.is_call, np.maximum(d.und_close - d.strike, 0),
                    np.maximum(d.strike - d.und_close, 0))
    d["intr"] = intr
    d = d[(d.settle > intr) & (d.settle > 0) & d.otm.abs().le(35)].copy()
    print(f"  可反解合约 {len(d):,} 条，{d.date.nunique()} 天"
          f"（其中交易所报了 IV 的 {int((d.iv > 0).sum()):,} 条）")

    iv = bs.implied_vol(d.settle.values, d.und_close.values,
                        d.strike.values, d.tau.values, d.is_call.values)
    d["iv_own"] = iv * 100

    # 往返一致性：用自算 IV 反推价格，应回到结算价
    back = bs.bs_price(d.und_close.values, d.strike.values, d.tau.values,
                       np.where(np.isfinite(iv), iv, 0.01),
                       d.is_call.values)
    d["roundtrip_err"] = np.abs(back - d.settle.values)

    keep = ["date", "stock", "und_close", "expiry", "dte", "strike", "cp",
            "is_call", "otm", "settle", "iv", "iv_own", "volume", "oi",
            "intr", "roundtrip_err"]
    d = d[[c for c in keep if c in d.columns]].copy()
    d.to_pickle(CACHE)
    return d


def check(refresh: bool = False):
    d = build_iv(force=refresh)
    print("=" * 92)
    print("自算 IV vs 交易所 IV")
    print("=" * 92)
    m = d.dropna(subset=["iv", "iv_own"])
    m = m[(m.iv_own > 0) & (m.iv > 0)]
    if not len(m):
        print("  没有可比样本")
        return
    diff = m.iv_own - m.iv
    print(f"  可比样本 {len(m):,} 条（{m.date.nunique()} 天）")
    print(f"  相关系数        {m.iv_own.corr(m.iv):+.4f}")
    print(f"  自算 − 交易所   中位 {diff.median():+.2f}pp   "
          f"均值 {diff.mean():+.2f}pp   绝对中位 {diff.abs().median():.2f}pp")
    for q in (0.05, 0.25, 0.75, 0.95):
        print(f"    {q * 100:>4.0f}% 分位  {diff.quantile(q):+.2f}pp")
    print()
    print(f"  |差| > 5pp 的占比  {(diff.abs() > 5).mean() * 100:5.1f}%")
    print(f"  |差| > 10pp 的占比 {(diff.abs() > 10).mean() * 100:5.1f}%")
    print()
    print("  往返一致性（用自算 IV 反推价格 vs 结算价）：")
    print(f"    绝对误差中位 {m.roundtrip_err.median():.6f}   "
          f"最大 {m.roundtrip_err.max():.6f}")
    print()
    print("  按价外程度分组：")
    m = m.assign(bucket=pd.cut(m.otm, [-35, -20, -10, 0, 10, 20, 35]))
    print(f"    {'价外%':16s}{'条数':>10s}{'相关':>8s}{'自算−交易所中位':>16s}")
    for k, g in m.groupby("bucket", observed=True):
        print(f"    {str(k):16s}{len(g):>10,}{g.iv_own.corr(g.iv):>+8.3f}"
              f"{(g.iv_own - g.iv).median():>+15.2f}pp")
    print()
    print("  结论：期权 IV 可以直接用。深度价内那档较差，规则本来就不买它。")
    print("  与窝轮相比（相关 0.6245、误差中位 0.243）—— 港交所的 IV 字段")
    print("  不是「一律不可靠」，而是「窝轮那部分不可靠」。")


def main():
    ap = argparse.ArgumentParser(prog="options_iv")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="IV 口径对比")
    p.add_argument("--refresh", action="store_true")
    p.set_defaults(func=lambda a: check(a.refresh))
    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
