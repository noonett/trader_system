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

import json
import os
import sys
import time

import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
CACHE = os.path.join(OUT, "kline_cache")
UNIV = os.path.join(OUT, "universe.csv")
S = requests.Session()
S.trust_env = False
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
RANGE = "10y"


def yahoo_symbols(code: str) -> list[str]:
    """5 位港股代码 → 候选 Yahoo 代码（4 位优先，GEM 试 4 位与 5 位）。"""
    c = code.zfill(5)
    cands = [f"{c[-4:]}.HK", f"{c}.HK"]
    return list(dict.fromkeys(cands))


def _path(code: str) -> str:
    return os.path.join(CACHE, f"{code}.csv")


def has(code: str) -> bool:
    p = _path(code)
    return os.path.exists(p) and os.path.getsize(p) > 500


def fetch_one(code: str) -> pd.DataFrame | None:
    for sym in yahoo_symbols(code):
        u = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
             f"?range={RANGE}&interval=1d")
        try:
            r = S.get(u, headers=H, timeout=20, proxies={"http": None, "https": None})
            if r.status_code != 200:
                continue
            j = r.json()
            res = j["chart"]["result"][0]
            ts = res["timestamp"]
            q = res["indicators"]["quote"][0]
            close = q.get("close")
            if not ts or not close:
                continue
            df = pd.DataFrame({
                "date": pd.to_datetime(ts, unit="s").tz_localize("UTC").tz_convert("Asia/Hong_Kong").date,
                "px": close,
            }).dropna()
            if len(df) < 100:
                continue
            return df
        except Exception:  # noqa: BLE001
            continue
        finally:
            time.sleep(0.25)
    return None


def collect(limit: int | None = None, sleep: float = 0.2) -> None:
    if not os.path.exists(UNIV):
        raise SystemExit("缺少 out/universe.csv，先运行：python -m lens3.universe")
    os.makedirs(CACHE, exist_ok=True)
    u = pd.read_csv(UNIV, dtype={"code": str})
    codes = list(u[u.tradable == True].code.str.zfill(5))  # noqa: E712
    todo = [c for c in codes if not has(c)]
    if limit:
        todo = todo[:limit]
    print(f"可交易 {len(codes)}；待采 {len(todo)}", flush=True)

    ok = fail = 0
    t0 = time.time()
    for i, c in enumerate(todo, 1):
        df = fetch_one(c)
        if df is not None:
            df.to_csv(_path(c), index=False, encoding="utf-8-sig")
            ok += 1
        else:
            fail += 1
            with open(_path(c).replace(".csv", ".none"), "w") as f:
                f.write("no_data")
        time.sleep(sleep)
        if i % 100 == 0:
            el = time.time() - t0
            rate = i / el if el else 0
            eta = (len(todo) - i) / rate / 60 if rate else 0
            print(f"  {i}/{len(todo)} ok={ok} fail={fail} {rate:.2f}/s "
                  f"剩余约 {eta:.0f} 分钟", flush=True)
    print(f"\n完成 ok={ok} fail={fail}", flush=True)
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
