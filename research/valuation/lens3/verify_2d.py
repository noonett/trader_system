# -*- coding: utf-8 -*-
"""全量验证：ROE（PIT 对齐）× gap 的二维组合规则，用权证真实收益检验。

为什么必须重建历史 ROE：
    l2.csv 是当前快照。用它做历史回测 = 前视偏差。
    fin_hist 有每只股票 9 期半年度报表（2022-06 ~ 2026-06），
    可以按报告期 + 90 天滞后重建「当时可知的 ROE」。

ROE 口径（半年度数据）：
    最新为年报（12-31）  → EPS_TTM = eps(FY)
    最新为半年报（06-30）→ EPS_TTM = eps(H1_本) + eps(FY_上年) − eps(H1_上年)
    ROE = EPS_TTM ÷ BPS
    PIT：报告期 + 90 天之后才可用

检验设计（两层）：
    ① 单看 gap 在 ROE 各档内是否都有效（稳健性）
    ② 控制 gap 后 ROE 是否还有增量（二维交叉）
    两次都用权证真实收益，不是股票收益。
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
FH = os.path.join(OUT, "fin_hist")
LAG_DAYS = 90


def build_roe_panel() -> pd.DataFrame:
    """(code, 可用日) → ROE（PIT）。"""
    cache = os.path.join(OUT, "roe_pit.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    rows = []
    for f in os.listdir(FH):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            js = json.loads(open(os.path.join(FH, f), "r", encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(js, list) or not js:
            continue
        recs = {}
        for r in js:
            try:
                recs[pd.Timestamp(r["rd"])] = r
            except Exception:  # noqa: BLE001
                continue
        if len(recs) < 2:
            continue
        rds = sorted(recs)
        for i, rd in enumerate(rds):
            cur = recs[rd]
            eps, bps = cur.get("eps"), cur.get("bps")
            if eps is None or bps is None or bps == 0:
                continue
            # 判断是否年报（12-31）
            if rd.month == 12:
                eps_ttm = eps
            else:
                # 半年报：找上一期年报与上年同期
                fy_prev = prev_h1 = None
                for j in range(i - 1, -1, -1):
                    d = rds[j]
                    if d.month == 12 and fy_prev is None:
                        fy_prev = recs[d].get("eps")
                    if d.month == rd.month and d.year == rd.year - 1 and prev_h1 is None:
                        prev_h1 = recs[d].get("eps")
                    if fy_prev is not None and prev_h1 is not None:
                        break
                if fy_prev is None or prev_h1 is None:
                    eps_ttm = eps * 2          # 退化处理：单期年化
                else:
                    eps_ttm = eps + fy_prev - prev_h1
            roe = eps_ttm / bps * 100
            if not np.isfinite(roe) or abs(roe) > 500:
                continue
            rows.append(dict(code=code, rd=rd,
                             avail=rd + pd.Timedelta(days=LAG_DAYS),
                             roe=roe, bps=bps, eps_ttm=eps_ttm))
    r = pd.DataFrame(rows)
    r.to_pickle(cache)
    print(f"  ROE 面板 {len(r):,} 条   {r.code.nunique():,} 只   "
          f"{r.rd.min().date()} ~ {r.rd.max().date()}")
    return r


def ic_by(sub: pd.DataFrame, col="gap", ret="ret") -> tuple:
    ics = []
    for _, g in sub.groupby("date"):
        if len(g) < 40:
            continue
        x, y = g[col].values, g[ret].values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 40:
            continue
        rx = pd.Series(x[ok]).rank().values
        ry = pd.Series(y[ok]).rank().values
        if rx.std() == 0 or ry.std() == 0:
            continue
        ics.append(np.corrcoef(rx, ry)[0, 1])
    s = pd.Series(ics)
    if len(s) < 8:
        return None
    t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
    return s.mean(), t, len(s)


def main():
    print("=" * 88)
    print("一、重建 PIT 对齐的历史 ROE")
    print("=" * 88)
    roe = build_roe_panel()

    print()
    print("=" * 88)
    print("二、与权证面板合并")
    print("=" * 88)
    w = pd.read_pickle(os.path.join(OUT, "bt_final.pkl"))
    w["date"] = pd.to_datetime(w["date"])
    w["call"] = w.cp.str.lower().str.startswith("call")
    w = w.dropna(subset=["gap", "ret"]).copy()
    print(f"  权证观测 {len(w):,}   {w.code.nunique():,} 只   标的 {w.underlying.nunique()}")

    # 用 merge_asof：对每个权证日，取该标的当时最近一期「已可用」的 ROE
    roe_s = roe.rename(columns={"code": "underlying", "avail": "date"})
    roe_s = roe_s[["underlying", "date", "roe"]].sort_values("date")
    w = w.sort_values("date")
    w = pd.merge_asof(w, roe_s, on="date", by="underlying",
                      direction="backward")
    n_roe = w.roe.notna().sum()
    print(f"  能匹配到 ROE 的 {n_roe:,} ({n_roe/len(w)*100:.1f}%)")
    d = w.dropna(subset=["roe"]).copy()
    d["roe_q"] = d.groupby("date")["roe"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d = d[d.roe_q.notna()].copy()
    print(f"  有效二维样本 {len(d):,}   天数 {d.date.nunique()}")

    print()
    print("=" * 88)
    print("三、检验一：gap 在 ROE 各档内是否都有效")
    print("=" * 88)
    print(f"  {'范围':14s}{'样本':>8s}{'gap IC':>9s}{'t':>7s}{'天数':>6s}")
    for side, name in ((True, "认购"), (False, "认沽")):
        sub = d[d.call == side]
        r = ic_by(sub)
        if r:
            print(f"  {name+' 全部':14s}{len(sub):>8d}{r[0]:>+8.3f}{r[1]:>+7.2f}{r[2]:>6d}")
        for q in range(5):
            s2 = sub[sub.roe_q == q]
            r = ic_by(s2)
            if r:
                print(f"  {name+f' ROE Q{q+1}':14s}{len(s2):>8d}"
                      f"{r[0]:>+8.3f}{r[1]:>+7.2f}{r[2]:>6d}")
        print()

    print("=" * 88)
    print("四、检验二：控制 gap 后，ROE 还有增量吗")
    print("=" * 88)
    d["gap_q"] = d.groupby("date")["gap"].transform(
        lambda s: pd.qcut(s, 5, labels=False, duplicates="drop")
        if s.nunique() >= 5 else pd.Series(np.nan, index=s.index))
    d = d[d.gap_q.notna()].copy()
    for side, name in ((True, "认购"), (False, "认沽")):
        sub = d[d.call == side]
        if len(sub) < 500:
            continue
        print(f"\n  【{name}】二维平均收益（行=gap 分位，列=ROE 分位）")
        piv = sub.pivot_table(index="gap_q", columns="roe_q",
                              values="ret", aggfunc="mean")
        print("        " + "".join(f"{'Q'+str(int(c)+1):>10s}" for c in piv.columns))
        for idx, row in piv.iterrows():
            line = f"  gapQ{int(idx)+1}  "
            for c in piv.columns:
                v = row.get(c, np.nan)
                line += f"{v*100:>+9.1f}% " if np.isfinite(v) else f"{'—':>10s}"
            print(line)
        # ROE 的增量：在高 gap 组里，ROE 高 vs 低的差
        hi = sub[sub.gap_q == 4]
        if len(hi) > 200:
            g = hi.groupby("roe_q").ret.mean()
            if len(g) >= 3:
                print(f"    高 gap 组内：ROE Q1 {g.iloc[0]*100:+.1f}%  "
                      f"Q5 {g.iloc[-1]*100:+.1f}%  差 {(g.iloc[-1]-g.iloc[0])*100:+.1f}%")

    print()
    print("=" * 88)
    print("五、组合规则：买 gap 最高的 10%，按 ROE 档拆分")
    print("=" * 88)
    recs = []
    for dt, g in d.groupby("date"):
        if len(g) < 100:
            continue
        n = max(int(len(g) * 0.10), 10)
        top = g.nlargest(n, "gap")
        for side in (True, False):
            s = top[top.call == side]
            if len(s) < 3:
                continue
            for q in range(5):
                ss = s[s.roe_q == q]
                if len(ss) >= 2:
                    recs.append(dict(date=dt, side="认购" if side else "认沽",
                                     roe_q=q, ret=ss.ret.mean(), n=len(ss)))
    T = pd.DataFrame(recs)
    if len(T):
        print(f"  {'品种':6s}{'ROE档':6s}{'期数':>6s}{'20日均':>9s}{'t':>7s}{'正收益':>8s}")
        for side in ("认购", "认沽"):
            for q in range(5):
                s = T[(T.side == side) & (T.roe_q == q)].ret
                if len(s) < 10:
                    continue
                t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
                print(f"  {side:6s}{'Q'+str(q+1):6s}{len(s):>6d}{s.mean()*100:>+8.2f}%"
                      f"{t:>+7.2f}{(s>0).sum():>4d}/{len(s)}")

    d.to_pickle(os.path.join(OUT, "bt_2d.pkl"))


if __name__ == "__main__":
    main()
