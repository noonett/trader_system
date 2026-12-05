# -*- coding: utf-8 -*-
"""lens3.brief —— 唯一的对外输出面。

纪律：
    每个数字必须标注它属于哪一层。
    L2 只输出事实性描述，禁止出现「机会/值得/建议」。
    L3 只能来自账本里已登记的 View，不得临时生成。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3.core import Ledger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2_CSV = os.path.join(OUT, "l2.csv")
LEDGER = os.path.join(OUT, "ledger.json")
BASELINE = os.path.join(OUT, "baseline.json")
MD = os.path.join(OUT, "brief.md")


def _fmt(v, nd=2, suffix=""):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    return f"{v:.{nd}f}{suffix}"


def load_l2() -> pd.DataFrame:
    if not os.path.exists(L2_CSV):
        raise SystemExit("缺少 lens3/out/l2.csv，先运行：python -m lens3.data")
    d = pd.read_csv(L2_CSV, dtype={"code": str})
    d["code"] = d["code"].str.zfill(5)
    if "l1_group" not in d.columns:
        d["l1_group"] = "—"          # 全量 universe 无板块标签
    return d


def main():
    d = load_l2()
    led = Ledger(LEDGER)
    rows = led.rows
    scored = [r for r in rows if r["status"] == "scored"]
    openv = [r for r in rows if r["status"] == "open"]
    today = dt.date.today().isoformat()

    L = []
    A = L.append
    A(f"# 简报 · {today}")
    A("")
    A("## 【北极星】")
    A("")
    A("| 指标 | 值 | 层级 |")
    A("|---|---|---|")
    hit = (f"{sum(1 for r in scored if r['outcome']['hit'])}/{len(scored)}"
           if scored else "未知")
    A(f"| L3 方向判断已登记 | {len(rows)} 条 | L3 |")
    A(f"| L3 已打分 | {len(scored)} 条 | L3 |")
    A(f"| **方向命中率** | **{hit}** | L3 |")
    A(f"| L2 覆盖标的 | {len(d)} 只 | L2 |")
    A("")
    A("> 命中率在打分前一律记为「未知」。中途浮动不算数。")
    A("")

    # ---------------- L2
    A("## 【L2 领域数据】确定性计算，不含判断")
    A("")
    A("### 按 ROE 排序（前 15）")
    A("")
    A("| 代码 | 名称 | 板块 | PB | PE | PS | **ROE** | PB分位 |")
    A("|---|---|---|---|---|---|---|---|")
    s = d.dropna(subset=["l2_roe"]).sort_values("l2_roe", ascending=False).head(15)
    for r in s.itertuples():
        A(f"| {r.code} | {r.l1_name} | {r.l1_group} | {_fmt(r.l2_pb)} | "
          f"{_fmt(r.l2_pe, 1)} | {_fmt(r.l2_ps)} | **{_fmt(r.l2_roe, 1, '%')}** | "
          f"{_fmt(getattr(r, 'l2_pb_pct_8y', None), 0, '%')} |")
    A("")

    A("### ROE > 10% 且 PB 分位 < 30%")
    A("")
    q = d[(d.l2_roe > 10) & (d.l2_pb_pct_8y < 30)].sort_values("l2_pb_pct_8y")
    if len(q):
        A("| 代码 | 名称 | PB | PE | ROE | PB分位 |")
        A("|---|---|---|---|---|---|")
        for r in q.itertuples():
            A(f"| {r.code} | {r.l1_name} | {_fmt(r.l2_pb)} | {_fmt(r.l2_pe, 1)} | "
              f"{_fmt(r.l2_roe, 1, '%')} | {_fmt(r.l2_pb_pct_8y, 0, '%')} |")
    else:
        A("（无）")
    A("")

    A("### PB 分位最高（前 8）")
    A("")
    A("| 代码 | 名称 | PB | PE | ROE | PB分位 |")
    A("|---|---|---|---|---|---|")
    for r in d.dropna(subset=["l2_pb_pct_8y"]).nlargest(8, "l2_pb_pct_8y").itertuples():
        A(f"| {r.code} | {r.l1_name} | {_fmt(r.l2_pb)} | {_fmt(r.l2_pe, 1)} | "
          f"{_fmt(r.l2_roe, 1, '%')} | {_fmt(r.l2_pb_pct_8y, 0, '%')} |")
    A("")

    # ---------------- L3
    A("## 【L3 方向观点】仅来自账本，不临时生成")
    A("")
    if not rows:
        A("（账本为空）")
    else:
        A("| view_id | 标的 | 方向 | 幅度 | 窗口 | 依据 | 状态 |")
        A("|---|---|---|---|---|---|---|")
        for r in rows:
            nm = d[d.code == r["target"]].l1_name.iloc[0] if r["target"] in set(d.code) else "?"
            A(f"| `{r['view_id']}` | {r['target']} {nm} | **{r['direction']}** | "
              f"{r['magnitude_pct']:.0f}% | {r['horizon_days']}天 | "
              f"{r['basis']} | {r['status']} |")
    A("")

    # ---------------- 未覆盖说明
    covered = {r["target"] for r in rows}
    uncovered = [c for c in d.code if c not in covered]
    A(f"> **L3 未覆盖 {len(uncovered)} 只标的。** 对它们不发表方向观点——"
      f"这是纪律，不是遗漏。")
    A("")

    # ---------------- 口径
    A("## 【口径】")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    A("| 价格 | 腾讯行情，最新可得 |")
    A("| 财务 | 各公司最新报告期（见 l2.csv 的 l1_asof） |")
    A(f"| 汇率 | USDCNY 6.6642 / 港币联汇 7.78 → HKDCNY "
      f"{6.6642/7.78:.4f} |")
    A("| ROE | **EPS_TTM ÷ BPS**（不用 ROE_AVG，它是单期值） |")
    A("| PS | 股价 ÷ 每股营收（H1×2 / Q3×4/3 年化） |")
    A("| PB/PE 分位 | 自建序列，年度财报 9 期，披露滞后 90 天 |")
    A("| 已知缺陷 | 联想 CURRENCY 字段不可信；蔚来中报港币/年报人民币 |")
    A("")
    A("**本简报不含投资建议。L2 是事实，L3 是可错的判断。**")

    text = "\n".join(L)
    os.makedirs(OUT, exist_ok=True)
    with open(MD, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"\n[saved] {MD}")


if __name__ == "__main__":
    main()
