# -*- coding: utf-8 -*-
"""处理盈亏比 <1 的 49 条：不删除，改为分层标记。

为什么不能删：
    这 127 条是「规则在时点 T 对全市场机械执行」的结果。
    删掉其中 49 条，等于用「事后才知道盈亏比」去筛样本——
    这叫选择偏差，会让命中率统计失去意义。

正确做法：
    保留全部 127 条用于打分（测「规则的方向判断准不准」）
    另外标记 tradable，单独打分（测「R:R 过滤有没有增量价值」）
    两者对比才知道 R:R 筛选是否值得。
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, "out", "ledger.json")


def main():
    with open(LEDGER, encoding="utf-8") as f:
        rows = json.load(f)

    n_ok = n_bad = 0
    for r in rows:
        rr = r.get("rr_ratio")
        if rr is None:
            continue
        tradable = rr >= 1.0
        r["tradable"] = tradable
        r["cohort"] = "A_tradable" if tradable else "B_nontradable"
        if tradable:
            n_ok += 1
        else:
            n_bad += 1

    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    print(f"分层标记完成：可交易 {n_ok} 条 / 不可交易 {n_bad} 条")
    print()
    print("=" * 68)
    print("为什么保留不可交易的 49 条")
    print("=" * 68)
    print("这 127 条是规则在 2026-12-05 对全市场机械执行的结果。")
    print("若只保留 78 条，等于用「事后才知的盈亏比」筛样本——")
    print("命中率统计会均值回归到筛选标准本身，失去检验能力。")
    print()
    print("打分时将分三层报：")
    print("  全体 127 条  → 规则的方向判断准不准（无选择偏差）")
    print("  可交易 78 条  → 加上 R:R 过滤后的实际战绩")
    print("  不可交易 49 条 → 作为对照组；若它命中率更高，")
    print("                   说明 R:R 过滤反而有害，应停用")


if __name__ == "__main__":
    main()
