# -*- coding: utf-8 -*-
"""下载港交所 2026 年全部月份权证数据并解析成紧凑表。

数据来源：
    https://www.hkex.com.hk/eng/dwrc/download/{MM}.zip
    每月一个 zip，内含 {MM}.xls（HTML 伪装，big5 编码）

文件内容（每只权证每个交易日一行）：
    权证代码、名称、交易日、发行商买入/卖出数量与均价、街货量、占总发行额%、
    总发行额、Delta、隐含波动率、最高/最低/收市价、成交量、成交额、
    发行商、正股、认购认沽、权证类别、上市日、最后交易日、到期日、
    行使价、换股比率

只保留回测需要的列，输出 out/hkex_dw/dw_panel.parquet
"""
from __future__ import annotations

import io
import os
import re
import sys
import zipfile

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out", "hkex_dw")
BASE = "https://www.hkex.com.hk/eng/dwrc/download/"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
     "Referer": "https://www.hkex.com.hk/eng/dwrc/download/dnfile.asp"}

# 需要的列索引 → 新列名
KEEP = {
    0: "code", 3: "date", 8: "outstanding", 9: "out_pct",
    10: "issue_size", 11: "delta", 12: "iv",
    14: "high", 15: "low", 16: "close", 17: "volume", 18: "turnover",
    19: "issuer", 20: "underlying", 21: "cp", 23: "dw_type",
    25: "list_date", 27: "maturity", 29: "strike", 30: "ratio",
}


def download(month: int) -> bytes | None:
    u = f"{BASE}{month:02d}.zip"
    for _ in range(3):
        try:
            r = requests.get(u, headers=H, timeout=180,
                             proxies={"http": None, "https": None})
            if r.status_code == 200 and r.content[:2] == b"PK":
                return r.content
        except Exception:  # noqa: BLE001
            pass
    return None


def parse_zip(blob: bytes) -> pd.DataFrame | None:
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
        name = z.namelist()[0]
        raw = z.read(name).decode("big5", "ignore")
    except Exception:  # noqa: BLE001
        return None

    rows = re.findall(r"<tr>(.*?)</tr>", raw, flags=re.S | re.I)
    if len(rows) < 100:
        return None
    recs = []
    for r in rows[2:]:                       # 跳过两行表头
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", r, flags=re.S | re.I)]
        if len(cells) < 31:
            continue
        rec = {v: cells[k] for k, v in KEEP.items()}
        recs.append(rec)
    if not recs:
        return None
    d = pd.DataFrame(recs)

    # 类型转换
    for c in ("outstanding", "issue_size", "high", "low", "close",
              "volume", "turnover", "strike", "ratio", "out_pct"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    for c in ("delta", "iv"):
        d[c] = pd.to_numeric(d[c].replace("-", None), errors="coerce")
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    for c in ("list_date", "maturity"):
        d[c] = pd.to_datetime(d[c], errors="coerce")
    d["code"] = d["code"].astype(str).str.zfill(5)
    d["underlying"] = d["underlying"].astype(str).str.zfill(5)
    return d.dropna(subset=["date"])


def main(months: list[int]):
    os.makedirs(OUT, exist_ok=True)
    parts = []
    for m in months:
        parq = os.path.join(OUT, f"dw_{m:02d}.pkl")
        if os.path.exists(parq):
            parts.append(pd.read_pickle(parq))
            print(f"  {m:02d} 已存在，跳过", flush=True)
            continue
        blob = download(m)
        if not blob:
            print(f"  {m:02d} 下载失败", flush=True)
            continue
        d = parse_zip(blob)
        if d is None or not len(d):
            print(f"  {m:02d} 解析失败", flush=True)
            continue
        d.to_pickle(parq)
        print(f"  {m:02d} 解析完成 {len(d)} 行，"
              f"{d.date.nunique()} 个交易日，{d.code.nunique()} 只权证", flush=True)
        parts.append(d)

    if not parts:
        print("没有数据")
        return
    allp = pd.concat(parts, ignore_index=True)
    allp = allp.drop_duplicates(subset=["code", "date"])
    dst = os.path.join(OUT, "dw_panel.pkl")
    allp.to_pickle(dst)
    print()
    print("=" * 70)
    print(f"合并 {len(allp)} 行")
    print(f"  权证 {allp.code.nunique()} 只")
    print(f"  交易日 {allp.date.nunique()}   {allp.date.min().date()} ~ {allp.date.max().date()}")
    print(f"  标的 {allp.underlying.nunique()} 个")
    print(f"  IV 有值 {allp.iv.notna().sum()} ({allp.iv.notna().mean()*100:.0f}%)")
    print(f"  输出 {dst}")


if __name__ == "__main__":
    ms = [int(a) for a in sys.argv[1:] if a.isdigit()]
    main(ms or list(range(1, 12)))
