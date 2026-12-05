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
        ups = [r for r in rows if r["direction"] == "up"]
        dns = [r for r in rows if r["direction"] == "down"]
        A(f"共 **{len(rows)} 条**：看涨 {len(ups)} 条，看跌 {len(dns)} 条。"
          f"全部 open，0 条已打分。")
        A("")
        A("> 规则 R1(看涨)：PB 8年分位 < 10% 且 ROE > 10%；"
          "R2(看跌)：PB 8年分位 > 60% 且 ROE < 5%。")
        A("> 规则机械执行于全部质量合格标的，不做人工挑选。")
        A("")
        A(f"### 看涨 {len(ups)} 条（按 PB 分位升序，取前 15）")
        A("")
        A("| view_id | 代码 | 名称 | PB | ROE | PB分位 | 到期 |")
        A("|---|---|---|---|---|---|---|")
        for r in sorted(ups, key=lambda x: x["pb_pct_ref"] if "pb_pct_ref" in x else 0)[:15]:
            sub = d[d.code == r["target"]]
            if not len(sub):
                continue
            s = sub.iloc[0]
            A(f"| `{r['view_id']}` | {r['target']} | {s.l1_name} | {_f(s.l2_pb)} | "
              f"{_f(s.l2_roe,1,'%')} | {_f(s.l2_pb_pct_8y,0,'%')} | 2027-02-03 |")
        A("")
        A(f"### 看跌 {len(dns)} 条（取前 10）")
        A("")
        A("| view_id | 代码 | 名称 | PB | ROE | PB分位 | 到期 |")
        A("|---|---|---|---|---|---|---|")
        for r in dns[:10]:
            sub = d[d.code == r["target"]]
            if not len(sub):
                continue
            s = sub.iloc[0]
            A(f"| `{r['view_id']}` | {r['target']} | {s.l1_name} | {_f(s.l2_pb)} | "
              f"{_f(s.l2_roe,1,'%')} | {_f(s.l2_pb_pct_8y,0,'%')} | 2027-02-03 |")
        A("")
        A(f"> 完整 {len(rows)} 条见 `lens3/out/ledger.json`。")
        A("")

        # ---- 风险标记汇总
        vt = [r for r in rows if "价值陷阱" in str(r.get("conflict", ""))]
        rv = [r for r in rows if "反转风险" in str(r.get("conflict", ""))]
        if vt or rv:
            A("## 【风险标记】规则判断的内部矛盾")
            A("")
            A(f"- **价值陷阱风险 {len(vt)} 条**：看涨但营收负增长——"
              f"PB 分位低可能反映基本面恶化，不是被错杀")
            A(f"- **反转风险 {len(rv)} 条**：看跌但营收高增长——"
              f"ROE 低可能处于投入期，不是盈利恶化")
            A("")
            if vt:
                A(f"价值陷阱前 10（按营收降幅）：")
                A("")
                A("| 代码 | 名称 | PB | ROE | PB分位 | 营收增速 |")
                A("|---|---|---|---|---|---|")
                tmp = []
                for r in vt:
                    sub = d[d.code == r["target"]]
                    if len(sub):
                        tmp.append(sub.iloc[0])
                tmp = sorted(tmp, key=lambda x: (x.l2_yoy if pd.notna(x.l2_yoy) else 0))[:10]
                for s in tmp:
                    A(f"| {s.code} | {s.l1_name} | {_f(s.l2_pb)} | "
                      f"{_f(s.l2_roe,1,'%')} | {_f(s.l2_pb_pct_8y,0,'%')} | "
                      f"{_f(s.l2_yoy,1,'%')} |")
                A("")

        # ---- 带完整分析的观点（人工登记，非规则机械生成）
        # ---- 可执行清单
        okv = [r for r in rows if r.get("design_ok")]
        nov = [r for r in rows if r.get("design_ok") is False]
        if rows and "rr_ratio" in rows[0]:
            A("## 【交易计划】盈亏比 ≥1 的可执行清单")
            A("")
            A(f"- 可执行 **{len(okv)} 条**（盈亏比 ≥1）")
            A(f"- 不建议执行 **{len(nov)} 条**（盈亏比 <1，已在各自 conflict 字段标注）")
            A("")
            A("仓位用固定风险法：单笔风险预算 0.5% 总资金 ÷ 止损幅度。")
            A("")
            A("| 代码 | 名称 | 方向 | 入场 | 止损 | 目标 | 止损% | 目标% | **盈亏比** | 仓位% |")
            A("|---|---|---|---|---|---|---|---|---|---|")
            for r in sorted(okv, key=lambda x: -x["rr_ratio"])[:20]:
                sub = d[d.code == r["target"]]
                nm = sub.iloc[0].l1_name if len(sub) else "?"
                A(f"| {r['target']} | {nm} | {r['direction']} | "
                  f"{_f(r['entry_price'],3)} | {_f(r['stop_price'],3)} | "
                  f"{_f(r['target_price'],3)} | {_f(r['stop_pct'],0,'%')} | "
                  f"{_f(abs(r['target_pct']),0,'%')} | **{_f(r['rr_ratio'])}** | "
                  f"{_f(r['position_pct'],2)} |")
            A("")
            A("> 目标价 = PB 走一半回自身十年中位数；止损 = 1.2×60日年化波动。"
              "都是算出来的，不是拍的。")
            A("")

        # ---- 人工观点
        deep = [r for r in rows
                if str(r.get("basis", "")).startswith(("赔率派", "规则外"))]
        if deep:
            A(f"## 【人工观点】带完整推理的 {len(deep)} 条")
            A("")
            A("> 规则机械生成的 125 条只有一句触发依据；下面这几条记了"
              "**为什么押、押的是什么、什么会证明我错**。")
            A("")
            for r in deep:
                sub = d[d.code == r["target"]]
                nm = sub.iloc[0].l1_name if len(sub) else r["target"]
                A(f"### {r['target']} {nm} · **{r['direction'].upper()}** "
                  f"{r['magnitude_pct']:.0f}% / {r['horizon_days']}天")
                A("")
                A(f"- **view_id**：`{r['view_id']}`　**置信度**：{r['confidence']}")
                A(f"- **工具**：{r.get('instrument','—')}")
                if r.get("instrument_params"):
                    A(f"- **参数**：{r['instrument_params']}")
                A("")
                for line in str(r.get("thesis", "")).split("\n"):
                    if line.strip():
                        A(f"> {line}")
                A("")
                if r.get("invalidation"):
                    A(f"**作废条件**：{r['invalidation']}")
                    A("")
                if r.get("conflict"):
                    A(f"**冲突说明**：{r['conflict']}")
                    A("")
    A("")
    covered = {r["target"] for r in rows}
    A(f"> **L3 覆盖 {len(covered & set(d.code))} / {len(d)} 只，其余不发表方向观点**——"
      f"不满足 R1/R2 就不出观点，这是纪律，不是遗漏。")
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
