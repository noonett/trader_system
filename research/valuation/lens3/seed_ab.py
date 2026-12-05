# -*- coding: utf-8 -*-
"""登记两张高赔率权证，并完整记录分析、反证条件、与规则的冲突。

这不是"再补两条观点"，而是一个**对照实验**：
    规则派 R1（估值分位）说腾讯涨
    赔率派（低 IV + 高有效杠杆）说腾讯跌
    小米不在规则内，单独记录，检验"规则外标的"是否更值得做
三个月后看谁对。两条都必须能被证伪。
"""
from __future__ import annotations

import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3.core import Ledger, View  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, "out", "ledger.json")
HORIZON = 31          # 两张证都是 31 天到期（2027-01-05）
MAG = 10.0
CONF = 0.30


def main():
    led = Ledger(LEDGER)

    views = [
        View(
            target="00700", direction="down", magnitude_pct=MAG,
            horizon_days=HORIZON, confidence=CONF,
            basis="赔率派：IV 27.7% 为全市场最低 + 有效杠杆 14.13x",
            thesis=(
                "【为什么做空】不是因为基本面看空——恰恰相反，L2 显示腾讯 PB 2.15 "
                "处 8 年 1% 分位、ROE 19.5%、PE 11.0，是历史最便宜区间。\n"
                "【这条观点押的是什么】押的不是基本面，是波动率定价错配："
                "腾讯的引伸波幅 27.7% 显著低于同池标的（小米 44.8%、中芯 54.7%、"
                "华虹 60%+），而历史波幅与它们同级。低 IV 意味着期权便宜，"
                "买方向正确的期权等于用低价买波动率。\n"
                "【与 R1 的冲突】R1 规则（PB分位<10% 且 ROE>10%）对腾讯给出的是 up。"
                "这条 down 是故意的反向下注，用于检验『低 IV 高杠杆』能否战胜『估值分位』。"
                "两者只能对一个。\n"
                "【如果错了会怎样】腾讯横盘或上涨，权利金随时间归零；"
                "31 天到期，无中途等待空间。"
            ),
            instrument="14444 腾讯国君七一沽Ａ",
            instrument_params=(
                "行权价 338.88 / 换股比率 100 / 现价 0.127 / 到期 2027-01-05 / "
                "IV 27.7% / Delta 0.54 / 名义杠杆 26.3x / 有效杠杆 14.13x / "
                "保本点 326.18（需跌 2.46%）/ 时间衰减约 1.24%/天"
            ),
            invalidation=(
                "① 腾讯站上 345（回到近 20 日均线上方）→ 方向假设失效，止损；"
                "② 权利金跌破 0.08（−37%）→ 时间价值耗损超预期；"
                "③ IV 从 27.7% 降到 22% 以下 → 波动率假设失效，即使方向对也难赚。"
            ),
            conflict=(
                "与已登记的 R1 up 观点（view_id a885f83084c1）方向相反。"
                "同一标的同时存在两条相反观点，是刻意设计的对照实验，不是错误。"
            ),
        ),
        View(
            target="01810", direction="up", magnitude_pct=MAG,
            horizon_days=HORIZON, confidence=0.22,
            basis="规则外：小米 ROE 9.0% 不满足 R1 的 >10%，单独检验",
            thesis=(
                "【为什么做多】小米 PB 1.95 处 8 年 23% 分位、PE 21.6、ROE 9.0%，"
                "估值不算极端，但认购证的有效杠杆 10.94x 是认购端最高。\n"
                "【这条观点押的是什么】押的是『方向对时杠杆放大收益』，"
                "而非小米本身被低估。低置信度 0.22 反映了这一点。\n"
                "【与规则的关系】小米 ROE 9.0% < 10%，不满足 R1，因此不在 125 条"
                "规则观点之内。这条是规则外的独立记录，用于检验："
                "『非规则标的 + 高杠杆工具』是否比规则标的更值得做。\n"
                "【如果错了会怎样】30 天到期，小米不涨即归零；"
                "认购证 IV 44.8% 高于腾讯，买贵的波动率是双重不利。"
            ),
            instrument="14448 小米国君七一购Ａ",
            instrument_params=(
                "行权价 24.68 / 换股比率 10 / 现价 0.099 / 到期 2027-01-04 / "
                "IV 44.8% / Delta 0.45 / 名义杠杆 24.3x / 有效杠杆 10.94x / "
                "小米现价 24.02（价内 2.7%）"
            ),
            invalidation=(
                "① 小米跌破 23.0（−4.3%）→ 转价外，Delta 快速衰减；"
                "② 权利金跌破 0.06（−39%）→ 止损；"
                "③ 若 IV 从 44.8% 回落至 35% → 波动率溢价消失，方向对也难赚。"
            ),
            conflict=(
                "不满足 R1（ROE 9.0% < 10%），属规则外标的。"
                "登记它是为了与规则内的 109 条 up 做对照，"
                "检验规则筛选是否真的比『高杠杆』更有价值。"
            ),
        ),
    ]

    print("=" * 70)
    print(f"登记对照实验 | {dt.date.today()} | 窗口 {HORIZON} 天 | 到期 2027-01-05")
    print("=" * 70)
    for v in views:
        vid = led.add(v)
        print(f"\n{v.target} {v.direction.upper()}  view_id = {vid}")
        print(f"  工具: {v.instrument}")
        print(f"  置信: {v.confidence}")
        print(f"  冲突: {v.conflict[:60]}...")

    st = led.stats()
    print()
    print("=" * 70)
    print(f"账本总计 {st['total']} 条 | 已打分 {st['n']} | open {st['open']}")
    print("=" * 70)


if __name__ == "__main__":
    main()
