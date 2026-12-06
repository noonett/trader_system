# -*- coding: utf-8 -*-
"""容量：这个策略最多能吃多大资金。

为什么这是最后一个必须回答的问题
--------------------------------
执行成本已经测过：即使 15% 往返价差，v5 的 R 仍有 1.97（见 docs/execution_cost.md）。
但那个测试只改了「成交价」，没改「能不能成交」。

本模块回答：给定一个资金规模，规则还能选出多少可执行的标的，
以及资金变大时 R 怎么衰减。

三个容量约束
------------
    ① 进场：发行商当日卖出金额 × 参与率
       你买入的对手盘是发行商，他当天愿意卖多少是硬上限
    ② 出场：发行商当日买入金额 × 参与率
       20 天后你想卖，得有人接，发行商当天愿意买多少同理
    ③ 流通盘：街货市值 × 最大持仓占比
       买太多就等于把整只权证收走了，之后没人跟你交易

取三者最小作为单张权证的仓位上限。

这只用港交所 DWRC 的字段，没有任何估算：
    buy_n / buy_px    发行商买入数目与均价（= 投资者卖出的对手盘）
    sell_n / sell_px  发行商卖出数目与均价（= 投资者买入的对手盘）
    outstanding       街货量
    vwap              成交均价

必须承认的局限
--------------
· 参与率 10% 是假设，不是测量。真实能吃掉多少取决于发行商意愿，没有订单簿验证不了。
· 发行商当天的量本身是被当天需求拉出来的：你要的量远大于历史平均时，
  发行商会扩容（街货量能涨），所以这里偏保守。
· 反过来，发行商也可能在你建仓后收窄报价把你锁住，这里没法建模。

用法
    python -m alpha.lens3.capacity
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from . import dwcore
from . import sample
from . import stats as st

H = 20
PARTICIPATION = 0.10      # 假设最多吃发行商当日成交量的 10%
MAX_FLOAT_PCT = 0.05      # 假设最多持有街货量的 5%


def limits(part: float = PARTICIPATION,
           max_float: float = MAX_FLOAT_PCT) -> pd.DataFrame:
    """给每个 (code, date) 算单张权证的港币仓位上限。

    用统一面板的 with_raw=True（而不是再单独 dwcore.build_panel 一次再 merge）：
    这些字段本来就在面板里，多一条路径就多一次分叉机会。
    """
    pan, _ = sample.panel(h=H, need_forward=True, with_raw=True)
    d = pan[(pan.vwap > 0) & (pan.outstanding > 0)].copy()
    d["cap_entry"] = d.sell_n.fillna(0) * d.sell_px.fillna(0) * part
    d["cap_exit"] = d.buy_n.fillna(0) * d.buy_px.fillna(0) * part
    d["cap_float"] = d.outstanding * d.vwap * max_float
    d["cap"] = d[["cap_entry", "cap_exit", "cap_float"]].min(axis=1)
    return d[["code", "date", "cap", "cap_entry", "cap_exit", "cap_float",
              "outstanding", "vwap"]]


def cmd_report(args):
    print("=" * 92)
    print("容量分析：给定资金规模，规则还能选到多少可执行标的")
    print("=" * 92)
    print(f"  参与率假设 {args.part:.0%}（发行商当日成交量的比例）")
    print(f"  单只持仓上限 {args.max_float:.0%}（街货量的比例）")
    print()

    lim = limits(args.part, args.max_float)
    w, cal = sample.panel(h=H, need_forward=True, with_raw=True)
    sub = sample.select(w, args.rule)
    m = sub.merge(lim, on=["code", "date"], how="left")
    print(f"  {args.rule} 选中 {len(m):,} 行，"
          f"能算出容量上限的 {m.cap.notna().sum():,} 行")

    c = m.cap.dropna()
    print()
    print("  单张权证的仓位上限（港币）：")
    for q in (0.10, 0.25, 0.50, 0.75, 0.90):
        print(f"    {q * 100:>4.0f}% 分位  {c.quantile(q):>12,.0f}")
    print(f"    中位        {c.median():>12,.0f}")
    print()
    print("  三个约束各自卡住多少：")
    for col, lab in (("cap_entry", "进场（发行商卖出量）"),
                     ("cap_exit", "出场（发行商买入量）"),
                     ("cap_float", "流通盘（街货市值）")):
        s = m[col].dropna()
        tight = (m.cap == m[col]).mean() * 100 if len(s) else np.nan
        print(f"    {lab:24s} 中位 {s.median():>10,.0f}   "
              f"是该行最紧约束的比例 {tight:>5.1f}%")

    # ---- 每个入场日的总容量
    per_day = m.groupby("date").cap.sum()
    print()
    print("=" * 92)
    print("每个入场日的总可部署资金（港币）")
    print("=" * 92)
    print(f"  入场日 {len(per_day)} 个")
    for q in (0.10, 0.25, 0.50, 0.75, 0.90):
        print(f"    {q * 100:>4.0f}% 分位  {per_day.quantile(q):>12,.0f}")
    print(f"    中位        {per_day.median():>12,.0f}")
    print()
    print(f"  持有 {H} 个交易日，要同时滚动约 {H} 个批次，")
    print(f"  所以稳态总资金 ≈ 每日容量 × {H}：")
    print(f"    中位情形  {per_day.median() * H / 1e6:>8.1f} 百万港币")
    print(f"    25% 情形  {per_day.quantile(0.25) * H / 1e6:>8.1f} 百万港币")
    print(f"    75% 情形  {per_day.quantile(0.75) * H / 1e6:>8.1f} 百万港币")

    # ---- 按日预算做约束后回测（预算要小到真能卡住）
    print()
    print("=" * 92)
    print("每日预算 → 能建仓的标的数 → 表现")
    print("=" * 92)
    budgets = [None] + [c for c in (5e4, 1e5, 2e5, 4e5, 8e5, 2e6)
                        if c < per_day.median() * 3]
    print(f"  {'每日预算':>10s}{'可用行数':>10s}{'保留比例':>9s}"
          f"{'R':>8s}{'95%区间':>16s}{'平均收益':>10s}{'下注':>6s}")
    for cap_hkd in budgets:
        if cap_hkd is None:
            keep, lab = m, "不限"
        else:
            mm = m.sort_values(["date", "gap"], ascending=[True, False]).copy()
            capv = mm.cap.fillna(0)
            mm["cum_before"] = capv.groupby(mm.date).cumsum() - capv
            keep = mm[mm.cum_before < cap_hkd]
            lab = f"{cap_hkd / 1e4:.0f}万"
        ev = st.evaluate(keep, cal=cal, h=H, boot=400)
        if not ev:
            print(f"  {lab:>10s}  样本不足")
            continue
        print(f"  {lab:>10s}{len(keep):>10,}"
              f"{len(keep) / len(m) * 100:>8.0f}%"
              f"{ev['R']:>8.2f}  [{ev['lo']:.2f},{ev['hi']:.2f}]"
              f"{ev['mret']:>9.1f}%{ev.get('bets', 0):>6d}")

    print()
    print("  判读：若小预算就开始塌，说明规则依赖的长尾标的根本装不下钱；")
    print("        若 R 一直稳，说明容量不是瓶颈。")


def main():
    ap = argparse.ArgumentParser(prog="capacity")
    ap.add_argument("--rule", default="put_v5")
    ap.add_argument("--part", type=float, default=PARTICIPATION)
    ap.add_argument("--max-float", type=float, default=MAX_FLOAT_PCT)
    ap.set_defaults(func=cmd_report)
    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
