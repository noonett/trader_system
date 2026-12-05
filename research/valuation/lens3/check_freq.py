# -*- coding: utf-8 -*-
"""检查 3 月报告的 2,052 条：是季报还是财年结束的年报？

为什么重要：
    我的 PIT ROE 公式：eps_ttm = eps(本期累计) + eps(上年全年) − eps(上年同期累计)
    对累计季报正确，对「非 12 月财年的年报」错误。

判据：
    若某公司同时有 3 月和 12 月报告 → 3 月是 Q1，12 月是年报
    若某公司只有 3 月、没有 12 月 → 3 月就是它的年报（财年 3 月结束）
"""
from __future__ import annotations

import json
import os
from collections import defaultdict

import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    fh = os.path.join(OUT, "fin_hist")
    months = defaultdict(lambda: defaultdict(int))   # code -> month -> count
    allc = []
    for f in os.listdir(fh):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            js = json.loads(open(os.path.join(fh, f), encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(js, list):
            continue
        allc.append(code)
        for r in js:
            rd = r.get("rd")
            if rd:
                months[code][int(rd[5:7])] += 1

    print("=" * 88)
    print("一、报告月份的组合模式")
    print("=" * 88)
    pat = defaultdict(int)
    for c, mm in months.items():
        pat[tuple(sorted(mm))] += 1
    print(f"  {'月份组合':28s}{'公司数':>8s}")
    for k, v in sorted(pat.items(), key=lambda x: -x[1])[:10]:
        print(f"  {str(k):28s}{v:>8d}")

    print()
    print("=" * 88)
    print("二、3 月报告属于哪一类")
    print("=" * 88)
    has3 = [c for c, mm in months.items() if 3 in mm]
    has3_no12 = [c for c in has3 if 12 not in months[c]]
    has3_has12 = [c for c in has3 if 12 in months[c]]
    print(f"  有 3 月报告的公司：{len(has3)}")
    print(f"    同时有 12 月（→3月是Q1）  {len(has3_has12)}  {has3_has12[:6]}")
    print(f"    没有 12 月（→3月是年报）   {len(has3_no12)}  {has3_no12[:6]}")

    print()
    print("=" * 88)
    print("三、9 月报告属于哪一类")
    print("=" * 88)
    has9 = [c for c, mm in months.items() if 9 in mm]
    has9_no12 = [c for c in has9 if 12 not in months[c]]
    print(f"  有 9 月报告的公司：{len(has9)}")
    print(f"    同时有 12 月（→9月是Q3）  {len(has9)-len(has9_no12)}")
    print(f"    没有 12 月（→9月是年报）   {len(has9_no12)}  {has9_no12[:6]}")

    print()
    print("=" * 88)
    print("四、受影响范围")
    print("=" * 88)
    total = len(allc)
    bad = set(has3_no12) | set(has9_no12)
    print(f"  全部 {total} 只   非 12 月财年（年报在 3 或 9 月）{len(bad)} 只 "
          f"({len(bad)/total*100:.1f}%)")
    print(f"  → 这些公司的 ROE 用了错误的 TTM 公式")

    print()
    print("=" * 88)
    print("五、修复方案")
    print("=" * 88)
    print("  对每只股票识别其财年结束月（报告最密集的月份，通常是 12 或 3/9）")
    print("  年报（财年末）= eps 直接用")
    print("  其他期 = eps(本期累计) + eps(上一财年) − eps(上年同期累计)")


if __name__ == "__main__":
    main()
