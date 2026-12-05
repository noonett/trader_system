# -*- coding: utf-8 -*-
"""为所有 View 补齐完整推理（thesis / instrument / invalidation / conflict）。

原则：
    不写套话。每条都必须带上它自己的 L2 数字，
    并明确写出「这个判断依赖的假设」和「这个假设已知的弱点」。
    规则生成的判断也是判断，也必须能被证伪。
"""
from __future__ import annotations

import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
L2 = os.path.join(OUT, "l2.csv")
LEDGER = os.path.join(OUT, "ledger.json")
WARR = os.path.join(OUT, "warrants_rr_filtered.csv")


def fmt(v, nd=2, suf=""):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    return f"{v:.{nd}f}{suf}"


def load():
    d = pd.read_csv(L2, dtype={"code": str})
    d["code"] = d["code"].str.zfill(5)
    with open(LEDGER, encoding="utf-8") as f:
        rows = json.load(f)
    w = None
    if os.path.exists(WARR):
        w = pd.read_csv(WARR, dtype={"code": str, "target": str})
        w["target"] = w["target"].str.zfill(5)
    return d, rows, w


def build_thesis(r: dict, d: pd.DataFrame, w) -> tuple[str, str, str, str]:
    code = r["target"]
    sub = d[d.code == code]
    if not len(sub):
        return ("", "", "", "")
    s = sub.iloc[0]
    up = r["direction"] == "up"

    pb = fmt(s.l2_pb)
    pct = fmt(s.l2_pb_pct_8y, 0, "%")
    roe = fmt(s.l2_roe, 1, "%")
    pe = fmt(s.l2_pe, 1)
    yoy = fmt(s.l2_yoy, 1, "%")
    name = s.l1_name

    if up:
        trigger = (f"PB {pb}（8年分位 {pct}）、ROE {roe}、PE {pe}、营收增速 {yoy}；"
                   f"分位 <10% 且 ROE >10%，触发 R1。")
        what = ("押的是**估值分位均值回归**：当前 PB 处于该股自身近十年最低 10% 区间，"
                "而 ROE 仍在 10% 以上，即『便宜且还赚钱』。")
        weak = ("这条假设的已知弱点是：**估值分位对方向没有已验证的预测力**——"
                "A 股 4 期回测里 PB 因子 IC 为 +0.059/+0.030/−0.205/−0.069，"
                "符号翻转两次。分位低也可能是因为基本面正在恶化，而不是被错杀。")
        inval = (f"① PB 分位回升至 30% 以上 → 低估假设失效；"
                 f"② ROE 跌破 8% → 『还赚钱』这个前提不成立；"
                 f"③ 股价自入场再跌 20% → 视为判断错误，止损。")
    else:
        trigger = (f"PB {pb}（8年分位 {pct}）、ROE {roe}、PE {pe}、营收增速 {yoy}；"
                   f"分位 >60% 且 ROE <5%，触发 R2。")
        what = ("押的是**估值分位过高 + 盈利能力不足**：PB 处于自身历史高位，"
                "而 ROE 低于 5%，即『贵且不赚钱』。")
        weak = ("这条假设的已知弱点是：**低 ROE 可能是周期底部或一次性损失**，"
                "而非持续恶化；且港股高 PB 常伴随壳价值或重组预期，"
                "估值分位未必回归。")
        inval = (f"① PB 分位回落至 40% 以下 → 高估假设失效；"
                 f"② ROE 回升至 8% 以上 → 『不赚钱』前提不成立；"
                 f"③ 股价自入场再涨 20% → 视为判断错误，止损。")

    # 工具选择：查是否有该标的的流动权证
    instr = "正股"
    params = f"港股 {code} {name}，现价 {fmt(s.l1_price)}"
    if w is not None and len(w):
        sub_w = w[w.target == code]
        if len(sub_w):
            typ = "认购" if up else "认沽"
            cand = sub_w[sub_w.typ == typ].nlargest(1, "ret10")
            if len(cand):
                c = cand.iloc[0]
                instr = f"{c.code} {c['name']}"
                params = (f"行权价 {c.K} / 剩 {c.dte} 天 / 权利金 {c.mid} / "
                          f"IV {fmt(c.iv,1,'%')} / 有效杠杆 {fmt(c.eff_lev,1)}x / "
                          f"正股 10% 情景收益 {fmt(c.ret10,0,'%')}")
            else:
                params += f"；该标的无{typ}证覆盖，只能用正股"

    thesis = (f"【触发】{trigger}\n"
              f"【押的是什么】{what}\n"
              f"【已知弱点】{weak}\n"
              f"【这条是规则生成】不是人工研究，没有做基本面尽调、"
              f"没有看公告与行业景气，纯粹是 L2 指标的条件筛选。"
              f"因此它的信息量仅限于『这个数字组合在过去常被视为便宜/贵』。")
    return thesis, instr, params, inval


def main():
    d, rows, w = load()
    n_new = 0
    for r in rows:
        if r.get("thesis"):
            continue
        th, ins, par, inv = build_thesis(r, d, w)
        if not th:
            continue
        r["thesis"] = th
        r["instrument"] = ins
        r["instrument_params"] = par
        r["invalidation"] = inv
        _sub = d[d.code == r["target"]]
        yoy = float(_sub.iloc[0].l2_yoy) if len(_sub) and pd.notna(_sub.iloc[0].l2_yoy) else None
        base = ("规则生成，未与人工研究交叉验证；"
                "若与 R1/R2 之外的信息冲突，以本条规则为准但不代表优先。")
        if r["direction"] == "up" and yoy is not None and yoy < 0:
            r["conflict"] = (f"⚠️ **价值陷阱风险**：营收同比 {yoy:.1f}%（负增长）。"
                             f"PB 分位低可能反映基本面在恶化，而非被错杀。"
                             + base)
        elif r["direction"] == "down" and yoy is not None and yoy > 20:
            r["conflict"] = (f"⚠️ **反转风险**：营收同比 +{yoy:.1f}%（高增长）。"
                             f"ROE 低可能是投入期，而非盈利恶化。"
                             + base)
        else:
            r["conflict"] = base
        n_new += 1

    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    filled = sum(1 for r in rows if r.get("thesis"))
    print(f"补齐 {n_new} 条")
    print(f"字段完整度：thesis {filled}/{len(rows)}")
    for f_ in ("instrument", "instrument_params", "invalidation", "conflict"):
        print(f"  {f_:18s} {sum(1 for r in rows if r.get(f_))}/{len(rows)}")


if __name__ == "__main__":
    main()
