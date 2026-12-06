# -*- coding: utf-8 -*-
"""lens3.klines —— 港股历史日线采集（Yahoo Finance，可续跑）。

腾讯 web.ifzq 已对本站返回 WAF 501，eastmoney push2 限流，故改用 Yahoo。
Yahoo 港股代码为 4 位（0700.HK），需从 5 位代码截取后 4 位。

用法：
    python -m lens3.klines            # 采集全部待采
    python -m lens3.klines --limit 20 # 小步
    python -m lens3.klines --stats
"""
from __future__ import annotations

from . import dwcore

import json
import os
import sys
import time

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = dwcore.OUT
CACHE = os.path.join(OUT, "kline_cache")
UNIV = os.path.join(OUT, "universe.csv")
S = requests.Session()
S.trust_env = False
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
RANGE = "10y"
MIN_BARS = 100      # 少于这个数视为新股，不做分位（重试无意义）


def yahoo_symbols(code: str) -> list[str]:
    """5 位港股代码 → 候选 Yahoo 代码（4 位优先，GEM 试 4 位与 5 位）。"""
    c = code.zfill(5)
    cands = [f"{c[-4:]}.HK", f"{c}.HK"]
    return list(dict.fromkeys(cands))


def _path(code: str) -> str:
    return os.path.join(CACHE, f"{code}.csv")


def _mark(code: str, status: str) -> None:
    """记录确定性结果（short=新股历史不足 / missing=Yahoo 无此符号），
    避免每轮都去重试这些注定拿不到的数据。"""
    with open(os.path.join(CACHE, f"{code}.{status}"), "w") as f:
        f.write(status)


def has(code: str) -> bool:
    p = _path(code)
    if os.path.exists(p) and os.path.getsize(p) > 500:
        return True
    return (os.path.exists(os.path.join(CACHE, f"{code}.short"))
            or os.path.exists(os.path.join(CACHE, f"{code}.missing")))


def fetch_one_detail(code: str) -> tuple[str, pd.DataFrame | None]:
    """返回 (状态, 数据)。状态区分：
        ok      抓到足够长历史
        short   有该标的但历史不足 MIN_BARS（新股，重试无意义）
        missing Yahoo 无此符号（重试无意义）
        error   网络/限流（应重试）
    """
    got_json = False
    for sym in yahoo_symbols(code):
        u = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
             f"?range={RANGE}&interval=1d")
        try:
            r = S.get(u, headers=H, timeout=20, proxies={"http": None, "https": None})
            if r.status_code == 404:
                continue
            if r.status_code != 200:
                continue
            j = r.json()
            res = j["chart"]["result"]
            if not res:
                continue
            got_json = True
            res = res[0]
            ts = res.get("timestamp")
            q = res["indicators"]["quote"][0]
            close = q.get("close")
            adj = None
            try:
                adj = res["indicators"]["adjclose"][0]["adjclose"]
            except Exception:  # noqa: BLE001
                adj = None
            if not ts or not close:
                continue
            df = pd.DataFrame({
                "date": pd.to_datetime(ts, unit="s").tz_localize("UTC")
                        .tz_convert("Asia/Hong_Kong").date,
                "px": close,
                "adj": adj if adj is not None else close,
            }).dropna(subset=["px"])
            if len(df) < MIN_BARS:
                return "short", None
            return "ok", df
        except Exception:  # noqa: BLE001
            continue
        finally:
            time.sleep(0.2)
    return ("short" if got_json else "missing"), None


def fetch_one(code: str) -> pd.DataFrame | None:
    return fetch_one_detail(code)[1]


def _fetch_with_retry(code: str, retries: int = 2) -> tuple[str, pd.DataFrame | None]:
    """只对 error 重试；short / missing 是确定性结果，直接返回不再重试。"""
    st, d = fetch_one_detail(code)
    for k in range(retries):
        if st != "error":
            break
        time.sleep(0.6 * (k + 1))
        st, d = fetch_one_detail(code)
    return st, d


def collect(limit: int | None = None, workers: int = 4) -> None:
    """并发采集。串行单次 1.07s，4 线程可压到约 12 分钟跑完全量。"""
    if not os.path.exists(UNIV):
        raise SystemExit("缺少 out/universe.csv，先运行：python -m lens3.universe")
    os.makedirs(CACHE, exist_ok=True)
    u = pd.read_csv(UNIV, dtype={"code": str})
    codes = list(u[u.tradable == True].code.str.zfill(5))  # noqa: E712
    todo = [c for c in codes if not has(c)]
    if limit:
        todo = todo[:limit]
    print(f"可交易 {len(codes)}；待采 {len(todo)}；并发 {workers}", flush=True)

    from concurrent.futures import ThreadPoolExecutor, as_completed
    ok = fail = skip = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_fetch_with_retry, c): c for c in todo}
        for i, f in enumerate(as_completed(futs), 1):
            c = futs[f]
            st, df = f.result()
            if df is not None:
                df.to_csv(_path(c), index=False, encoding="utf-8-sig")
                ok += 1
            elif st in ("short", "missing"):
                _mark(c, st)          # 确定性结果，写标记避免下轮重复重试
                skip += 1
            else:
                fail += 1
            if i % 200 == 0:
                el = time.time() - t0
                rate = i / el if el else 0
                print(f"  {i}/{len(todo)} ok={ok} skip={skip} fail={fail} {rate:.1f}/s "
                      f"剩余约 {(len(todo)-i)/rate/60 if rate else 0:.0f} 分钟", flush=True)
    print(f"\n完成 ok={ok} skip={skip} fail={fail}", flush=True)
    print(stats(), flush=True)


def stats() -> dict:
    if not os.path.exists(CACHE):
        return {"cached": 0}
    files = [f for f in os.listdir(CACHE) if f.endswith(".csv")]
    return {"cached": len(files)}


def main():
    if "--stats" in sys.argv:
        print(stats())
        return
    lim = None
    if "--limit" in sys.argv:
        lim = int(sys.argv[sys.argv.index("--limit") + 1])
    collect(lim)


if __name__ == "__main__":
    main()
