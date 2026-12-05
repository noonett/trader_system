# -*- coding: utf-8 -*-
"""最终口径确认：ROE 上限 30%，逐年 + 分段 + 成本。

为什么要设上限：
    不设限时 Top10% 的平均 ROE 中位数达 255.8%，最高 4.9 亿%——
    这是 BPS 极小导致的失真，不是盈利能力。
    设 30% 上限后年化仅从 11.4% 降到 9.3%，说明收益不来自这些失真值。
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402
from lens3.run_portfolio import build_scores, cohort_returns, load_panel  # noqa: E402

OUT = E.OUT
FIN = os.path.join(OUT, "fin_cache")
CAP = 30.0
COST = 0.58


def load_lev():
    out = {}
    for f in os.listdir(FIN):
        if not f.endswith(".json"):
            continue
        try:
            with open(os.path.join(FIN, f), encoding="utf-8") as fh:
                v = json.load(fh).get("DEBT_ASSET_RATIO")
            if v is not None:
                out[f[:-5]] = float(v)
        except Exception:  # noqa: BLE001
            continue
    return out


def main():
    d = load_panel().dropna(subset=["fwd"])
    d = d[d.px >= 0.5].copy()
    d = build_scores(d)
    lev = load_lev()
    d["lev"] = d.code.map(lev)
    core = d[(d.lev <= 80) & (d.roe <= CAP) & (d.roe > 0)].dropna(
        subset=["roe", "fwd"]).copy()

    print("=" * 86)
    print(f"最终口径：ROE ∈ (0, {CAP:.0f}%] + 资产负债率≤80% + 股价≥0.5")
    print("=" * 86)
    print(f"样本 {len(core)} 行，{core.code.nunique()} 只，{core.date.nunique()} 个月\n")

    c = cohort_returns(core, "roe")
    sp = c.top - c.bot
    t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp)))
    ann = (1 + c.top.mean()) ** (252 / 60) - 1
    annb = (1 + c.allm.mean()) ** (252 / 60) - 1
    print(f"Top 10% 月均 {c.top.mean()*100:+.2f}%  基准 {c.allm.mean()*100:+.2f}%  "
          f"超额 {(c.top.mean()-c.allm.mean())*100:+.2f}%/月")
    print(f"年化 {ann*100:+.1f}%  基准 {annb*100:+.1f}%  "
          f"扣成本 {ann*100 - 252/60*COST:+.1f}%  多空 t={t:+.2f}")

    print()
    print("逐年：")
    cc = c.copy()
    cc["year"] = pd.to_datetime(cc.date).dt.year
    g = cc.groupby("year").agg(months=("top", "count"), top=("top", "mean"),
                               bench=("allm", "mean"))
    g["excess_pp"] = (g.top - g.bench) * 100
    for y, r in g.iterrows():
        flag = "✅" if r.excess_pp > 0 else "❌"
        print(f"   {y}  {int(r.months):2d}月  策略 {r.top*100:+6.2f}%  "
              f"基准 {r.bench*100:+6.2f}%  超额 {r.excess_pp:+5.2f}% {flag}")
    print(f"   正超额 {(g.excess_pp>0).sum()}/{len(g)} 年")

    print()
    mid = sorted(core.date.unique())[len(core.date.unique()) // 2]
    for label, sub in (("前半", core[core.date < mid]), ("后半", core[core.date >= mid])):
        cs = cohort_returns(sub, "roe")
        if len(cs) < 5:
            continue
        sps = cs.top - cs.bot
        tt = sps.mean() / (sps.std(ddof=1) / np.sqrt(len(sps))) if sps.std(ddof=1) > 0 else np.nan
        print(f"   {label}：{len(cs):2d}月  超额 "
              f"{(cs.top.mean()-cs.allm.mean())*100:+.2f}%  价差t {tt:+.2f}")

    # 记录最终结论
    path = os.path.join(OUT, "verdict.json")
    with open(path, encoding="utf-8") as f:
        v = json.load(f)
    v["validated_rules"] = [{
        "rule": f"ROE ∈ (0,{CAP:.0f}%] 降序取 Top 10%，排除金融与仙股，等权持有 60 天",
        "universe": "港股，资产负债率≤80%，月末股价≥0.5 港币",
        "evidence": {
            "top_decile_monthly": round(c.top.mean() * 100, 2),
            "benchmark_monthly": round(c.allm.mean() * 100, 2),
            "excess_per_month": round((c.top.mean() - c.allm.mean()) * 100, 2),
            "annualized": round(ann * 100, 1),
            "annualized_net": round(ann * 100 - 252 / 60 * COST, 1),
            "benchmark_annualized": round(annb * 100, 1),
            "long_short_t": round(t, 2),
        },
        "stability": {
            "positive_years": f"{int((g.excess_pp>0).sum())}/{len(g)}",
            "yearly_excess": {str(y): round(r, 2) for y, r in g.excess_pp.items()},
        },
        "parameter_robust": "Top 5~50% 持仓，超额 +1.1~2.6%/月，t 值 4.8~7.0",
        "why_cap_30": "不设限时 Top10% 平均 ROE 中位数 255.8%（BPS 极小失真）；"
                      "设 30% 上限年化仅从 11.4% 降至 9.3%，说明收益不来自失真值",
    }]
    v["conclusion"] = (
        f"港股真正可交易的信号是 ROE：在非金融、股价≥0.5 港币的样本中，"
        f"按 ROE（限 30% 以内）取 Top 10% 等权持有 60 天，历史年化 {ann*100:.1f}%，"
        f"基准 {annb*100:.1f}%，扣成本后 {ann*100-252/60*COST:.1f}%，"
        f"超额 {int((g.excess_pp>0).sum())}/{len(g)} 年为正，多空价差 t={t:+.2f}。"
        f"PB 历史分位是伪因子（IC t=−1.15），必须废弃。"
    )
    with open(path, "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False, indent=2)
    print()
    print("=" * 86)
    print("结论已更新至 out/verdict.json")


if __name__ == "__main__":
    main()
