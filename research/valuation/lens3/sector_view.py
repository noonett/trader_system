# -*- coding: utf-8 -*-
"""按行业汇总权证定价。

数据限制说明：
    东财的港股财务指标接口没有行业字段，我也没有可靠的港股行业分类源。
    但有权证覆盖的标的只有 32 个，手工归类比用错误分类更可靠。

分类原则：按主营业务，不按注册地或指数成分。
"""
from __future__ import annotations

import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
GAP = os.path.join(OUT, "warrant_gap_final.csv")

SECTOR = {
    # 互联网与平台
    "00700": "互联网平台", "09988": "互联网平台", "03690": "互联网平台",
    "09618": "互联网平台", "01024": "互联网平台", "09999": "互联网平台",
    "09888": "互联网平台", "02513": "互联网平台",
    # 半导体
    "00981": "半导体", "01347": "半导体",
    # 消费电子与硬件
    "01810": "消费电子", "00992": "消费电子", "02018": "消费电子",
    # 新能源
    "01211": "新能源车", "03750": "新能源车", "02015": "新能源车",
    # 消费品牌
    "09992": "消费品牌", "02020": "消费品牌", "02331": "消费品牌",
    # 博彩旅游
    "01928": "博彩旅游",
    # 银行
    "00005": "银行", "01398": "银行", "00939": "银行", "03988": "银行",
    "03968": "银行", "01288": "银行",
    # 保险
    "01299": "保险", "02318": "保险",
    # 交易所与综合金融
    "00388": "交易所",
    # 能源
    "00857": "能源", "00883": "能源",
    # 材料
    "02899": "材料",
    # 医药
    "02269": "医药",
}


def main():
    d = pd.read_csv(GAP, dtype={"code": str, "und": str})
    d["sector"] = d.und.map(SECTOR)
    miss = d[d.sector.isna()].und.unique()
    if len(miss):
        print(f"⚠️ 未归类的标的（已排除）：{list(miss)}\n")
    d = d.dropna(subset=["sector"])

    # 按标的先聚合（每个标的的 IV 中位与价差中位）
    by_firm = (d.groupby(["und", "und_name", "sector"])
                 .agg(n=("code", "count"), iv=("iv", "median"),
                      rv_now=("rv_now", "first"),
                      own_mean=("own_mean", "first"),
                      exp_rv=("exp_rv", "first"),
                      gap=("gap", "median"))
                 .reset_index())

    print("=" * 96)
    print("一、行业汇总（按价差排序：正=便宜，负=贵）")
    print("=" * 96)
    g = (by_firm.groupby("sector")
         .agg(n_firm=("und", "count"), n_warr=("n", "sum"),
              iv_med=("iv", "median"), exp_rv_med=("exp_rv", "median"),
              gap_med=("gap", "median"), gap_min=("gap", "min"),
              gap_max=("gap", "max"))
         .reset_index().sort_values("gap_med", ascending=False))
    print(f"{'行业':10s}{'标的':>4s}{'权证':>4s}{'IV中位':>8s}{'预期波动':>9s}"
          f"{'价差中位':>9s}{'区间':>18s}  判定")
    for r in g.itertuples():
        v = "✅ 便宜" if r.gap_med > 3 else ("❌ 偏贵" if r.gap_med < -3 else "· 合理")
        rng = f"{r.gap_min:+.0f} ~ {r.gap_max:+.0f}pp"
        print(f"{r.sector:10s}{r.n_firm:>4d}{r.n_warr:>4d}{r.iv_med:>7.1f}%"
              f"{r.exp_rv_med:>8.1f}%{r.gap_med:>+8.1f}pp{rng:>18s}  {v}")

    print()
    print("=" * 96)
    print("二、逐标的明细（每行一个标的，括号内为权证数）")
    print("=" * 96)
    for sec in g.sector.tolist():
        s = by_firm[by_firm.sector == sec].sort_values("gap", ascending=False)
        print(f"\n【{sec}】")
        for r in s.itertuples():
            v = "✅" if r.gap > 3 else ("❌" if r.gap < -3 else "· ")
            print(f"  {v} {r.und_name[:12]:13s}({r.n:2d}张)  "
                  f"IV {r.iv:5.1f}%  当前波动 {r.rv_now:5.1f}%  "
                  f"自身均值 {r.own_mean:5.1f}%  预期 {r.exp_rv:5.1f}%  "
                  f"价差 {r.gap:+6.1f}pp")

    # 行业层面的规律
    print()
    print("=" * 96)
    print("三、行业层面的规律")
    print("=" * 96)
    hi = g[g.gap_med > 0]
    lo = g[g.gap_med < -5]
    print(f"  价差为正（期权便宜）的行业：{hi.sector.tolist() if len(hi) else '无'}")
    print(f"  价差低于 −5pp（明显偏贵）的行业：{lo.sector.tolist() if len(lo) else '无'}")
    print()
    print("  按 IV 水平看（最高）：")
    for r in g.sort_values("iv_med", ascending=False).head(5).itertuples():
        print(f"    {r.sector:10s} IV {r.iv_med:5.1f}%   价差 {r.gap_med:+6.1f}pp")
    print("  按 IV 水平看（最低）：")
    for r in g.sort_values("iv_med").head(5).itertuples():
        print(f"    {r.sector:10s} IV {r.iv_med:5.1f}%   价差 {r.gap_med:+6.1f}pp")

    by_firm.to_csv(os.path.join(OUT, "sector_firm.csv"), index=False,
                   encoding="utf-8-sig")
    g.to_csv(os.path.join(OUT, "sector_summary.csv"), index=False,
             encoding="utf-8-sig")

    # 全市场（不仅权证覆盖）的行业波动水平
    print()
    print("=" * 96)
    print("四、说明")
    print("=" * 96)
    print("  以上仅覆盖「有认沽/认购权证发行」的 32 个标的。")
    print("  港股 2,216 只可交易股票中，有期权覆盖的不到 1.5%，")
    print("  且集中在大型股——因此行业结论只适用于大盘股，不能代表全市场。")


if __name__ == "__main__":
    main()
