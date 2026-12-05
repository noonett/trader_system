# -*- coding: utf-8 -*-
"""ROE 到底提供了什么信息？——检验它是否只是「低波动」的代理。

问题：
    gap 是「实际波动 − 隐含波动」。ROE 是「公司盈利质量」。
    两者本来无关。我把它们组合，是因为经验上 gap 只在某些 ROE 带有效。
    但如果 ROE 10~20% 的公司本来波动就低，
    那这条规则真正说的是「买低波动股票的便宜认沽」，
    ROE 只是一个绕远路的说法。

检验三步：
    ① ROE 与实际波动（vmin）的相关性
    ② 用波动率分档替代 ROE 分档，看交互是否一样
    ③ 控制波动率后，ROE 是否还有增量
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    # 用 h=20 的等权面板，它带 roe / gap / und_fwd / ret
    p = os.path.join(OUT, "panel_h20.pkl")
    d = pd.read_pickle(p)
    d["date"] = pd.to_datetime(d["date"])
    print(f"面板 {len(d):,}  标的 {d.underlying.nunique()}  {d.date.nunique()} 天")

    # 需要 vmin：从原始面板补
    core = pd.read_pickle(os.path.join(OUT, "panel_core.pkl"))
    uv = pd.read_pickle(os.path.join(OUT, "uv_core.pkl"))
    m = (core[["underlying", "date"]].drop_duplicates()
         .merge(uv, on=["underlying", "date"], how="left"))
    m["vmin"] = m[["rv20", "rv60", "rv120"]].min(axis=1)
    d = d.merge(m[["underlying", "date", "vmin"]], on=["underlying", "date"],
                how="left")
    d = d.dropna(subset=["roe", "vmin", "ret"])
    print(f"  补上实际波动后 {len(d):,}")

    print()
    print("=" * 92)
    print("一、ROE 与实际波动的关系")
    print("=" * 92)
    per = d.drop_duplicates(["underlying", "date"])
    a = per.roe.values
    b = per.vmin.values
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() > 100:
        c = np.corrcoef(a[ok], b[ok])[0, 1]
        print(f"  ROE 与 vmin 的相关系数：{c:+.3f}（n={ok.sum():,}）")
    print(f"\n  {'ROE 区间':12s}{'标的-日数':>9s}{'vmin 中位':>11s}{'vmin 25分位':>12s}")
    bands = [(-1e9, 0, "<0"), (0, 5, "0~5"), (5, 10, "5~10"),
             (10, 20, "10~20"), (20, 1e9, ">20")]
    for lo, hi, lab in bands:
        s = per[(per.roe >= lo) & (per.roe < hi)]
        if len(s) < 50:
            continue
        print(f"  {lab:12s}{len(s):>9d}{s.vmin.median():>10.1f}%"
              f"{s.vmin.quantile(.25):>11.1f}%")

    print()
    print("=" * 92)
    print("二、用波动率分档替代 ROE 分档")
    print("=" * 92)
    d["vbin"] = pd.qcut(d.vmin, 4, labels=["低波", "中低", "中高", "高波"])
    print(f"  {'波动档':8s}{'vmin范围':>18s}{'认沽·跌':>12s}{'认购·涨':>12s}")
    for b_ in d.vbin.cat.categories:
        s = d[d.vbin == b_]
        rng = f"{s.vmin.min():.0f}~{s.vmin.max():.0f}%"
        p_ = s[(~s.call) & (s.und_fwd <= 0) & (s.gap_q == 4)].ret
        c_ = s[(s.call) & (s.und_fwd > 0) & (s.gap_q == 4)].ret
        ps = f"{p_.mean()*100:+.1f}%({len(p_)})" if len(p_) > 40 else f"—({len(p_)})"
        cs = f"{c_.mean()*100:+.1f}%({len(c_)})" if len(c_) > 40 else f"—({len(c_)})"
        print(f"  {b_:8s}{rng:>18s}{ps:>12s}{cs:>12s}")

    print()
    print("=" * 92)
    print("三、控制波动率后，ROE 还有增量吗")
    print("=" * 92)
    print(f"  {'波动档':8s}{'ROE档':10s}{'认沽·跌 收益':>15s}{'样本':>6s}")
    for b_ in ("低波", "中低"):
        s0 = d[d.vbin == b_]
        for lo, hi, lab in [(0, 10, "0~10"), (10, 20, "10~20"), (20, 1e9, ">20")]:
            s = s0[(s0.roe >= lo) & (s0.roe < hi)
                   & (~s0.call) & (s0.und_fwd <= 0) & (s0.gap_q == 4)]
            if len(s) < 25:
                print(f"  {b_:8s}{lab:10s}{'—':>15s}{len(s):>6d}")
                continue
            print(f"  {b_:8s}{lab:10s}{s.ret.mean()*100:>+14.1f}%{len(s):>6d}")

    print()
    print("=" * 92)
    print("四、对照：同一波动档内，ROE 高 vs 低")
    print("=" * 92)
    for b_ in d.vbin.cat.categories:
        s = d[(d.vbin == b_) & (~d.call) & (d.und_fwd <= 0) & (d.gap_q == 4)]
        lo = s[s.roe < 10].ret
        hi = s[(s.roe >= 10) & (s.roe < 20)].ret
        if len(lo) < 25 or len(hi) < 25:
            continue
        print(f"  {b_:8s} ROE<10: {lo.mean()*100:+6.1f}%({len(lo):>4d})   "
              f"ROE 10~20: {hi.mean()*100:+6.1f}%({len(hi):>4d})   "
              f"差 {(hi.mean()-lo.mean())*100:+.1f}pp")

    print()
    print("=" * 92)
    print("结论判据")
    print("=" * 92)
    print("  若 ROE 与 vmin 高度负相关（<-0.5），说明 ROE 主要是波动率的代理。")
    print("  若控制波动率后 ROE 的差异消失，说明 ROE 没有独立信息。")
    print("  若控制后仍有差异，说明 ROE 捕捉了波动率之外的东西。")


if __name__ == "__main__":
    main()
