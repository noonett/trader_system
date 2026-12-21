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
from . import harvest
from .harvest import ERROR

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


def is_current(min_frac: float = 0.98) -> bool:
    """缓存里是不是"今天抓的"——够快，只 stat 不读文件。

    供 dwcore.build_panel 判断要不要先刷新日线。
    用比例而不是"全都要"：几十只新股/退市票永远抓不到，
    用全量判断会每天触发一次全量重抓。
    """
    from datetime import date

    if not os.path.isdir(CACHE):
        return False
    total = fresh = 0
    with os.scandir(CACHE) as it:
        for e in it:
            if not e.name.endswith(".csv"):
                continue
            total += 1
            try:
                if date.fromtimestamp(e.stat().st_mtime) >= date.today():
                    fresh += 1
            except OSError:
                pass
    return total > 0 and fresh / total >= min_frac


def has(code: str) -> bool:
    """缓存是否可用 —— 不但要存在，还要是**今天**抓的。

    2026-12-08 修正。此前只看文件存在，于是：
      窝轮 zip 已经追加了 12-07 → build_panel 有 12-07
      但日线缓存停在 12-04（文件存在，has() 返回 True，不重抓）
      → 12-07 算不出 rv20/60/120 → 没有 gap → prepare 把那天的行全丢掉
      → 每日检查整天报的还是 12-04 的数据

    现在按修改日期判断：不是今天抓的就重抓。每天最多重抓一次，
    收盘后数据自然就新了。市场休市时重抓一次也无害（内容不变）。
    """
    p = _path(code)
    if not harvest.has(CACHE, code, ".csv"):
        return False
    from datetime import date

    try:
        mt = date.fromtimestamp(os.path.getmtime(p))
    except OSError:
        return False
    return mt >= date.today()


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
            # 403/429/5xx 是**临时**故障（限流、被封、服务端），
            # 必须返回 error 让上层重试，绝不能算 missing。
            # 2026-12-21：Yahoo 对本机 IP 返回 403，而旧代码把非 200 一律
            # continue，最后落到 missing → 一次封锁被写成 1,929 只
            # 「该股票不存在」的永久标记，缓存被污染。
            if r.status_code in (403, 429) or r.status_code >= 500:
                return ERROR, None
            if r.status_code != 200:
                continue
            j = r.json()
            # Yahoo 限流时常返回 200 但 payload 里带 error（result=null）。
            # 只有 error.code == "Not Found" 才说明"这只股票不存在"；
            # 其它（Too Many Requests / Unauthorized 等）都是临时故障。
            # 2026-12-21：同一轮里 2,216 只全被写成 .missing 永久标记，
            # 就是因为这里只看 result 是否为空。
            err = (j.get("chart") or {}).get("error")
            if err:
                if str(err.get("code", "")).lower() == "not found":
                    continue
                return ERROR, None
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


def collect(limit: int | None = None, workers: int = 4) -> int:
    """并发采集。骨架委托给 harvest —— 与财务采集共用同一套重试/标记逻辑。

    返回成功抓到的数量。

    **先探针再批量**：一次 Yahoo 全站 403 就能让整轮 2,216 只各重试 3 次，
    把任何访问面板的操作挂死几十分钟（2026-12-21 实测）。
    所以先用 1 只探路：返回 error 就整轮跳过，只打一行警告。
    """
    if not os.path.exists(UNIV):
        raise SystemExit("缺少 out/universe.csv，先运行：python -m lens3.universe")
    u = pd.read_csv(UNIV, dtype={"code": str})
    codes = list(u[u.tradable == True].code.str.zfill(5))  # noqa: E712
    todo = [c for c in codes if not has(c)]
    if todo:
        st, _ = fetch_one_detail(todo[0])
        if st == ERROR:
            print("  [熔断] 探针请求失败（Yahoo 可能 403/限流），跳过本轮日线刷新", flush=True)
            return 0

    def _save(code: str, payload) -> None:
        payload.to_csv(_path(code), index=False, encoding="utf-8-sig")

    r = harvest.collect(todo, fetch_one_detail, _save, CACHE,
                        workers=workers, limit=limit, label="日线采集")
    print(stats(), flush=True)
    return int(r.get("ok", 0))


def stats() -> dict:
    return harvest.stats(CACHE, ".csv")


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
