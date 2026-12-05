# -*- coding: utf-8 -*-
"""补采现金流质量字段，用于识别「利润收不到现金」。

为什么需要：
    物业股的价值陷阱通常不体现在营收下滑，而体现在——
    母公司（地产商）占款 → 应收账款堆积 → 净利润好看但经营现金流差。
    原有缓存只有 BPS/EPS/营收，看不到这一层。

新增字段（东财港股财务指标）：
    PER_NETCASH_OPERATE  每股经营现金流
    OCF_SALES            经营现金流 / 营业收入
    NET_PROFIT_RATIO     净利率
    DEBT_ASSET_RATIO     资产负债率
    CURRENT_RATIO        流动比率

判据：
    若 OCF_SALES < 0，或 OCF_SALES 显著低于 NET_PROFIT_RATIO，
    说明利润没有变成现金 → 打「现金质量差」标记。
"""
from __future__ import annotations

import json
import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
CACHE = os.path.join(OUT, "fin_cache")
UNIV = os.path.join(OUT, "universe.csv")

EXTRA = ["PER_NETCASH_OPERATE", "OCF_SALES", "NET_PROFIT_RATIO",
         "DEBT_ASSET_RATIO", "CURRENT_RATIO", "HOLDER_PROFIT"]


def fetch_extra(code: str) -> dict | None:
    import akshare as ak
    try:
        d = ak.stock_financial_hk_analysis_indicator_em(symbol=code, indicator="报告期")
        if d is None or not len(d):
            return None
        d = d.copy()
        d["rd"] = pd.to_datetime(d["REPORT_DATE"])
        last = d.sort_values("rd").iloc[-1]
        out = {}
        for k in EXTRA:
            v = last.get(k)
            out[k] = float(v) if v is not None and pd.notna(v) else None
        return out
    except Exception:  # noqa: BLE001
        return None


def _one(code: str, retries: int = 2):
    for k in range(retries + 1):
        r = fetch_extra(code)
        if r is not None:
            return code, r
        time.sleep(0.6 * (k + 1))
    return code, None


def main(limit: int | None = None, workers: int = 4):
    u = pd.read_csv(UNIV, dtype={"code": str})
    codes = list(u[u.tradable == True].code.str.zfill(5))  # noqa: E712
    todo = []
    for c in codes:
        p = os.path.join(CACHE, f"{c}.json")
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                j = json.load(f)
        except Exception:  # noqa: BLE001
            continue
        if j.get("OCF_SALES") is None and not j.get("_cash_done"):
            todo.append(c)
    if limit:
        todo = todo[:limit]
    print(f"待补采 {len(todo)} 只；并发 {workers}", flush=True)

    from concurrent.futures import ThreadPoolExecutor, as_completed
    ok = fail = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_one, c) for c in todo]
        for i, f in enumerate(as_completed(futs), 1):
            code, extra = f.result()
            p = os.path.join(CACHE, f"{code}.json")
            try:
                with open(p, encoding="utf-8") as fh:
                    j = json.load(fh)
            except Exception:  # noqa: BLE001
                fail += 1
                continue
            if extra is None:
                j["_cash_done"] = False
                fail += 1
            else:
                j.update(extra)
                j["_cash_done"] = True
                ok += 1
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(j, fh, ensure_ascii=False)
            if i % 200 == 0:
                el = time.time() - t0
                rate = i / el if el else 0
                print(f"  {i}/{len(todo)} ok={ok} fail={fail} {rate:.1f}/s "
                      f"剩余约 {(len(todo)-i)/rate/60 if rate else 0:.0f} 分钟", flush=True)
    print(f"\n完成 ok={ok} fail={fail}", flush=True)


if __name__ == "__main__":
    lim = None
    if "--limit" in sys.argv:
        lim = int(sys.argv[sys.argv.index("--limit") + 1])
    main(lim)
