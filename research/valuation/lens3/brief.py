# -*- coding: utf-8 -*-
"""lens3.brief —— 唯一的对外输出面（全量港股）。

三条纪律：
    1) 每个数字标注层级：L1 事实 / L2 指标 / L3 观点
    2) L2 只出事实性排序，禁止「机会/值得/建议」
    3) **覆盖度不足即拒绝交付**，不交半成品

用法：
    python -m lens3.brief                 # 默认要求：PB 覆盖 ≥60%，分位覆盖 ≥60%
    python -m lens3.brief --min-cov 0.5   # 自定义门槛
    python -m lens3.brief --force         # 无视门槛（仅供调试，输出会标注「不可交付」）
"""
from __future__ import annotations

import datetime as dt
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3.core import Ledger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2_CSV = os.path.join(OUT, "l2.csv")
LEDGER = os.path.join(OUT, "ledger.json")
MD = os.path.join(OUT, "brief.md")

TOP_N = 20


def _f(v, nd=2, suffix=""):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    return f"{v:.{nd}f}{suffix}"


def load_l2() -> pd.DataFrame:
    if not os.path.exists(L2_CSV):
        raise SystemExit("缺少 lens3/out/l2.csv，先运行：python -m lens3.data")
    d = pd.read_csv(L2_CSV, dtype={"code": str})
    d["code"] = d["code"].str.zfill(5)
    if "l1_group" not in d.columns:
        d["l1_group"] = "—"
    return d


def coverage(d: pd.DataFrame) -> dict:
    n = len(d)
    return {
        "total": n,
        "pb": int(d.l2_pb.notna().sum()),
        "pe": int(d.l2_pe.notna().sum()),
        "ps": int(d.l2_ps.notna().sum()),
        "roe": int(d.l2_roe.notna().sum()),
        "pct": int(d.l2_pb_pct_8y.notna().sum()),
    }


def gate(cov: dict, min_cov: float) -> tuple[bool, list[str]]:
    """返回 (是否合格, 不合格原因)。只对分位和 ROE 设门槛——R1/R2 依赖它们。"""
    problems = []
    n = max(cov["total"], 1)
    for key, label in (("pct", "PB 分位"), ("roe", "ROE")):
        r = cov[key] / n
        if r < min_cov:
            problems.append(f"{label} 覆盖 {r*100:.0f}%（{cov[key]}/{n}），"
                            f"低于门槛 {min_cov*100:.0f}%")
    return (len(problems) == 0), problems


def main():
    argv = sys.argv
    min_cov = 0.60
    if "--min-cov" in argv:
        min_cov = float(argv[argv.index("--min-cov") + 1])
    force = "--force" in argv

    d = load_l2()
    cov = coverage(d)
    ok, problems = gate(cov, min_cov)
    deliverable = ok or force
    led = Ledger(LEDGER)
    rows = led.rows
    scored = [r for r in rows if r["status"] == "scored"]
    today = dt.date.today().isoformat()

    L = []
    A = L.append
    A(f"# 港股简报 · {today}")
    A("")
    if not ok:
        A(f"> ⚠️ **本简报{'不可交付' if not force else '数据不足（--force 调试）'}**")
        A(">")
        for p in problems:
            A(f"> - {p}")
        A(">")
        A("> 覆盖度不足时，任何『全市场排序』都会因样本偏差而失真。")
        A("> 请先把 `python -m lens3.fin_cache` 与 `python -m lens3.fin_cache --annual` 跑满。")
        A("")

    # ---------------- 北极星
    A("## 【北极星】")
    A("")
    A("| 指标 | 值 | 层级 |")
    A("|---|---|---|")
    hit = (f"{sum(1 for r in scored if r['outcome']['hit'])}/{len(scored)}"
           if scored else "未知")
    A(f"| L3 方向判断已登记 | {len(rows)} 条 | L3 |")
    A(f"| L3 已打分 | {len(scored)} 条 | L3 |")
    A(f"| **方向命中率** | **{hit}** | L3 |")
    A(f"| 全量标的 | {cov['total']} 只 | L1 |")
    A(f"| 有 PB 分位 | {cov['pct']} 只（{cov['pct']/max(cov['total'],1)*100:.0f}%） | L2 |")
    A("")
    A("> 命中率在打分前一律记为「未知」。中途浮动不算数。")
    A("")

    # ---------------- 覆盖度
    A("## 【数据覆盖】L1 → L2")
    A("")
    A("| 指标 | 有数据 | 覆盖率 |")
    A("|---|---|---|")
    n = max(cov["total"], 1)
    for k, lab in (("pb", "PB"), ("pe", "PE"), ("ps", "PS"),
                   ("roe", "ROE"), ("pct", "PB 历史分位")):
        A(f"| {lab} | {cov[k]} | {cov[k]/n*100:.0f}% |")
    A("")

    if not deliverable:
        A("## 结论")
        A("")
        A("**数据不足，本轮不出排序。**")
        _write(L, led)
        return

    # ---------------- 全市场 L2 排序
    clean = (d[d.l2_flag.fillna("").astype(str) == ""]
             if "l2_flag" in d.columns else d)
    use = clean.dropna(subset=["l2_pb_pct_8y", "l2_roe"])

    A(f"## 【L2 全市场排序】基于 {len(use)} 只（全量 {len(d)} 只，剔质量不合格 {len(d)-len(clean)} 只）")
    A("")
    A("> **已剔除**：负净资产、PB 越界(0.05–50)、PE 越界(1–500)、|ROE|>100%、"
      "日成交额<100 万港币。")
    A("> 不剔除的话，微盘与负净资产股会用小分母失真值占满榜首。")
    A("")
    A("> 以下是**指标排序**，不是买卖建议。L2 不含方向判断。")
    A("")

    A(f"### A. ROE 最高且 PB 分位最低（{TOP_N}）")
    A("")
    A("排序键：先按 ROE 降序，再按 PB 分位升序。**不是推荐**，只是把两个 L2 指标并列呈现。")
    A("")
    A("| 代码 | 名称 | PB | PE | ROE | PB分位 | 营收增速 |")
    A("|---|---|---|---|---|---|---|")
    a = use.sort_values(["l2_roe", "l2_pb_pct_8y"], ascending=[False, True]).head(TOP_N)
    for r in a.itertuples():
        A(f"| {r.code} | {r.l1_name} | {_f(r.l2_pb)} | {_f(r.l2_pe,1)} | "
          f"{_f(r.l2_roe,1,'%')} | {_f(r.l2_pb_pct_8y,0,'%')} | {_f(r.l2_yoy,1,'%')} |")
    A("")

    A(f"### B. PB 分位最低（{TOP_N}，历史最便宜）")
    A("")
    A("| 代码 | 名称 | PB | PE | ROE | PB分位 |")
    A("|---|---|---|---|---|---|")
    b = use.nsmallest(TOP_N, "l2_pb_pct_8y")
    for r in b.itertuples():
        A(f"| {r.code} | {r.l1_name} | {_f(r.l2_pb)} | {_f(r.l2_pe,1)} | "
          f"{_f(r.l2_roe,1,'%')} | {_f(r.l2_pb_pct_8y,0,'%')} |")
    A("")

    A(f"### C. PB 分位最高（{TOP_N}，历史最贵）")
    A("")
    A("| 代码 | 名称 | PB | PE | ROE | PB分位 |")
    A("|---|---|---|---|---|---|")
    c = use.nlargest(TOP_N, "l2_pb_pct_8y")
    for r in c.itertuples():
        A(f"| {r.code} | {r.l1_name} | {_f(r.l2_pb)} | {_f(r.l2_pe,1)} | "
          f"{_f(r.l2_roe,1,'%')} | {_f(r.l2_pb_pct_8y,0,'%')} |")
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
            sub = d[d.code == r["target"]]
            nm = sub.l1_name.iloc[0] if len(sub) else "?"
            A(f"| `{r['view_id']}` | {r['target']} {nm} | **{r['direction']}** | "
              f"{r['magnitude_pct']:.0f}% | {r['horizon_days']}天 | "
              f"{r['basis']} | {r['status']} |")
    A("")
    covered = {r["target"] for r in rows}
    A(f"> **L3 未覆盖 {len(d) - len(covered & set(d.code))} 只。** "
      f"对它们不发表方向观点——这是纪律，不是遗漏。")
    A("")

    _write(L, led)


def _write(L: list, led):
    A = L.append
    A("## 【口径】")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    A("| 标的范围 | 港股全量，按可交易性过滤（见 out/universe.csv） |")
    A("| 价格 | 新浪快照 |")
    A("| 财务 | 各公司最新报告期（l1_asof） |")
    A("| 汇率 | USDCNY 6.6642 / 港币联汇 7.78 → HKDCNY 0.8566 |")
    A("| ROE | **EPS_TTM ÷ BPS**（不用 ROE_AVG，它是单期值） |")
    A("| PS | 股价 ÷ 每股营收（H1×2 / Q3×4/3 年化） |")
    A("| PB 分位 | 自建序列（Yahoo 日线 + 年度 BPS，滞后 90 天） |")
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
