# -*- coding: utf-8 -*-
"""实测单次调用延迟，判断瓶颈在接口还是在 sleep。"""
import sys
import time

sys.path.insert(0, r"D:\project_x\research\valuation")
import lens3.fin_cache as F
import lens3.klines as K

print("=== 东财财务：单次耗时 ===")
tot = 0
for c in ["00001", "00002", "00003", "00004"]:
    t = time.time()
    r = F.fetch_one(c)
    dt = time.time() - t
    tot += dt
    err = bool(r and r.get("_error"))
    empty = bool(r and r.get("_empty"))
    print(f"  {c}: {dt:5.2f}s  err={err} empty={empty}")
print(f"  平均 {tot/4:.2f}s/次")

print()
print("=== Yahoo 日线：单次耗时 ===")
tot = 0
for c in ["00001", "00002", "00003"]:
    t = time.time()
    d = K.fetch_one(c)
    dt = time.time() - t
    tot += dt
    print(f"  {c}: {dt:5.2f}s  bars={0 if d is None else len(d)}")
print(f"  平均 {tot/3:.2f}s/次")

print()
print("=== 并发是否能提速（财务 8 线程试 24 只）===")
from concurrent.futures import ThreadPoolExecutor
codes = ["0000%d" % i for i in range(1, 10)] + ["0001%d" % i for i in range(0, 10)] + ["0002%d" % i for i in range(0, 5)]
codes = codes[:24]
t = time.time()
with ThreadPoolExecutor(max_workers=8) as ex:
    res = list(ex.map(F.fetch_one, codes))
dt1 = time.time() - t
print(f"  8 线程 {len(codes)} 只: {dt1:.2f}s  ({len(codes)/dt1:.1f} 只/秒)")
print(f"  其中异常 {sum(1 for r in res if r and r.get('_error'))} 只")
