# -*- coding: utf-8 -*-
"""行业偏误检验：质量因子的超额是不是「金融股 beta」。

问题：
    当前 Top20 里 12 家是银行/券商/期货，其 OCF/营收 高达 200%~700%。
    这不是经营质量，是金融机构的会计口径——存款与客户资金计入经营现金流。
    若质量因子的收益主要来自金融股，那它就是一个伪装成 alpha 的行业押注。

检验方法：
    用「资产负债率」识别金融机构（银行/保险杠杆通常在 85% 以上，
    非金融企业多在 30~65%），分别回测：
        A. 全样本
        B. 剔除高杠杆（debt/asset > 80%）
        C. 仅高杠杆（金融）
    若 B 的超额显著低于 A，说明 alpha 是行业来的。

同时检验：去掉 OCF 因子、只留 ROE 与净利率，是否仍有效。
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3 import backtest_engine as E  # noqa: E402
from lens3.run_portfolio import (build_scores, cohort_returns,  # noqa: E402
                                 load_panel)

OUT = E.OUT
FIN = os.path.join(OUT, "fin_cache")


def load_leverage() -> dict:
    """从最新财务缓存取资产负债率。"""
    out = {}
    if not os.path.isdir(FIN):
        return out
    for f in os.listdir(FIN):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            with open(os.path.join(FIN, f), encoding="utf-8") as fh:
                j = json.load(fh)
            v = j.get("DEBT_ASSET_RATIO")
            if v is not None:
                out[code] = float(v)
        except Exception:  # noqa: BLE001
            continue
    return out


def report(name: str, c: pd.DataFrame):
    if not len(c) or len(c) < 6:
        print(f"   {name:34s} 样本不足")
        return
    sp = c.top - c.bot
    t = sp.mean() / (sp.std(ddof=1) / np.sqrt(len(sp))) if sp.std(ddof=1) > 0 else np.nan
    ann = (1 + c.top.mean()) ** (252 / 60) - 1
    print(f"   {name:34s} {len(c):>3d}月  月均 {c.top.mean()*100:+6.2f}%  "
          f"基准 {c.allm.mean()*100:+5.2f}%  "
          f"超额 {(c.top.mean()-c.allm.mean())*100:+5.2f}%  "
          f"年化 {ann*100:+5.1f}%  价差t {t:+.2f}")


def main():
    d = load_panel().dropna(subset=["fwd"])
    d = d[d.px >= 0.5].copy()
    d = build_scores(d)

    lev = load_leverage()
    d["lev"] = d.code.map(lev)
    print("=" * 112)
    print("行业偏误检验")
    print("=" * 112)
    print(f"样本 {len(d)} 行，{d.code.nunique()} 只，资产负债率可得 {d.lev.notna().mean()*100:.0f}%\n")

    fin = d[d.lev > 80]
    nonfin = d[d.lev <= 80]
    print(f"高杠杆（视作金融）：{fin.code.nunique()} 只，{len(fin)} 行")
    print(f"非金融：          {nonfin.code.nunique()} 只，{len(nonfin)} 行\n")

    # 看金融股在 Top10% 里占多少
    c = cohort_returns(d, "score_quality")
    print("=" * 112)
    print("A. Top 10% 的成分构成")
    print("=" * 112)
    fin_share = []
    for t, g in d.groupby("date"):
        g = g.dropna(subset=["score_quality", "fwd", "lev"])
        if len(g) < 60:
            continue
        n = max(int(len(g) * 0.1), 5)
        top = g.nlargest(n, "score_quality")
        fin_share.append((top.lev > 80).mean())
    if fin_share:
        s = pd.Series(fin_share)
        print(f"   Top10% 中高杠杆金融占比：均值 {s.mean()*100:.0f}%，"
              f"中位 {s.median()*100:.0f}%，最高 {s.max()*100:.0f}%")
        print(f"   全样本高杠杆占比：{(d.lev > 80).mean()*100:.0f}%")

    print()
    print("=" * 112)
    print("B. 分组回测：alpha 是不是行业来的")
    print("=" * 112)
    report("全样本", cohort_returns(d, "score_quality"))
    report("剔除高杠杆（非金融）", cohort_returns(nonfin, "score_quality"))
    report("仅高杠杆（金融）", cohort_returns(fin, "score_quality"))

    print()
    print("=" * 112)
    print("C. 去掉 OCF 因子后是否仍有效（非金融样本）")
    print("=" * 112)
    d2 = d.copy()
    d2["roe_only"] = d2.z_highroe
    d2["roe_margin"] = d2.z_highroe + d2.z_highmargin
    d2["roe_margin_cash"] = d2.z_highroe + d2.z_highmargin + d2.z_cash
    nf2 = d2[d2.lev <= 80]
    report("ROE 单因子（非金融）", cohort_returns(nf2, "roe_only"))
    report("ROE + 净利率（非金融）", cohort_returns(nf2, "roe_margin"))
    report("ROE + 净利率 + 现金（非金融）",
           cohort_returns(nf2, "roe_margin_cash"))
    print()
    report("ROE 单因子（全样本）", cohort_returns(d2, "roe_only"))
    report("ROE + 净利率（全样本）", cohort_returns(d2, "roe_margin"))
    report("ROE + 净利率 + 现金（全样本）",
           cohort_returns(d2, "roe_margin_cash"))


if __name__ == "__main__":
    main()
