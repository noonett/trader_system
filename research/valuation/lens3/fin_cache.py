# -*- coding: utf-8 -*-
"""lens3.fin_cache —— 可续跑的港股财务采集器。

为什么单独一个模块：
    全量 ~2800 只需要 2800 次接口调用，东财 push2 会限流。
    必须能断点续跑、能把每次抓到的落盘、能统计覆盖率。

用法：
    python -m lens3.fin_cache             # 采集全部待采（跳过已有缓存）
    python -m lens3.fin_cache --limit 50  # 只采 50 只（小步试跑）
    python -m lens3.fin_cache --stats     # 只看覆盖率，不采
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
ANNUAL = os.path.join(OUT, "fin_annual")
UNIV = os.path.join(OUT, "universe.csv")


def _path(code: str) -> str:
    return os.path.join(CACHE, f"{code}.json")


def has(code: str) -> bool:
    return os.path.exists(_path(code))


def load(code: str) -> dict | None:
    p = _path(code)
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def fetch_one(code: str) -> dict | None:
    """抓单只最新的报告期指标。返回 None 表示该股无数据。"""
    import akshare as ak
    try:
        d = ak.stock_financial_hk_analysis_indicator_em(symbol=code, indicator="报告期")
        if d is None or not len(d):
            return {"_empty": True}
        d = d.copy()
        d["rd"] = pd.to_datetime(d["REPORT_DATE"])
        d = d.sort_values("rd")
        last = d.iloc[-1]

        def g(k):
            v = last.get(k)
            return float(v) if v is not None and pd.notna(v) else None

        return {
            "report_date": last["rd"].strftime("%Y-%m-%d"),
            "month": int(last["rd"].month),
            "bps": g("BPS"), "eps": g("EPS_TTM"),
            "oi": g("OPERATE_INCOME"), "per_oi": g("PER_OI"),
            "gm": g("GROSS_PROFIT_RATIO"), "yoy": g("OPERATE_INCOME_YOY"),
            "roe_avg": g("ROE_AVG"),
            "_ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
    except Exception as e:  # noqa: BLE001
        return {"_error": str(e)[:200], "_ts": time.strftime("%Y-%m-%d %H:%M:%S")}


def fetch_annual(code: str) -> list | None:
    """年度 BPS/EPS 序列，用于历史分位。"""
    import akshare as ak
    try:
        d = ak.stock_financial_hk_analysis_indicator_em(symbol=code, indicator="年度")
        if d is None or not len(d):
            return None
        d = d.copy()
        d["rd"] = pd.to_datetime(d["REPORT_DATE"]).dt.strftime("%Y-%m-%d")
        d["bps"] = pd.to_numeric(d["BPS"], errors="coerce")
        d = d.dropna(subset=["bps"]).sort_values("rd")
        return [{"rd": r.rd, "bps": float(r.bps)} for r in d.itertuples()]
    except Exception:  # noqa: BLE001
        return None


def collect_annual(limit: int | None = None, sleep: float = 0.35) -> None:
    if not os.path.exists(UNIV):
        raise SystemExit("缺少 out/universe.csv，先运行：python -m lens3.universe")
    os.makedirs(ANNUAL, exist_ok=True)
    u = pd.read_csv(UNIV, dtype={"code": str})
    codes = list(u[u.tradable == True].code.str.zfill(5))  # noqa: E712
    todo = [c for c in codes if not os.path.exists(os.path.join(ANNUAL, f"{c}.json"))]
    if limit:
        todo = todo[:limit]
    print(f"可交易 {len(codes)}；待采年度 {len(todo)}", flush=True)

    ok = fail = 0
    t0 = time.time()
    for i, c in enumerate(todo, 1):
        a = fetch_annual(c)
        p = os.path.join(ANNUAL, f"{c}.json")
        if a:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(a, f, ensure_ascii=False)
            ok += 1
        else:
            with open(p, "w", encoding="utf-8") as f:
                json.dump([], f)
            fail += 1
        time.sleep(sleep)
        if i % 100 == 0:
            el = time.time() - t0
            rate = i / el if el else 0
            print(f"  {i}/{len(todo)} ok={ok} fail={fail} {rate:.2f}/s "
                  f"剩余约 {(len(todo)-i)/rate/60 if rate else 0:.0f} 分钟", flush=True)
    print(f"\n年度采集完成 ok={ok} fail={fail}", flush=True)


def stats() -> dict:
    if not os.path.exists(UNIV):
        return {"universe": 0}
    u = pd.read_csv(UNIV, dtype={"code": str})
    u = u[u.tradable == True]  # noqa: E712
    codes = list(u.code.str.zfill(5))
    ok = sum(1 for c in codes if has(c))
    good = 0
    for c in codes:
        d = load(c)
        if d and not d.get("_empty") and not d.get("_error"):
            good += 1
    return {"universe": len(codes), "cached": ok, "usable": good,
            "missing": len(codes) - ok}


def collect(limit: int | None = None, sleep: float = 0.35) -> None:
    if not os.path.exists(UNIV):
        raise SystemExit("缺少 out/universe.csv，先运行：python -m lens3.universe")
    os.makedirs(CACHE, exist_ok=True)
    u = pd.read_csv(UNIV, dtype={"code": str})
    codes = list(u[u.tradable == True].code.str.zfill(5))  # noqa: E712
    todo = [c for c in codes if not has(c)]
    if limit:
        todo = todo[:limit]
    print(f"可交易 {len(codes)} 只；待采 {len(todo)} 只", flush=True)

    ok = err = 0
    t0 = time.time()
    for i, c in enumerate(todo, 1):
        r = fetch_one(c)
        if r is not None:
            with open(_path(c), "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False)
            if r.get("_error"):
                err += 1
            else:
                ok += 1
        time.sleep(sleep)
        if i % 50 == 0:
            el = time.time() - t0
            rate = i / el if el else 0
            eta = (len(todo) - i) / rate / 60 if rate else 0
            print(f"  {i}/{len(todo)}  ok={ok} err={err}  "
                  f"{rate:.2f}/s  剩余约 {eta:.0f} 分钟", flush=True)
    print(f"\n本轮完成 ok={ok} err={err}", flush=True)
    print(f"覆盖率：{stats()}", flush=True)


def main():
    if "--stats" in sys.argv:
        print(stats())
        return
    lim = None
    if "--limit" in sys.argv:
        lim = int(sys.argv[sys.argv.index("--limit") + 1])
    if "--annual" in sys.argv:
        collect_annual(lim)
        return
    collect(lim)


if __name__ == "__main__":
    main()
