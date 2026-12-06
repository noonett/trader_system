# -*- coding: utf-8 -*-
"""港股股票期权数据 —— 港交所每日市场报告（免费）。

为什么单独一个模块
------------------
窝轮用港交所 DWRC 的月度 zip（`NN.zip`）。
这条路的正确 URL 形态是 `{month:02d}.zip`；2026-12-06 曾因探测旧形态
（`DW2026MM.zip`）而误报 403，实际从未中断。
本模块走的是港交所的**统计报告路径**：

    https://www.hkex.com.hk/eng/stat/dmstat/dayrpt/dqeYYMMDD.zip

每个交易日一个约 1 MB 的 zip，解压后是一份 5.5 MB 的 CSV，
含**全部股票期权合约的完整链**：每个 (到期日, 行权价, 认购/认沽) 的
开盘价、最高、最低、结算价、变动、**IV%**、成交量、**未平仓合约**，
以及每张标的当日的收盘价。

实测 2026-12-04：104,005 行、约 140 个期权类别，合计 848,072 张成交、
19,571,706 张未平仓——与港交所公布的「股票期权日均 89.7 万张」一致。

免费归档深度：约 12 个月（与 DWRC 相同）。2025-12-04 可下，2025-04-01 已 404。

与窝轮相比
----------
    标的数     133（窝轮 305）
    定价方     交易所撮合（窝轮是发行商，有利益冲突）
    数据       免费 12 个月（窝轮那条路也一直可用）
    盘口       需行情商（两者都要）
    合约乘数   一手 = 正股手数，门槛比窝轮高

用法
    python -m alpha.lens3.options fetch           抓最近若干个交易日
    python -m alpha.lens3.options fetch --day 261204
    python -m alpha.lens3.options backfill        回补到 12 个月前
    python -m alpha.lens3.options load            看已抓数据的概况
"""
from __future__ import annotations

import argparse
import io
import os
import re
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from . import dwcore

OUT = os.path.join(dwcore.OUT, "opt")
BASE = "https://www.hkex.com.hk/eng/stat/dmstat/dayrpt/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

COLS = ["date", "klass", "name", "stock", "und_close", "expiry", "strike",
        "cp", "open", "high", "low", "settle", "chg", "iv",
        "volume", "oi"]


# ---------------------------------------------------------------- 解析

def _num(x: str) -> float:
    x = x.strip().replace(",", "")
    if x in ("", "-", "+", "N/A"):
        return np.nan
    try:
        return float(x)
    except ValueError:
        return np.nan


def _split(line: str) -> list:
    """按逗号切，去掉引号。数据行没有引号，标题行有。"""
    parts = []
    buf, q = [], False
    for ch in line:
        if ch == '"':
            q = not q
        elif ch == "," and not q:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p.strip() for p in parts]


def parse(csv_text: str, day: str) -> pd.DataFrame:
    """把一天的报告 CSV 解析成 tidy 表。

    结构（实测）：
        标题若干行
        "HKATS CODE","UNDERLYING STOCK",,"TOTAL","CALLS","PUTS",...
        A50,X ISHARES A50,(02823),64,16,48,7406,...
        ...
        "CONTRACT",,,"OPENING PRICE#",...
        (空行)
        "CLASS A50 - X ISHARES A50",,,"CLOSING PRICE HK$  14.370"
        (空行)
        30DEC26,9.00,C,0.00,0.00,0.00,5.39,-0.21,0,0,0,0
        ...
    """
    lines = csv_text.split("\n")
    # ① 从汇总段拿 class → 正股代码
    code_of = {}
    for ln in lines[:400]:
        if "HKATS CODE" in ln:
            continue
        p = _split(ln)
        if len(p) >= 3 and re.fullmatch(r"[A-Z0-9]{1,10}", p[0] or ""):
            m = re.search(r"\((\d{5})\)", p[2] or "")
            if m:
                code_of[p[0]] = m.group(1)

    # ② 逐块解析合约明细
    rows = []
    klass = name = None
    und_close = np.nan
    in_detail = False
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith('"CONTRACT"'):
            in_detail = True
            continue
        if not in_detail:
            continue
        if s.startswith('"CLASS'):
            p = _split(s)
            head = p[0].replace("CLASS", "", 1).strip()
            if " - " in head:
                klass, name = head.split(" - ", 1)
            else:
                klass, name = head, ""
            klass = klass.strip()
            name = name.strip()
            m = re.search(r"CLOSING PRICE\s+\S*\s*([\d.,]+)", s)
            und_close = _num(m.group(1)) if m else np.nan
            continue
        if s.startswith('"ALL CONTRACTS'):
            break
        p = _split(s)
        if len(p) < 12 or klass is None:
            continue
        # expiry,strike,cp,open,high,low,settle,chg,iv,vol,oi,settle2
        if not re.fullmatch(r"\d{2}[A-Z]{3}\d{2}", p[0] or ""):
            continue
        rows.append((day, klass, name, code_of.get(klass, ""), und_close,
                     p[0], _num(p[1]), p[2], _num(p[3]), _num(p[4]),
                     _num(p[5]), _num(p[6]), _num(p[7]), _num(p[8]),
                     _num(p[9]), _num(p[10])))
    return pd.DataFrame(rows, columns=COLS)


# ---------------------------------------------------------------- 抓取

def url_of(day: str) -> str:
    return f"{BASE}dqe{day}.zip"


def fetch_day(day: str, force: bool = False) -> pd.DataFrame:
    """抓一天。day 形如 '261204'。已有缓存则直接读。"""
    os.makedirs(OUT, exist_ok=True)
    cache = os.path.join(OUT, f"{day}.csv")
    if os.path.exists(cache) and not force:
        return pd.read_csv(cache, dtype={"stock": str, "klass": str})
    u = url_of(day)
    try:
        raw = urllib.request.urlopen(
            urllib.request.Request(u, headers={"User-Agent": UA}),
            timeout=60).read()
    except urllib.error.HTTPError as e:
        return pd.DataFrame() if e.code == 404 else _fail(u, e.code)
    except Exception as e:                               # noqa: BLE001
        return _fail(u, type(e).__name__)

    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        inner = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not inner:
            return pd.DataFrame()
        txt = z.read(inner[0]).decode("utf-8", "ignore")
    except Exception as e:                               # noqa: BLE001
        return _fail(u, f"unzip {type(e).__name__}")

    d = parse(txt, day)
    if len(d):
        d.to_csv(cache, index=False, encoding="utf-8-sig")
    return d


def _fail(u: str, why) -> pd.DataFrame:
    print(f"  [warn] {u} -> {why}")
    return pd.DataFrame()


def trading_days(months: int = 12) -> list:
    """已知的交易日列表 —— 用窝轮面板的日历，避免猜。"""
    try:
        p = dwcore.build_panel()
        days = sorted(pd.to_datetime(p.date.unique()))
    except Exception:                                    # noqa: BLE001
        return []
    cut = days[-1] - timedelta(days=int(months * 30.5))
    return [d.strftime("%y%m%d") for d in days if d >= cut]


def fetch_many(days: list, sleep: float = 0.4, force: bool = False) -> int:
    n_ok, t0 = 0, time.time()
    print(f"  目标 {len(days)} 个交易日")
    for i, day in enumerate(days, 1):
        d = fetch_day(day, force=force)
        if len(d):
            n_ok += 1
            print(f"  [{i}/{len(days)}] {day}  {len(d):>6,} 行  "
                  f"{d.klass.nunique()} 类")
        else:
            print(f"  [{i}/{len(days)}] {day}  跳过")
        time.sleep(sleep)
    print(f"  完成 {n_ok}/{len(days)}，用时 {time.time() - t0:.0f}s")
    return n_ok


def load(days: list | None = None) -> pd.DataFrame:
    """读已抓的全部数据。"""
    if not os.path.isdir(OUT):
        return pd.DataFrame(columns=COLS)
    files = sorted(f for f in os.listdir(OUT) if f.endswith(".csv"))
    if not files:
        return pd.DataFrame(columns=COLS)
    fs = [pd.read_csv(os.path.join(OUT, f),
                      dtype={"stock": str, "klass": str, "date": str,
                             "expiry": str, "cp": str})
          for f in files]
    return pd.concat(fs, ignore_index=True)


# ---------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser(prog="options", description="港股股票期权日报")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fetch", help="抓最近 N 个交易日")
    p.add_argument("--days", type=int, default=5)
    p.add_argument("--day", default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=lambda a: (
        fetch_many([a.day] if a.day else trading_days(1)[-a.days:],
                   force=a.force)))

    p = sub.add_parser("backfill", help="回补到 12 个月前")
    p.add_argument("--months", type=int, default=12)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=lambda a: fetch_many(trading_days(a.months),
                                             force=a.force))

    p = sub.add_parser("load", help="看已抓数据的概况")
    p.set_defaults(func=lambda a: _summary())

    a = ap.parse_args()
    a.func(a)


def _summary():
    d = load()
    if not len(d):
        print("  还没有数据。先跑 python -m alpha.lens3.options fetch")
        return
    print("=" * 88)
    print("已抓数据概况")
    print("=" * 88)
    print(f"  行数 {len(d):,}   交易日 {d.date.nunique()}   "
          f"期权类别 {d.klass.nunique()}   标的 {d.stock.nunique()}")
    print(f"  区间 {d.date.min()} ~ {d.date.max()}")
    print(f"  IV 非空 {d.iv.notna().mean() * 100:.1f}%   "
          f"成交量非空 {d.volume.notna().mean() * 100:.1f}%")
    g = d.groupby("date").agg(vol=("volume", "sum"), oi=("oi", "sum"),
                              n=("strike", "size"))
    print()
    print(f"  {'日期':>8s}{'成交张数':>12s}{'未平仓':>12s}{'合约数':>8s}")
    for k, r in g.tail(8).iterrows():
        print(f"  {str(k):>8s}{r.vol:>12,.0f}{r.oi:>12,.0f}{int(r.n):>8d}")
    print()
    print("  与港交所公布的「股票期权日均 89.7 万张」对照核验。")
    print()
    print("  最近一日按认购/认沽拆分：")
    last = d[d.date == d.date.max()]
    for cp, sub in last.groupby("cp"):
        print(f"    {cp}: {len(sub):>6,} 个合约  成交 {sub.volume.sum():>10,.0f}  "
              f"未平仓 {sub.oi.sum():>12,.0f}  IV 中位 {sub.iv.median():>5.1f}%")


if __name__ == "__main__":
    main()
