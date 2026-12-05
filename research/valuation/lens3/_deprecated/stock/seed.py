# -*- coding: utf-8 -*-
"""L3 账本播种：预注册规则 R1/R2，机械执行，不事后挑理由。

规则（写死在代码里，先声明后执行）：
    R1 看涨 : PB 8年分位 < 10%  AND ROE > 10%
    R2 看跌 : PB 8年分位 > 60%  AND ROE < 5%
    其余    : 不发表观点

幅度 ±10%，时间窗 60 天，置信度统一 0.30（因为历史验证 IC≈0，不给自己高分）。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3.core import View, Ledger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ALPHA = os.path.join(os.path.dirname(HERE), "alpha", "out")

TARGETS = None   # None = 全universe（45只）；2026-12-05 由 6 只扩大，规则不变
HORIZON = 60
MAG = 10.0
CONF = 0.30


def rule(pb_pct: float, roe: float) -> tuple[str, str] | tuple[None, str]:
    if pb_pct < 10 and roe > 10:
        return "up", f"R1: PB分位 {pb_pct:.0f}% < 10% 且 ROE {roe:.2f}% > 10%"
    if pb_pct > 60 and roe < 5:
        return "down", f"R2: PB分位 {pb_pct:.0f}% > 60% 且 ROE {roe:.2f}% < 5%"
    return None, f"不满足 R1/R2（PB分位 {pb_pct:.0f}%, ROE {roe:.1f}%）"


def main():
    l2 = os.path.join(HERE, "out", "l2.csv")
    if not os.path.exists(l2):
        raise SystemExit("缺少 lens3/out/l2.csv。\n请先运行：python -m lens3.data")
    m = pd.read_csv(l2, dtype={"code": str})
    m["code"] = m["code"].str.zfill(5)
    m = m.rename(columns={"l1_name": "name", "l2_pb": "pb", "l2_pe": "pe",
                          "l2_roe": "roe_uni", "l2_pb_pct_8y": "pb_pct_8y",
                          "l1_price": "price"})
    if TARGETS is not None:
        m = m[m.code.isin(TARGETS)]
    if "l2_flag" in m.columns:
        bad = m.l2_flag.fillna("").astype(str) != ""
        if bad.any():
            print(f"  跳过 {int(bad.sum())} 只质量不合格（负净资产/越界/流动性差）")
            m = m[~bad]
    m = m.set_index("code")

    led = Ledger(os.path.join(HERE, "out", "ledger.json"))
    before = led.stats()["total"]

    print("=" * 68)
    print(f"预注册规则执行  |  录入日期 {dt.date.today()}  |  时间窗 {HORIZON} 天")
    print("=" * 68)

    created = []
    for code in list(m.index):
        if code not in m.index:
            print(f"  {code}: 无数据，跳过")
            continue
        r = m.loc[code]
        direction, why = rule(float(r.pb_pct_8y), float(r.roe_uni))
        print(f"\n  {code} {r['name']}")
        print(f"    L2: PB {r.pb:.2f} | PE {r.pe:.1f} | ROE {r.roe_uni:.1f}% "
              f"| PB分位 {r.pb_pct_8y:.0f}%")
        if direction is None:
            print(f"    → {why}")
            print("    → 不发表 L3 观点")
            continue
        exist = led.find_open(code)
        if exist:
            print(f"    → 已有未打分 View: {exist['view_id']}（幂等跳过）")
            created.append((code, r["name"], direction, exist["view_id"],
                            float(r.price), float(r.pb), float(r.roe_uni),
                            float(r.pb_pct_8y)))
            continue
        v = View(target=code, direction=direction, magnitude_pct=MAG,
                 horizon_days=HORIZON, basis=why, confidence=CONF)
        vid = led.add(v)
        created.append((code, r["name"], direction, vid,
                        float(r.price), float(r.pb), float(r.roe_uni),
                        float(r.pb_pct_8y)))
        print(f"    → {why}")
        print(f"    → 登记 View: {vid}  方向 {direction} {MAG}%/{HORIZON}天")

    # 快照基线价，供日后打分
    snap = {c: {"name": n, "dir": dr, "view_id": vid, "px": px,
                "pb": pb, "roe": roe, "pct": pct, "date": "2026-12-05"}
            for c, n, dr, vid, px, pb, roe, pct in created}
    path = os.path.join(HERE, "out", "baseline.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)

    print()
    print("=" * 68)
    print(f"新增 {len(created)} 条 View（账本原有 {before} 条）")
    print(f"基线已存：{path}")
    print(f"账本统计：{led.stats()}")
    print("=" * 68)
    print("到期评分日：2027-02-03（60 天后）")


if __name__ == "__main__":
    main()
