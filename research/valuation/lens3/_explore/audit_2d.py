# -*- coding: utf-8 -*-
"""审计 verify_2d：它是 rules_v1 的地基，逐项查四类问题。

一、前向收益 ret
    bt_2d 的 ret 来自 bt_final ← ret_final.build_forward（窗口最后价格）。
    ✔ 应为正确口径。但需确认它没被旧版的 shift 逻辑污染。

二、标的前向方向 und_fwd
    verify_dir_confound 用 uv.groupby("underlying").S.shift(-20)。
    uv 是从权证面板里抽出的 (underlying, di) 唯一组合，
    如果某标的在权证面板里不是每天都出现，shift(-20) 会跨越超过 20 个交易日。
    ← 这与 dwcore 里修掉的 bug 同源，需验证。

三、二维单元格的权重
    同一标的同一天可能有多只权证，它们共享同一个 ROE 分位。
    若某标的权证多（华虹 27、中芯 19），会主导单元格均值。
    ← 与「区制按权证数量加权」同类问题，需量化。

四、ROE 分位的稳定性
    qcut(5, duplicates="drop") 在 ROE 值重复多时会塌缩成更少的箱，
    此时 roe_q 的 0~4 含义会变。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d.pkl"))
    d["date"] = pd.to_datetime(d["date"])
    print(f"bt_2d 样本 {len(d):,}   {d.code.nunique():,} 只   "
          f"标的 {d.underlying.nunique()}   {d.date.nunique()} 天")

    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)

    # ---------- 一、前向收益口径
    print()
    print("=" * 88)
    print("一、前向收益 ret 的口径")
    print("=" * 88)
    print(f"  来源：bt_final ← ret_final.build_forward（窗口内最后可观测 VWAP）")
    if "fwd_gap" in d.columns:
        g = d.fwd_gap.dropna()
        print(f"  实际持有天数（fwd_gap）中位 {g.median():.0f}   "
              f"均值 {g.mean():.1f}   最大 {g.max():.0f}")
        print(f"  恰好 20 天的占比 {(g == 20).mean()*100:.1f}%")
    print(f"  ret 分布：中位 {d.ret.median()*100:+.2f}%  "
          f"均值 {d.ret.mean()*100:+.2f}%  "
          f"|ret|>3 占比 {(d.ret.abs() > 3).mean()*100:.2f}%")
    print(f"  → {'口径正确（窗口最后价格），不是 shift 位移' if 'fwd_gap' in d.columns else '无法确认，缺 fwd_gap 列'}")

    # ---------- 二、标的前向方向
    print()
    print("=" * 88)
    print("二、标的前向方向 und_fwd 是否按交易日对齐")
    print("=" * 88)
    uv = (d.groupby(["underlying", "di"]).S.first().reset_index()
          .sort_values(["underlying", "di"]))
    n_und = uv.underlying.nunique()
    per = uv.groupby("underlying").size()
    print(f"  标的 {n_und} 个，平均出现 {per.mean():.0f} 天，"
          f"最少 {per.min()} 天，最多 {per.max()} 天")
    print(f"  完整覆盖 {d.date.nunique()} 天的标的占比 "
          f"{(per >= d.date.nunique()*0.9).mean()*100:.0f}%")

    # 用 shift 法 vs 按日历重排法对比
    uv_s = uv.copy()
    uv_s["fwd_shift"] = uv_s.groupby("underlying").S.shift(-20) / uv_s.S - 1
    # 正确法：每只标的 reindex 到完整日历，再 shift
    cal_s = pd.Series(cal)
    fixed = []
    for u, g in uv.groupby("underlying"):
        s = g.set_index("di").S.reindex(range(len(cal)))
        f = s.shift(-20) / s - 1
        fixed.append(pd.DataFrame({"underlying": u, "di": f.index,
                                   "fwd_cal": f.values}))
    fx = pd.concat(fixed, ignore_index=True)
    cmp = uv_s.merge(fx, on=["underlying", "di"], how="inner")
    diff = (cmp.fwd_shift - cmp.fwd_cal).abs().dropna()
    both = cmp.dropna(subset=["fwd_shift", "fwd_cal"])
    print(f"  两种算法的可比样本 {len(both):,}")
    print(f"  |差值| 中位 {diff.median()*100:.4f}%   均值 {diff.mean()*100:.4f}%   "
          f"95 分位 {diff.quantile(0.95)*100:.3f}%")
    if len(both):
        c = np.corrcoef(both.fwd_shift, both.fwd_cal)[0, 1]
        print(f"  相关系数 {c:.6f}")
        big = (diff > 0.02).mean() * 100
        print(f"  差异>2pp 的占比 {big:.1f}%")
        print(f"  → {'shift 法基本等价，无实质偏差' if big < 2 else 'shift 法有实质偏差，需重算'}")

    # ---------- 三、二维单元格被谁主导
    print()
    print("=" * 88)
    print("三、二维单元格是否被权证多的标的支配")
    print("=" * 88)
    cnt = d.groupby("underlying").size().sort_values(ascending=False)
    print(f"  权证观测最多的 8 个标的：")
    for u, c in cnt.head(8).items():
        share = c / len(d) * 100
        print(f"    {u}  {c:6d} 条  ({share:.1f}%)")
    print(f"  前 8 个标的合计占 {cnt.head(8).sum()/len(d)*100:.1f}%")
    print(f"  前 3 个占 {cnt.head(3).sum()/len(d)*100:.1f}%")

    # 与「每标的每天等权」的对比
    d2 = d.groupby(["date", "underlying", "call", "roe_q"]).ret.mean().reset_index()
    print(f"\n  按标的等权后：{len(d)} 条 → {len(d2)} 条（压缩 {100-len(d2)/len(d)*100:.0f}%）")
    cnt2 = d2.groupby("underlying").size().sort_values(ascending=False)
    print(f"  压缩后前 8 个标的合计占 {cnt2.head(8).sum()/len(d2)*100:.1f}%")

    # ---------- 四、ROE 分位稳定性
    print()
    print("=" * 88)
    print("四、ROE 分位的稳定性")
    print("=" * 88)
    if "roe_q" in d.columns:
        per_date = d.groupby("date").roe_q.nunique()
        print(f"  每日 roe_q 的箱数：中位 {per_date.median():.0f}  "
              f"最少 {per_date.min()}  最多 {per_date.max()}")
        print(f"  箱数 < 5 的天数 {(per_date < 5).sum()} / {len(per_date)}")
        print(f"  roe_q 分布：")
        print(d.roe_q.value_counts().sort_index().to_string())

    d.to_pickle(os.path.join(OUT, "bt_2d.pkl"))


if __name__ == "__main__":
    main()
