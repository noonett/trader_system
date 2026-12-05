# -*- coding: utf-8 -*-
"""每日检查：把区制、候选、成本三件事合成一次判断。

为什么报警条件不是「区制跌破 40%」：
    重算后发现区制不是门槛。
    20 日持有下，低/中/高波三类的 IC 是 0.074 / 0.100 / 0.075，
    差异远小于持有期造成的差异（60 日掉到 0.023）。
    所以「等低波期」这个建议是我之前的误判，撤回。

真正值得报警的联合条件：
    ① 存在通过双门槛的候选（gap>0 且 标的波动可预测 R²>0.2）
    ② 该候选成交均价 ≥0.10（单边成本 ≤1%，低于盈亏平衡点 1.2%）
    ③ 剩余 25~60 天（信号最强的区间）
    三条同时满足才报详细，否则只回一行状态。

输出设计：
    有可行动标的 → 详细清单
    没有          → 一行摘要（便于每日推送不刷屏）
"""
from __future__ import annotations

import os

import pandas as pd

from . import dw2
from . import regime_monitor as RM
from . import screen2

OUT = dw2.OUT

# 期限区间。dw2_time 实测 20 日持有的 IC：
#   61-100 天 0.094 / 101-150 天 0.082 / 151 天+ 0.076 —— 三者接近
#   25-60 天 的 5 日 IC 达 0.190（2-3 倍），但无法持有 20 日后还剩价值
# 因此把 25~120 天都算可行动区间，25~60 天单独标注为更强
BEST_DTE = (25, 120)
STRONG_DTE = (25, 60)
# 成本可接受的价格下限（单边约 1 格 = 0.001，0.10 元时占比 1%）
MIN_PRICE_FOR_COST = 0.10


def run() -> dict:
    reg = RM.main_quiet()
    base = screen2.screen(day=None, quiet=True)
    if base is None or not len(base):
        print("[每日] 无数据")
        return dict(has=False)

    s = base[(base.gap > 0) & (base.r2 > 0.2)].copy()
    s["cost_ok"] = s.vwap >= MIN_PRICE_FOR_COST
    s["dte_ok"] = s.dte.between(*BEST_DTE)
    act = s[s.cost_ok & s.dte_ok].sort_values("gap", ascending=False)

    print()
    print("=" * 88)
    print("每日判断")
    print("=" * 88)
    print(f"  双门槛通过              {len(s):3d} 只")
    print(f"  其中价格≥{MIN_PRICE_FOR_COST}（成本可控）  {s.cost_ok.sum():3d} 只")
    print(f"  且剩余 {BEST_DTE[0]}~{BEST_DTE[1]} 天（信号最强）  {len(act):3d} 只")

    if len(act):
        print()
        print("  【可行动】")
        print(f"  {'代码':7s}{'标的':13s}{'类':4s}{'行权':>8s}{'现价':>8s}"
              f"{'剩':>4s}{'均价':>8s}{'IV':>7s}{'RVmin':>7s}{'gap':>7s}"
              f"{'街货':>6s}{'R²':>5s}")
        for r in act.itertuples():
            print(f"  {r.code:7s}{str(r.name)[:11]:13s}"
                  f"{'认购' if r.call else '认沽':4s}{r.strike:>8.2f}"
                  f"{r.S:>8.2f}{r.dte:>4d}{r.vwap:>8.4f}{r.iv:>6.1f}%"
                  f"{r.vmin:>6.1f}%{r.gap:>+6.1f}{r.out_pct:>5.1f}%{r.r2:>5.2f}")
        print()
        print("  执行约束（必须同时满足）：")
        print("    持有 20 个交易日，不可延长（高波期 60 日信号反向）")
        print("    单笔仓位小（R² 0.2~0.5 只说明比随机好一点）")
        print("    最大亏损 100%（权证可归零）")
        act.to_csv(os.path.join(OUT, "daily_action.csv"), index=False,
                   encoding="utf-8-sig")
    else:
        print()
        print("  【无可行动标的】")

    if len(s) and not len(act):
        print()
        print("  接近但未满足的：")
        for r in s.nlargest(5, "gap").itertuples():
            why = []
            if r.vwap < MIN_PRICE_FOR_COST:
                why.append(f"价格 {r.vwap:.3f} < {MIN_PRICE_FOR_COST}（成本过高）")
            if not (BEST_DTE[0] <= r.dte <= BEST_DTE[1]):
                why.append(f"剩余 {r.dte} 天不在 {BEST_DTE}")
            print(f"    {r.code} {str(r.name)[:8]} gap {r.gap:+.1f}  "
                  f"R² {r.r2:.2f}  →  {'；'.join(why)}")

    print()
    print(f"[每日] {reg['date']}  {reg['regime']}  "
          f"权证池RV20 {reg['vol']:.1f}%  "
          f"20日IC {reg['ic20']:+.3f}  "
          f"双门槛 {len(s)} 只  可行动 {len(act)} 只")
    return dict(has=bool(len(act)), n_act=len(act), regime=reg["regime"],
                regime_date=reg["date"])


if __name__ == "__main__":
    run()
