# -*- coding: utf-8 -*-
"""重算交易计划：目标价改为「PB 回归自身中位数」的空间，止损按波动率。

原设计的问题：
    目标拍 10%、止损 20% → 盈亏比 0.5:1，需 67% 胜率保本。
    而方向 IC≈0（胜率约 50%）→ 数学上必然负期望。

修正原则：
    目标 = 现在 PB 回到自身历史中位数时对应的股价涨幅（有依据，不是拍的）
    止损 = max(15%, 2.5 × 60日年化波动) —— 让止损幅度跟标的波动匹配
    若修正后盈亏比仍 < 1，明确标注「不建议执行」，而不是硬凑
"""
from __future__ import annotations

import json
import math
import os
import re

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2 = os.path.join(OUT, "l2.csv")
KL = os.path.join(OUT, "kline_cache")
FA = os.path.join(OUT, "fin_annual")
LEDGER = os.path.join(OUT, "ledger.json")

HKDCNY = 6.6642 / 7.78
LAG = pd.Timedelta(days=90)
RISK_PER_TRADE = 0.005
MAX_UPSIDE = 40.0        # 目标涨幅上限
HALF_REVERT = 0.5        # 只走一半回中位数（中位数含泡沫期，全回归会高估）
MIN_STOP = 15.0
MAX_STOP = 35.0
VOL_MULT = 1.2
MIN_RR = 1.0


def median_pb(code: str, cur_pb: float | None):
    """历史 PB 中位数 + 60 日年化波动。"""
    kp = os.path.join(KL, f"{code}.csv")
    ap = os.path.join(FA, f"{code}.json")
    if cur_pb is None or cur_pb <= 0 or not os.path.exists(kp) or not os.path.exists(ap):
        return None, None
    try:
        kl = pd.read_csv(kp)
        kl["date"] = pd.to_datetime(kl["date"])
        with open(ap, encoding="utf-8") as f:
            ann = json.load(f)
        if not ann:
            return None, None
        fn = pd.DataFrame(ann)
        fn["eff"] = pd.to_datetime(fn["rd"]) + LAG
        m = pd.merge_asof(kl.sort_values("date"), fn[["eff", "bps"]].sort_values("eff"),
                          left_on="date", right_on="eff", direction="backward").dropna(subset=["bps"])
        if len(m) < 200:
            return None, None
        hist = m.px * HKDCNY / m.bps
        ret = m.px.pct_change().dropna()
        sig = float(ret.tail(60).std() * math.sqrt(252) * 100)
        return float(hist.median()), sig
    except Exception:  # noqa: BLE001
        return None, None


def main():
    d = pd.read_csv(L2, dtype={"code": str})
    d["code"] = d["code"].str.zfill(5)
    d = d.set_index("code")
    with open(LEDGER, encoding="utf-8") as f:
        rows = json.load(f)

    fixed = 0
    for r in rows:
        code = r["target"]
        if code not in d.index:
            continue
        s = d.loc[code]
        cur_pb = float(s.l2_pb) if pd.notna(s.l2_pb) else None
        med, sig = median_pb(code, cur_pb)
        is_w = bool(re.match(r"^\d{5}\s", str(r.get("instrument", ""))))
        entry = r.get("entry_price")
        if not entry or entry <= 0:
            continue
        up = r["direction"] == "up"

        # ---- 止损：跟波动率匹配
        stop_pct = max(MIN_STOP, VOL_MULT * sig) if sig else (37.0 if is_w else 20.0)
        stop_pct = min(stop_pct, MAX_STOP)

        # ---- 目标：PB 回归中位数
        if med and cur_pb and cur_pb > 0:
            upside = (med / cur_pb - 1) * 100 * HALF_REVERT
            if not up:
                upside = -abs(upside)
            upside = max(min(upside, MAX_UPSIDE), -MAX_UPSIDE) if up else \
                     min(max(upside, -MAX_UPSIDE), 0)
        else:
            upside = 10.0 if up else -10.0

        # 目标必须与方向一致
        if up and upside <= 0:
            upside = 10.0
        if (not up) and upside >= 0:
            upside = -10.0

        rr = abs(upside) / stop_pct
        sign = 1 if up else -1
        r["stop_pct"] = round(stop_pct, 1)
        r["target_pct"] = round(upside, 1)
        r["stop_price"] = round(entry * (1 - sign * stop_pct / 100), 4)
        r["target_price"] = round(entry * (1 + sign * abs(upside) / 100), 4)
        r["rr_ratio"] = round(rr, 2)
        r["position_pct"] = round(RISK_PER_TRADE * 100 / stop_pct * 100, 2)
        r["design_ok"] = rr >= MIN_RR
        if rr < MIN_RR:
            r["conflict"] = (str(r.get("conflict", "")) +
                             f"\n⚠️ **盈亏比 {rr:.2f}:1 低于 1，不建议执行**——"
                             f"目标 {abs(upside):.0f}% / 止损 {stop_pct:.0f}%，"
                             f"需胜率 >{1/(1+rr)*100:.0f}% 才保本。")
        fixed += 1

    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    ok = sum(1 for r in rows if r.get("design_ok"))
    print(f"重算 {fixed} 条")
    print(f"  盈亏比 ≥1（可执行）：{ok}")
    print(f"  盈亏比 <1（不建议）：{fixed-ok}")
    print()
    print("=== 盈亏比分布 ===")
    rr = [r.get("rr_ratio") for r in rows if r.get("rr_ratio")]
    s = pd.Series(rr)
    print(s.describe(percentiles=[.25, .5, .75]).round(2).to_string())
    print()
    print("=== 目标涨幅分布（%）===")
    tg = pd.Series([r.get("target_pct") for r in rows if r.get("target_pct") is not None])
    print(tg.describe(percentiles=[.25, .5, .75]).round(1).to_string())


if __name__ == "__main__":
    main()
