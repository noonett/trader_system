# -*- coding: utf-8 -*-
"""为所有 View 补上可执行交易计划：入场 / 止损价 / 目标价 / 盈亏比 / 仓位 / 催化剂。

仓位用「固定风险法」：
    单笔最大亏损 = 总资金 × RISK_PER_TRADE
    仓位 = RISK_PER_TRADE / 止损幅度

这一步会暴露一个此前被掩盖的设计问题：
    R1/R2 预注册的是「10% 目标 / 20% 止损」→ 盈亏比只有 0.5:1，
    需要 67% 胜率才保本。这个必须显式标出来，不能藏。
"""
from __future__ import annotations

import json
import os
import re
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2 = os.path.join(OUT, "l2.csv")
LEDGER = os.path.join(OUT, "ledger.json")

RISK_PER_TRADE = 0.005      # 单笔风险预算：总资金 0.5%
STOP_STOCK = 20.0           # 正股止损幅度（%）
STOP_WARRANT = 37.0         # 权证止损幅度（%），与此前登记的作废条件一致
TARGET_PCT = 10.0           # 预注册的目标幅度（%）


def main():
    d = pd.read_csv(L2, dtype={"code": str})
    d["code"] = d["code"].str.zfill(5)
    d = d.set_index("code")
    with open(LEDGER, encoding="utf-8") as f:
        rows = json.load(f)

    n = 0
    for r in rows:
        code = r["target"]
        if code not in d.index:
            continue
        s = d.loc[code]
        is_warrant = bool(re.match(r"^\d{5}\s", str(r.get("instrument", ""))))
        stop_pct = STOP_WARRANT if is_warrant else STOP_STOCK

        # 入场价：正股用现价；权证从 instrument_params 里取权利金
        if is_warrant:
            m = re.search(r"权利金\s*([\d.]+)", str(r.get("instrument_params", "")))
            entry = float(m.group(1)) if m else None
        else:
            entry = float(s.l1_price) if pd.notna(s.l1_price) else None
        if not entry or entry <= 0:
            continue

        up = r["direction"] == "up"
        sign = 1 if up else -1
        stop = round(entry * (1 - sign * stop_pct / 100), 4)
        target = round(entry * (1 + sign * TARGET_PCT / 100), 4)
        rr = round(TARGET_PCT / stop_pct, 2)
        pos = round(RISK_PER_TRADE * 100 / stop_pct * 100, 2)   # 占总资金 %

        r["entry_price"] = entry
        r["stop_price"] = stop
        r["target_price"] = target
        r["rr_ratio"] = rr
        r["position_pct"] = pos
        r["catalyst"] = ("无明确催化剂——规则由财报指标触发，"
                         "不依赖事件。触发时点即为财报披露后。")
        n += 1

    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    print(f"补齐交易计划 {n} 条")
    for fld in ("entry_price", "stop_price", "target_price", "rr_ratio",
                "position_pct", "catalyst"):
        k = sum(1 for r in rows if r.get(fld) not in (None, "", 0))
        print(f"  {fld:16s} {k}/{len(rows)}")

    print()
    print("=" * 66)
    print("⚠️  设计问题暴露")
    print("=" * 66)
    print(f"预注册目标是 {TARGET_PCT:.0f}%，止损 {STOP_STOCK:.0f}%（正股）"
          f"/ {STOP_WARRANT:.0f}%（权证）")
    print(f"→ 正股盈亏比 = {TARGET_PCT/STOP_STOCK:.2f} : 1")
    print(f"→ 权证盈亏比 = {TARGET_PCT/STOP_WARRANT:.2f} : 1")
    print()
    print(f"正股要保本需要胜率 > {1/(1+TARGET_PCT/STOP_STOCK)*100:.0f}%")
    print("而 11-09 回测显示方向 IC ≈ 0，即胜率约 50%。")
    print("→ **按当前参数，这个规则在数学上就是负期望。**")


if __name__ == "__main__":
    main()
