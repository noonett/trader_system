# -*- coding: utf-8 -*-
"""抓取每只港股的全部历史财务序列（不止最新一期），用于 point-in-time 回测。

为什么必须重抓：
    out/fin_cache 只存了最新报告期，out/fin_annual 只存了 BPS 序列。
    回测需要「在时点 t 能看到的 ROE / 营收 / 现金流」，
    也就是每个历史报告期都要有这些字段，且按公告滞后生效。

关键设计：
    每只股票存全部报告期的原始值 + 报告期日期。
    不做任何「用最新值回填历史」的操作——那是前视偏差。

字段：
    REPORT_DATE  报告期
    BPS          每股净资产
    EPS_TTM      每股收益（TTM，可直接算 ROE）
    PER_OI       每股营收
    OCF_SALES    经营现金流/营收
    NET_PROFIT_RATIO 净利率
    GROSS_PROFIT_RATIO 毛利率
    OPERATE_INCOME_YOY 营收同比

用法：
    python -m lens3.fin_history            # 全量
    python -m lens3.fin_history --limit 50 # 小步
"""
from __future__ import annotations

from . import dwcore

import json
import os
import sys
import time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = dwcore.OUT
HIST = os.path.join(OUT, "fin_hist")
UNIV = os.path.join(OUT, "universe.csv")

FIELDS = {
    "BPS": "bps",
    "EPS_TTM": "eps",
    "PER_OI": "per_oi",
    "OCF_SALES": "ocf_sales",
    "NET_PROFIT_RATIO": "net_margin",
    "GROSS_PROFIT_RATIO": "gross_margin",
    "OPERATE_INCOME_YOY": "yoy",
}


def _path(code: str) -> str:
    return os.path.join(HIST, f"{code}.json")


def fetch_hist(code: str) -> list | None:
    import akshare as ak
    try:
        d = ak.stock_financial_hk_analysis_indicator_em(symbol=code, indicator="报告期")
        if d is None or not len(d):
            return None
        d = d.copy()
        d["rd"] = pd.to_datetime(d["REPORT_DATE"])
        d = d.sort_values("rd").drop_duplicates(subset=["rd"], keep="last")
        out = []
        for r in d.itertuples(index=False):
            rec = {"rd": pd.Timestamp(r.rd).strftime("%Y-%m-%d")}
            ok = False
            for src, dst in FIELDS.items():
                v = getattr(r, src, None)
                if v is not None and pd.notna(v):
                    try:
                        rec[dst] = float(v)
                        ok = True
                    except Exception:  # noqa: BLE001
                        pass
            if ok:
                out.append(rec)
        return out if out else None
    except Exception:  # noqa: BLE001
        return None


def _one(code: str, retries: int = 2):
    for k in range(retries + 1):
        h = fetch_hist(code)
        if h:
            return code, h
        time.sleep(0.6 * (k + 1))
    return code, None


def main(limit: int | None = None, workers: int = 4):
    u = pd.read_csv(UNIV, dtype={"code": str})
    codes = list(u[u.tradable == True].code.str.zfill(5))  # noqa: E712
    os.makedirs(HIST, exist_ok=True)
    todo = [c for c in codes if not os.path.exists(_path(c))]
    if limit:
        todo = todo[:limit]
    print(f"可交易 {len(codes)}；待采 {len(todo)}；并发 {workers}", flush=True)

    from concurrent.futures import ThreadPoolExecutor, as_completed
    ok = fail = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_one, c): c for c in todo}
        for i, f in enumerate(as_completed(futs), 1):
            code, h = f.result()
            if not h:
                fail += 1
                continue
            with open(_path(code), "w", encoding="utf-8") as fh:
                json.dump(h, fh, ensure_ascii=False)
            ok += 1
            if i % 200 == 0:
                el = time.time() - t0
                rate = i / el if el else 0
                print(f"  {i}/{len(todo)} ok={ok} fail={fail} {rate:.1f}/s "
                      f"剩余约 {(len(todo)-i)/rate/60 if rate else 0:.0f} 分钟", flush=True)
    print(f"\n完成 ok={ok} fail={fail}", flush=True)

    # 统计覆盖
    n_files = len([f for f in os.listdir(HIST) if f.endswith(".json")])
    print(f"缓存文件 {n_files} 只", flush=True)


if __name__ == "__main__":
    lim = None
    if "--limit" in sys.argv:
        lim = int(sys.argv[sys.argv.index("--limit") + 1])
    main(lim)
