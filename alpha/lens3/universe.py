# -*- coding: utf-8 -*-
"""lens3.universe —— 港股全量标的清单（L1 事实层）。

不做主观筛选，只做**可交易性**过滤，每条都记明过滤理由。
输出 out/universe.csv：code / name / price / turnover / tradable / reason
"""
from __future__ import annotations

from . import dwcore

import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = dwcore.OUT
# 非普通股的代码段
NON_EQUITY_PREFIX = ("80", "81", "82", "83", "84", "85", "86", "87", "88", "89")
NON_EQUITY_KW = ("ETF", "基金", "REIT", "房托", "优先股", "债券", "票据",
                 "权证", "牛熊", "认股", "-R", "-U", "人民币柜台")


def fetch() -> pd.DataFrame:
    import akshare as ak
    d = ak.stock_hk_spot()
    d = d.rename(columns={"代码": "code", "中文名称": "name", "英文名称": "name_en",
                          "最新价": "price", "成交额": "turnover",
                          "涨跌幅": "chg_pct"})
    d["code"] = d["code"].astype(str).str.zfill(5)
    for c in ("price", "turnover", "chg_pct"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    return d[["code", "name", "name_en", "price", "turnover", "chg_pct"]]


def classify(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    reason = pd.Series("", index=d.index)

    non_eq = d.code.str[:2].isin(NON_EQUITY_PREFIX)
    reason[non_eq & (reason == "")] = "非普通股代码段"

    kw = d.name.astype(str).str.contains("|".join(NON_EQUITY_KW), na=False)
    reason[kw & (reason == "")] = "非普通股名称"

    bad_px = d.price.isna() | (d.price <= 0)
    reason[bad_px & (reason == "")] = "无有效报价"

    no_trade = d.turnover.isna() | (d.turnover <= 0)
    reason[no_trade & (reason == "")] = "当日无成交"

    d["reason"] = reason
    d["tradable"] = (reason == "")
    return d


def build(verbose: bool = True) -> pd.DataFrame:
    d = classify(fetch())
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "universe.csv")
    d.to_csv(p, index=False, encoding="utf-8-sig")
    if verbose:
        n = len(d)
        t = int(d.tradable.sum())
        print(f"港股总数 {n}  可交易 {t}  剔除 {n-t}", flush=True)
        print(d[~d.tradable].reason.value_counts().to_string(), flush=True)
        print(f"wrote {p}", flush=True)
    return d


if __name__ == "__main__":
    build()
