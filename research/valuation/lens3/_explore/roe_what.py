# -*- coding: utf-8 -*-
"""ROE 分位到底是什么公司？——拆开 Q1~Q5 的画像，并检验绝对阈值能否复现。

为什么必须做这件事：
    分位是「当月横截面里的相对位置」，有两个问题：
      ① 成分会变。如果某月全体公司都盈利，Q1 里也可能全是正 ROE。
      ② 实盘无法「买 Q1」——你需要一个绝对特征（ROE<0？净利率<0？）。
    所以真正要问的是：Q1 与 Q4 里装的是什么类型的公司，
    以及能否用绝对条件（而不是分位）复现这个效应。

三部分：
    一、画像：每档的 ROE 范围、净利率、经营现金流、PB、波动率、公司数
    二、稳定性：同一家公司在相邻月份是否留在同一档
    三、绝对阈值：用 ROE 绝对值分档，看交互是否还在
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
FH = os.path.join(OUT, "fin_hist")


def load_fin() -> pd.DataFrame:
    """从 fin_hist 取每只股票每期的最新财务项（含净利率、现金流、BPS）。"""
    cache = os.path.join(OUT, "fin_panel.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    rows = []
    for f in os.listdir(FH):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            js = json.loads(open(os.path.join(FH, f), "r",
                                 encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(js, list):
            continue
        for r in js:
            try:
                rd = pd.Timestamp(r["rd"])
            except Exception:  # noqa: BLE001
                continue
            rows.append(dict(code=code, rd=rd,
                             bps=r.get("bps"), eps=r.get("eps"),
                             net_margin=r.get("net_margin"),
                             ocf_sales=r.get("ocf_sales"),
                             gross_margin=r.get("gross_margin"),
                             yoy=r.get("yoy")))
    p = pd.DataFrame(rows)
    p.to_pickle(cache)
    return p


def main():
    d = pd.read_pickle(os.path.join(OUT, "bt_2d_eq.pkl"))
    d["date"] = pd.to_datetime(d["date"])
    fin = load_fin()

    # 把财务项接到 eq 上（按 underlying + 最近一期已可用）
    # 这里只用 roe 已有，其余项取该标的在该日期之前最近一期
    fin = fin.sort_values("rd")
    uniq = (d[["underlying", "date"]].drop_duplicates()
            .sort_values("date"))
    # 每只标的的财务序列
    fmap = {}
    for c, g in fin.groupby("code"):
        fmap[c] = g.sort_values("rd")[["rd", "net_margin", "ocf_sales",
                                       "gross_margin", "yoy", "bps"]]
    recs = []
    for u, g in uniq.groupby("underlying"):
        f = fmap.get(u)
        if f is None:
            continue
        gg = g.sort_values("date").copy()
        gg["rd"] = gg.date - pd.Timedelta(days=90)
        m = pd.merge_asof(gg, f.rename(columns={"rd": "rd_f"}),
                          left_on="rd", right_on="rd_f", direction="backward")
        recs.append(m[["underlying", "date", "net_margin", "ocf_sales",
                       "gross_margin", "yoy", "bps"]])
    att = pd.concat(recs, ignore_index=True) if recs else pd.DataFrame()
    if len(att):
        d = d.merge(att, on=["underlying", "date"], how="left")

    print("=" * 100)
    print("一、每档装的是什么公司（按 ROE 分位）")
    print("=" * 100)
    cols = ["roe", "net_margin", "ocf_sales", "gross_margin"]
    cols = [c for c in cols if c in d.columns]
    g = d.groupby("roe_q")[cols].median()
    g["公司数"] = d.groupby("roe_q").underlying.nunique()
    g["观测数"] = d.groupby("roe_q").size()
    print(f"  {'档':5s}{'ROE中位':>10s}{'净利率':>9s}{'现金流/营收':>12s}"
          f"{'毛利率':>9s}{'公司数':>8s}")
    for q, r in g.iterrows():
        nm = f"{r.get('net_margin', np.nan):.1f}%" if "net_margin" in r else "—"
        cf = f"{r.get('ocf_sales', np.nan):.1f}%" if "ocf_sales" in r else "—"
        gm = f"{r.get('gross_margin', np.nan):.1f}%" if "gross_margin" in r else "—"
        print(f"  Q{int(q)+1:<4d}{r.roe:>9.1f}%{nm:>9s}{cf:>12s}{gm:>9s}"
              f"{int(r.公司数):>8d}")

    print()
    print("  各档 ROE 的实际分布（判断 Q1 是否等价于「亏损公司」）")
    print(f"  {'档':5s}{'10分位':>9s}{'中位':>9s}{'90分位':>9s}{'负占比':>8s}")
    for q in sorted(d.roe_q.unique()):
        s = d[d.roe_q == q].roe
        print(f"  Q{int(q)+1:<4d}{s.quantile(.1):>8.1f}%{s.median():>8.1f}%"
              f"{s.quantile(.9):>8.1f}%{(s<0).mean()*100:>7.0f}%")

    print()
    print("=" * 100)
    print("二、成分稳定性：同一家公司在相邻月份是否留在同一档")
    print("=" * 100)
    dd = d[["date", "underlying", "roe_q"]].drop_duplicates()
    dd = dd.sort_values(["underlying", "date"])
    dd["prev_q"] = dd.groupby("underlying").roe_q.shift(1)
    dd["prev_date"] = dd.groupby("underlying").date.shift(1)
    # 只保留相邻月份（间隔 < 60 天）
    adj = dd[(dd.date - dd.prev_date).dt.days < 60].dropna(subset=["prev_q"])
    if len(adj):
        same = (adj.roe_q == adj.prev_q).mean() * 100
        print(f"  相邻月样本 {len(adj):,}   留在同一档的比例 {same:.0f}%")
        tab = pd.crosstab(adj.prev_q, adj.roe_q, normalize="index") * 100
        print(f"\n  转移矩阵（行=上月档，列=本月档，%）")
        hdr = "         " + "".join(f"{'Q'+str(int(c)+1):>9s}" for c in tab.columns)
        print(hdr)
        for idx, row in tab.iterrows():
            line = f"  上Q{int(idx)+1}   "
            for c in tab.columns:
                line += f"{row.get(c, 0):>8.0f}%"
            print(line)
        print(f"\n  → 对角占 {np.trace(tab.values)/5:.0f}%（100% 表示完全不变）")

    print()
    print("=" * 100)
    print("三、绝对 ROE 阈值能否复现交互（不用分位）")
    print("=" * 100)
    bins = [-1e9, -20, 0, 5, 10, 20, 1e9]
    labels = ["<-20%", "-20~0", "0~5", "5~10", "10~20", ">20%"]
    d["roe_abs"] = pd.cut(d.roe, bins, labels=labels)
    print(f"  {'ROE区间':10s}{'观测':>7s}{'公司数':>7s}"
          f"{'认购·涨':>10s}{'认沽·跌':>10s}")
    for lab in labels:
        s = d[d.roe_abs == lab]
        if len(s) < 100:
            continue
        hi = s[s.gap_q == 4]
        c = hi[hi.call & (hi.und_fwd > 0)].ret
        p = hi[(~hi.call) & (hi.und_fwd <= 0)].ret
        cs = f"{c.mean()*100:+.1f}%({len(c)})" if len(c) > 30 else f"—({len(c)})"
        ps = f"{p.mean()*100:+.1f}%({len(p)})" if len(p) > 30 else f"—({len(p)})"
        print(f"  {lab:10s}{len(s):>7d}{s.underlying.nunique():>7d}"
              f"{cs:>10s}{ps:>10s}")

    print()
    print("  对照（用分位口径）：")
    for side, cond, nm in ((True, "und_fwd > 0", "认购·涨"),
                           (False, "und_fwd <= 0", "认沽·跌")):
        hi = d[(d.call == side) & (d.gap_q == 4)]
        hi = hi[hi.und_fwd > 0] if side else hi[hi.und_fwd <= 0]
        gq = hi.groupby("roe_q").ret.mean()
        s = "  ".join(f"Q{int(q)+1} {v*100:+.0f}%" for q, v in gq.items())
        print(f"    {nm}: {s}")


if __name__ == "__main__":
    main()
