# -*- coding: utf-8 -*-
"""并发采集骨架 —— 全项目唯一实现。

为什么要单独一个模块
------------------
`klines.py`（日线）和 `fin_cache.py`（财务）原本各写了一套完全同构的东西：

    _path(code)            拼缓存路径
    has(code)              判断是否已采
    _fetch_with_retry(code) 只对 error 重试，short/missing 是确定性结果不重试
    collect(limit, workers) 线程池 + 进度打印 + 计数
    stats()                缓存命中数

同一套骨架写两遍，正是本项目反复在修的那个毛病。

本模块只抽「骨架」，不管「采什么」：
    调用方提供 fetch(code) -> (status, payload) 和 save(code, payload)。

status 约定（决定是否重试）：
    ok       成功
    short    数据源有该标的但历史不足 —— 确定性，不重试
    missing  数据源无此符号       —— 确定性，不重试
    error    网络/限流            —— 重试

确定性失败会写一个 `{code}.{status}` 标记文件，下轮直接跳过。
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

OK, SHORT, MISSING, ERROR = "ok", "short", "missing", "error"
FINAL = (SHORT, MISSING)          # 确定性结果，重试无意义


def has(cachedir: str, code: str, ext: str = ".csv",
        min_size: int = 500) -> bool:
    """缓存是否已存在（成功文件或确定性失败标记）。"""
    p = os.path.join(cachedir, f"{code}{ext}")
    if os.path.exists(p) and os.path.getsize(p) >= min_size:
        return True
    return any(os.path.exists(os.path.join(cachedir, f"{code}.{s}"))
               for s in FINAL)


def mark(cachedir: str, code: str, status: str) -> None:
    """写确定性失败标记，避免每轮重复重试注定拿不到的数据。"""
    with open(os.path.join(cachedir, f"{code}.{status}"), "w") as f:
        f.write(status)


def with_retry(fetch, code: str, retries: int = 2, backoff: float = 0.6):
    """只对 error 重试。short / missing 直接返回。"""
    st, payload = fetch(code)
    for k in range(retries):
        if st != ERROR:
            break
        time.sleep(backoff * (k + 1))
        st, payload = fetch(code)
    return st, payload


def collect(codes: list, fetch, save, cachedir: str, workers: int = 4,
            limit: int | None = None, retries: int = 2,
            label: str = "采集", progress_every: int = 200) -> dict:
    """并发采集。

    参数
        codes    待采代码列表（调用方负责先过滤掉已有的）
        fetch    code -> (status, payload)
        save     (code, payload) -> None，负责落盘
        cachedir 缓存目录，用于写确定性失败标记
    """
    os.makedirs(cachedir, exist_ok=True)
    todo = list(codes[:limit]) if limit else list(codes)
    print(f"{label}：待采 {len(todo)}；并发 {workers}", flush=True)
    if not todo:
        return {"ok": 0, "skip": 0, "fail": 0, "total": 0}

    ok = fail = skip = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(with_retry, fetch, c, retries): c for c in todo}
        for i, f in enumerate(as_completed(futs), 1):
            c = futs[f]
            try:
                st, payload = f.result()
            except Exception:                        # noqa: BLE001
                st, payload = ERROR, None
            if st == OK and payload is not None:
                try:
                    save(c, payload)
                    ok += 1
                except Exception:                    # noqa: BLE001
                    fail += 1
            elif st in FINAL:
                mark(cachedir, c, st)
                skip += 1
            else:
                fail += 1
            if progress_every and i % progress_every == 0:
                el = time.time() - t0
                rate = i / el if el else 0
                left = (len(todo) - i) / rate / 60 if rate else 0
                print(f"  {i}/{len(todo)} ok={ok} skip={skip} fail={fail} "
                      f"{rate:.1f}/s 剩余约 {left:.0f} 分钟", flush=True)
    print(f"\n完成 ok={ok} skip={skip} fail={fail}", flush=True)
    return {"ok": ok, "skip": skip, "fail": fail, "total": len(todo)}


def stats(cachedir: str, ext: str = ".csv") -> dict:
    """缓存统计。"""
    if not os.path.exists(cachedir):
        return {"cached": 0}
    files = [f for f in os.listdir(cachedir) if f.endswith(ext)]
    marks = {s: sum(1 for f in os.listdir(cachedir) if f.endswith(f".{s}"))
             for s in FINAL}
    return {"cached": len(files), **marks}
