# -*- coding: utf-8 -*-
"""用已通过回测的质量因子，给出当前时点的标的排序。

因子（回测 IC 与 t 值）：
    ROE          IC +0.092  t +11.55
    净利率        IC +0.098  t +11.88
    OCF/营收      IC +0.061  t  +8.88
    三者等权 z 分相加 → 回测 Top10% 年化 8.1%（扣成本 5.7%），基准 3.7%

不用的因子（已证伪）：
    PB 历史分位   IC −0.011  t −1.15  ← 原 R1 的核心，无效
    PB 绝对水平   IC −0.055  t −6.90  ← 有效，但叠加到质量因子上会降低收益

用法：
    python -m lens3.current_picks
    python -m lens3.current_picks --top 30
"""
from __future__ import annotations

import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2 = os.path.join(OUT, "l2.csv")


def z(s: pd.Series) -> pd.Series:
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd and sd > 0 else s * 0


def main(top: int = 20):
    d = pd.read_csv(L2, dtype={"code": str})
    d["code"] = d.code.str.zfill(5)

    # 只保留质量合格（l2_flag 为空）
    f = d.l2_flag.fillna("").astype(str)
    clean = d[f == ""].copy()
    print(f"全量 {len(d)} 只 → 质量合格 {len(clean)} 只")

    need = ["l2_roe", "l2_net_margin", "l2_ocf_sales"]
    have = clean.dropna(subset=need)
    print(f"三项质量指标齐全 {len(have)} 只\n")

    # ROE 与净利率都是「高好」；OCF/营收也是「高好」
    have["score"] = (z(have.l2_roe) + z(have.l2_net_margin)
                     + z(have.l2_ocf_sales))
    have = have.sort_values("score", ascending=False)

    print("=" * 108)
    print(f"当前质量 Top {top}（回测验证的有效因子，非观点）")
    print("=" * 108)
    print(f"{'#':>3s}{'代码':8s}{'名称':16s}{'ROE':>8s}{'净利率':>8s}"
          f"{'OCF/营收':>9s}{'PB':>7s}{'分位':>6s}{'营收增速':>9s}{'评分':>7s}")
    for i, r in enumerate(have.head(top).itertuples(), 1):
        print(f"{i:>3d}{r.code:8s}{str(r.l1_name)[:15]:16s}"
              f"{r.l2_roe:>7.1f}%{r.l2_net_margin:>7.1f}%"
              f"{r.l2_ocf_sales:>8.1f}%{r.l2_pb:>7.2f}"
              f"{(f'{int(r.l2_pb_pct_8y)}%' if pd.notna(r.l2_pb_pct_8y) else '—'):>6s}"
              f"{(f'{r.l2_yoy:+.1f}%' if pd.notna(r.l2_yoy) else '—'):>9s}"
              f"{r.score:>7.2f}")

    have[["code", "l1_name", "l2_roe", "l2_net_margin", "l2_ocf_sales",
          "l2_pb", "l2_pb_pct_8y", "l2_yoy", "score"]].to_csv(
        os.path.join(OUT, "current_picks.csv"), index=False, encoding="utf-8-sig")

    print()
    print("口径说明：")
    print("  · 评分 = z(ROE) + z(净利率) + z(OCF/营收)，三者等权，横截面标准化")
    print("  · 已剔除负净资产/越界/流动性差/经营现金流为负的标的")
    print("  · 持有期按回测设定为 60 天，等权")
    print("  · **这不是买入建议**：回测超额 +1.08%/月，但单月胜率仅 56%")


if __name__ == "__main__":
    t = 20
    if "--top" in sys.argv:
        t = int(sys.argv[sys.argv.index("--top") + 1])
    main(t)
