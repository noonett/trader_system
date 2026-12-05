# -*- coding: utf-8 -*-
"""演示：三层分离 + 同一 View 的正股/权证对比。"""
from __future__ import annotations

import datetime as dt
import math
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3.core import (  # noqa: E402
    Fact, Metric, View, Ledger, bs, delta, theta_per_day, ncdf, compare_instruments,
)

S = requests.Session()
S.trust_env = False
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}
TODAY = dt.date.today()
R, Q = 0.04, 0.01


def quote(code: str):
    r = S.get(f"https://qt.gtimg.cn/q=hk{code}", headers=H, timeout=15,
              proxies={"http": None, "https": None})
    return r.text.split("~")


def main():
    # ---------------- L1
    f_stock = quote("00700")
    spot = float(f_stock[3])
    asof = TODAY.isoformat()

    f_w = quote("14444")
    name = f_w[1]
    i = f_w.index(name, 2)
    K = float(f_w[i - 1]); ratio = float(f_w[i - 2]); exp = f_w[i + 1]
    mid = float(f_w[3])
    dte = (dt.date.fromisoformat(exp) - TODAY).days
    T = dte / 365.0

    facts = [
        Fact("00700", "price", spot, asof, "tencent"),
        Fact("14444", "strike", K, asof, "tencent", "terms"),
        Fact("14444", "ratio", ratio, asof, "tencent", "terms"),
        Fact("14444", "mid", mid, asof, "tencent"),
        Fact("14444", "expiry", exp, asof, "tencent", "terms"),
    ]
    print("=" * 64)
    print("L1 基础数据（事实，无解释）")
    print("=" * 64)
    for f in facts:
        print(f"  {f.code:6s} {f.field:8s} = {f.value!s:12s} [{f.asof} {f.source}]")

    # ---------------- L2
    lo, hi = 0.01, 3.0
    for _ in range(70):
        m = (lo + hi) / 2
        if bs(spot, K, T, m, call=False) / ratio < mid:
            lo = m
        else:
            hi = m
    iv = (lo + hi) / 2
    dl = abs(delta(spot, K, T, iv, call=False))
    theta = theta_per_day(spot, K, T, iv, call=False)
    notional_lev = spot / (mid * ratio)
    eff_lev = notional_lev * dl
    be = K - mid * ratio
    need = (spot - be) / spot * 100

    metrics = [
        Metric("14444", "iv", round(iv * 100, 2), "Black-Scholes 反解"),
        Metric("14444", "delta", round(dl, 3), "BS 一阶导 dP/dS"),
        Metric("14444", "notional_leverage", round(notional_lev, 2),
               "S0 / (mid * ratio)"),
        Metric("14444", "effective_leverage", round(eff_lev, 2),
               "notional_leverage * |delta|"),
        Metric("14444", "theta_per_day_pct", round(theta, 2),
               "P(T-1/365)/P(T) - 1"),
        Metric("14444", "breakeven_drop_pct", round(need, 2),
               "(S0 - (K - mid*ratio)) / S0"),
    ]
    print()
    print("=" * 64)
    print("L2 领域数据（确定性计算，不含任何判断）")
    print("=" * 64)
    for m in metrics:
        print(f"  {m.name:22s} = {m.value:>10}   [{m.formula}]")

    # ---------------- L3
    MAG = 10.0
    view = View(target="00700", direction="down", magnitude_pct=MAG,
                horizon_days=dte,
                basis="PB 8年1%分位 + ROE 19.5% + IV低于HV",
                confidence=0.25)
    print()
    print("=" * 64)
    print("L3 方向判断（主观、可错、必须登记）")
    print("=" * 64)
    print(f"  view_id = {view.view_id} | {view.target} {view.direction} "
          f"{view.magnitude_pct}% / {view.horizon_days}天")
    print(f"  依据    = {view.basis}")
    print(f"  置信度  = {view.confidence}")

    # ---------------- 工具对比
    print()
    print("=" * 64)
    print(f"工具对比：同一 View（跌 {MAG}%，{dte} 天内到期）")
    print("=" * 64)
    res = compare_instruments(view, warrant=dict(
        spot=spot, strike=K, ratio=ratio, mid=mid, call=False,
        delta_val=dl, theta_per_day_pct=theta))
    for r in res:
        print(f"\n  【{r['instrument']}】")
        print(f"    情景收益     : {r['ret_pct']:+.1f}%")
        print(f"    有效杠杆     : {r['leverage']:.2f}x")
        if r["instrument"] == "权证":
            print(f"    到期结算价   : {r['terminal_price']}")
            print(f"    每份内在价值 : {r['intrinsic_per_warrant']}")
            print(f"    每日时间衰减 : {r['time_decay_per_day_pct']:+.2f}%")
        _ml = r["max_loss_pct"]
        _txt = f"{_ml:.0f}%" if _ml is not None else "无上限（见注）"
        print(f"    最大亏损     : {_txt}")
        print(f"    {r['note']}")

    # ---------------- 概率
    print()
    print("=" * 64)
    print("关键：这个 View 需要多大概率才划算？")
    print("=" * 64)

    def p_below(level):
        d2 = (math.log(spot / level) + (R - Q - 0.5 * iv ** 2) * T) / (iv * math.sqrt(T))
        return ncdf(-d2)

    p_be = p_below(be)
    p_mag = p_below(spot * (1 - MAG / 100))
    print(f"  按 IV {iv*100:.1f}% 隐含：")
    print(f"    跌到保本点 {be:.2f}（−{need:.1f}%）的概率 = {p_be*100:.1f}%")
    print(f"    跌 {MAG:.0f}% 的概率 = {p_mag*100:.1f}%")
    w_ret = res[1]["ret_pct"]
    print()
    print(f"  权证：{p_be*100:.0f}% 概率保本以上，"
          f"{100-p_be*100:.0f}% 概率亏损（渐进，非全损）")
    print(f"        若真跌 {MAG:.0f}%，收益 {w_ret:+.0f}%")
    print(f"  正股：跌 {MAG:.0f}% 赚 {res[0]['ret_pct']:+.1f}%，"
          f"涨 {MAG:.0f}% 亏约 {MAG:.0f}%")

    # ---------------- 账本
    led = Ledger(os.path.join(os.path.dirname(__file__), "out", "ledger_demo.json"))
    vid = led.add(view)
    print()
    print(f"已登记 L3 账本：{vid}")
    print(f"账本统计：{led.stats()}")


if __name__ == "__main__":
    main()
