# -*- coding: utf-8 -*-
"""把两个独立维度合起来：ROE 决定「股票会不会动」，gap 决定「权证贵不贵」。

三层结构：
    第一层 方向   使用者判断
    第二层 选股   ROE 分位 → 尾部厚度（认购/认沽不对称）
    第三层 选券   gap = min(RV20,60,120) − 自算IV

ROE 与期望赔付的实测关系（roe_side，56 个月、83,209 观测）：
    档    ROE中位   认购赔付   认沽赔付   认购/认沽
    Q1   -42.1%    11.87%    10.61%     1.12x
    Q2    -4.8%     9.48%     8.60%     1.10x
    Q3    +2.2%     8.51%     7.02%     1.21x
    Q4    +7.8%     7.74%     5.73%     1.35x
    Q5   +17.5%     8.83%     6.39%     1.38x

    两个规律方向相反，必须分开用：
      绝对水平：低 ROE 两边都厚（波动大）→ 选股用
      相对结构：高 ROE 的上涨尾部相对更厚 → 选方向用

本脚本输出：
    认购清单与认沽清单分开，每行同时给出 gap 与 ROE 分位，
    并在末尾给「双击区」——gap>0 且 该方向尾部厚度处于前 40% 的标的。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dw2

OUT = dw2.OUT

# roe_side 实测的期望赔付表（按 ROE 五分位）
TAIL = {
    "认购": {1: 11.87, 2: 9.48, 3: 8.51, 4: 7.74, 5: 8.83},
    "认沽": {1: 10.61, 2: 8.60, 3: 7.02, 4: 5.73, 5: 6.39},
}


def load(day=None):
    p = pd.read_pickle(os.path.join(OUT, "panel_v2.pkl"))
    if day is None:
        day = p.date.max()
    d = p[p.date == pd.Timestamp(day)].copy()
    d = dw2.prepare(d)
    d = d[d.iv.notna()].copy()
    d["call"] = d.cp.str.lower().str.startswith("call")
    d["side"] = np.where(d.call, "认购", "认沽")
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)
    d = d[d.otm.abs() <= 25]          # IV 可信区间

    # ROE
    l2 = pd.read_csv(os.path.join(OUT, "l2.csv"))
    l2["code"] = l2.code.astype(str).str.zfill(5)
    roe = dict(zip(l2.code, l2.l2_roe))
    d["roe"] = d.underlying.map(roe)
    d["roe_ok"] = d.roe.notna()
    # 只在有 ROE 的标的里分位
    sub = d[d.roe_ok]
    if len(sub):
        q = pd.qcut(sub.roe, 5, labels=[1, 2, 3, 4, 5], duplicates="drop")
        d.loc[sub.index, "roe_q"] = q.astype(float)
    d["tail_pay"] = [
        TAIL[s].get(int(q), np.nan) if pd.notna(q) else np.nan
        for s, q in zip(d.side, d.roe_q)
    ]

    vm = pd.read_csv(os.path.join(OUT, "vol_model_v2.csv"), dtype={"code": str})
    d["r2"] = d.underlying.map(dict(zip(vm.code.str.zfill(5), vm.r2_har)))
    uni = pd.read_csv(os.path.join(OUT, "universe.csv"), dtype={"code": str})
    d["name"] = d.underlying.map(dict(zip(uni.code.str.zfill(5), uni.name)))
    d["dte_ok"] = d.dte.between(25, 60)
    d["cost_ok"] = d.vwap >= 0.10
    return d, day


def show(sub, n, title):
    print()
    print("=" * 138)
    print(f"{title}   共 {len(sub)} 只，按 gap 降序，前 {min(n, len(sub))} 只")
    print("=" * 138)
    print(f"{'代码':7s}{'标的':13s}{'行权':>8s}{'价外':>7s}{'剩':>4s}"
          f"{'均价':>8s}{'IV':>7s}{'最低波':>7s}{'gap':>7s}"
          f"{'ROE':>8s}{'分位':>5s}{'尾部':>7s}{'R²':>6s}  标")
    for r in sub.head(n).itertuples():
        tags = []
        if r.dte_ok:
            tags.append("期限优")
        if r.cost_ok:
            tags.append("成本可")
        if pd.notna(r.r2) and r.r2 < 0.2:
            tags.append("R²低")
        rr = f"{r.r2:.2f}" if pd.notna(r.r2) else "—"
        rq = f"Q{int(r.roe_q)}" if pd.notna(r.roe_q) else "—"
        roe_s = f"{r.roe:.1f}%" if pd.notna(r.roe) else "—"
        tl = f"{r.tail_pay:.1f}%" if pd.notna(r.tail_pay) else "—"
        print(f"{r.code:7s}{str(r.name)[:11]:13s}{r.strike:>8.2f}"
              f"{r.otm:>+7.1f}{r.dte:>4d}{r.vwap:>8.4f}{r.iv:>6.1f}%"
              f"{r.vmin:>6.1f}%{r.gap:>+6.1f}{roe_s:>8s}{rq:>5s}"
              f"{tl:>7s}{rr:>6s}  {'·'.join(tags)}")


def main():
    d, day = load()
    print("=" * 138)
    print(f"三维合并   数据日 {day.date()}   |价外|≤25% 的权证 {len(d)} 只")
    print(f"  有 ROE 数据的 {d.roe_ok.sum()} 只   认购 {(d.side=='认购').sum()}  "
          f"认沽 {(d.side=='认沽').sum()}")
    print("=" * 138)
    print("  层1 方向=你判断   层2 ROE 定尾部厚度   层3 gap 定权证贵不贵")

    calls = d[d.call].sort_values("gap", ascending=False)
    puts = d[~d.call].sort_values("gap", ascending=False)
    show(calls, 20, "【认购】")
    show(puts, 20, "【认沽】")

    # 双击区
    print()
    print("=" * 138)
    print("双击区：gap>0（权证便宜）且 该方向尾部厚度处于前 40%")
    print("=" * 138)
    for side in ("认购", "认沽"):
        s = d[(d.side == side) & (d.tail_pay.notna())]
        if not len(s):
            continue
        thr = s.tail_pay.quantile(0.6)
        hit = s[(s.gap > 0) & (s.tail_pay >= thr)].sort_values("gap", ascending=False)
        print(f"\n  【{side}】尾部阈值 {thr:.2f}%   命中 {len(hit)} 只")
        if len(hit):
            show(hit, 15, f"{side}双击区")

    # 检查二维是否独立：gap 与 ROE / 尾部厚度的相关
    chk = d.dropna(subset=["roe", "gap"])
    if len(chk) > 100:
        print()
        print("=" * 138)
        print("关键检查：gap 与 ROE 是否独立（若不独立，两维度会重复计入）")
        print("=" * 138)
        import numpy as _np
        for nm, s in (("全部", chk), ("认购", chk[chk.call]), ("认沽", chk[~chk.call])):
            if len(s) < 50:
                continue
            a = s.gap.values
            b = s.roe.values
            ok = _np.isfinite(a) & _np.isfinite(b)
            rx = pd.Series(a[ok]).rank().values
            ry = pd.Series(b[ok]).rank().values
            if rx.std() and ry.std():
                c = _np.corrcoef(rx, ry)[0, 1]
                print(f"  {nm:6s} n={ok.sum():5d}  gap 与 ROE 的秩相关 {c:+.3f}")
        print()
        print("  |相关| < 0.2 → 两维度基本独立，可以叠加")
        print("  |相关| > 0.4 → 高度重叠，叠加等于重复计分")

    d.sort_values(["call", "gap"], ascending=[True, False]).to_csv(
        os.path.join(OUT, "combined.csv"), index=False, encoding="utf-8-sig")
    print()
    print(f"→ 全部 {len(d)} 只已导出 out/combined.csv")


if __name__ == "__main__":
    main()
