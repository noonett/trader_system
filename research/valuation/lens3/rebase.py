# -*- coding: utf-8 -*-
"""按 view_id 重建基线快照。

原 baseline.json 以股票代码为 key，同一标的有两条观点时会互相覆盖
（腾讯同时有 R1 的 up 与 14444 的 down，被折叠成一条）。

改为以 view_id 为 key，并记录该标的的**正股**入场价——
即使观点用权证表达，打分也看正股方向，权证另行按权利金计。
"""
from __future__ import annotations

import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2 = os.path.join(OUT, "l2.csv")
LEDGER = os.path.join(OUT, "ledger.json")
BASE = os.path.join(OUT, "baseline.json")


def main():
    d = pd.read_csv(L2, dtype={"code": str})
    d["code"] = d["code"].str.zfill(5)
    px = dict(zip(d.code, d.l1_price))
    nm = dict(zip(d.code, d.l1_name))

    with open(LEDGER, encoding="utf-8") as f:
        rows = json.load(f)

    snap = {}
    miss = 0
    for r in rows:
        code = r["target"]
        p = px.get(code)
        if p is None or pd.isna(p):
            miss += 1
            continue
        snap[r["view_id"]] = {
            "code": code,
            "name": nm.get(code, "?"),
            "dir": r["direction"],
            "px": float(p),
            "cohort": r.get("cohort", "A_tradable"),
            "rr": r.get("rr_ratio"),
            "confidence": r.get("confidence"),
        }

    with open(BASE, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)

    print(f"基线按 view_id 重建：{len(snap)} 条（缺价 {miss} 条）")
    from collections import Counter
    print("队列分布：", dict(Counter(v["cohort"] for v in snap.values())))
    dup = Counter(v["code"] for v in snap.values())
    dup = {k: c for k, c in dup.items() if c > 1}
    print(f"同标的多观点（原本会被折叠）：{dup}")


if __name__ == "__main__":
    main()
