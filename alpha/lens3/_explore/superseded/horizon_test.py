# -*- coding: utf-8 -*-
"""持有周期不锁死在 20 天——3 天到 3 个月都测一遍。

问题来源（用户）：
    「你也不要固定时间周期知道吧，周维度或者多少天维度也可以看看」

之前所有结论都是 20 日持有。这里把持有期放开：
    H ∈ {3, 5, 10, 15, 20, 30, 40, 60} 个交易日
    3≈三四天、5=一周、10=两周、20≈一个月、40≈两个月、60≈三个月

测三件事：
    A. 同一套 v5 三层规则，在不同 H 下的盈亏比 R 与独立下注数
    B. gap 信号本身在不同 H 下对权证前向收益的 IC
    C. 不同波动率回看窗口（RV20 / RV60 / RV120 及其组合）× 持有期

口径（沿用本项目纪律）：
    · 前向收益用 dwcore.forward_return —— 在 (t, t+H] 内取最后可观测 VWAP，
      不要求第 t+H 天正好成交（否则会丢掉一半观测）
    · 盈亏比 R = 对的时候平均赚 / 错的时候平均亏，门槛 p* = 1/(R+1)
    · 逐日先算、再按日等权平均
    · 独立下注 = 不同 (标的, **H 日块**)；块号用全样本日历索引切
    · 分位阈值只用当日横截面

诚实标记：
    · 相邻交易日的 H 日窗口重叠，日度观测不独立；按日重采样得到的区间偏窄。
    · 长 H 的可用样本更少（要等 H 天才有出场价）。
    · 同一份数据上比了 8 个持有期 × 6 种 gap 定义，存在多重比较问题；
      D 节给了校正后的参考门槛。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT
CACHE = os.path.join(OUT, "horizon_test.pkl")

HORIZONS = [3, 5, 10, 15, 20, 30, 40, 60]
HLAB = {3: "3天", 5: "1周", 10: "2周", 15: "3周", 20: "1月",
        30: "6周", 40: "2月", 60: "3月"}
RV_COLS = {
    "RV20": ["rv20"],
    "RV60": ["rv60"],
    "RV120": ["rv120"],
    "min(20,60)": ["rv20", "rv60"],
    "min(20,60,120)": ["rv20", "rv60", "rv120"],
    "RV120 单用": ["rv120"],
}
# 保留列 —— 只留后面要用的，避免 8 份全量面板把内存吃满
KEEP = ["code", "date", "underlying", "call", "d_bs", "vwap", "dte",
        "iv", "iv_skew", "rv20", "rv60", "rv120", "gap", "ret",
        "mom20", "regime"]


# ---------------------------------------------------------------- 工具

def payoff(sub: pd.DataFrame, ret_col: str = "ret") -> dict:
    rows = []
    for _d, g in sub.groupby("date"):
        if len(g) < 3:
            continue
        r = g[ret_col].values
        win, lose = r[r > 0], r[r <= 0]
        if len(win) < 1 or len(lose) < 1:
            continue
        rows.append({"date": _d, "win": win.mean(), "lose": lose.mean(),
                     "n": len(g), "hit": len(win) / len(g)})
    if not rows:
        return {}
    f = pd.DataFrame(rows)
    w, l = f.win.mean(), f.lose.mean()
    if l >= 0 or w <= 0:
        return {}
    R = w / abs(l)
    return {"R": R, "win": w * 100, "lose": l * 100,
            "hit": f.hit.mean() * 100, "pstar": 1 / (1 + R) * 100,
            "days": len(f), "n": int(f.n.sum())}


def bets(sub: pd.DataFrame, cal: dict, h: int) -> int:
    """独立下注 = 不同 (标的, h 日块)。块的宽度必须等于持有期。"""
    if not len(sub):
        return 0
    blk = sub.date.map(cal) // h
    return int(pd.DataFrame({"u": sub.underlying.values,
                             "b": blk.values}).drop_duplicates().shape[0])


def boot_ci(sub: pd.DataFrame, n: int = 1500, seed: int = 7) -> tuple:
    rng = np.random.default_rng(seed)
    days = sorted(sub.date.unique())
    if len(days) < 8:
        return (np.nan, np.nan)
    by = {d: g.ret.values for d, g in sub.groupby("date")}
    Rs = []
    for _ in range(n):
        pick = rng.choice(days, size=len(days), replace=True)
        w, l = [], []
        for d in pick:
            r = by[d]
            w.extend(r[r > 0])
            l.extend(r[r <= 0])
        if not w or not l:
            continue
        Rs.append(np.mean(w) / abs(np.mean(l)))
    if len(Rs) < 100:
        return (np.nan, np.nan)
    return (float(np.percentile(Rs, 2.5)), float(np.percentile(Rs, 97.5)))


def ic_by_day(d: pd.DataFrame, col: str, ycol: str = "ret",
              minn: int = 20) -> pd.Series:
    """逐日秩相关（权证层面，不按标的去重——gap 是每张权证各不相同的）。"""
    out = []
    for _d, g in d.groupby("date"):
        s = g[[col, ycol]].dropna()
        if len(s) < minn or s[col].nunique() < 5:
            continue
        out.append({"date": _d, "ic": s[col].rank().corr(s[ycol].rank())})
    return pd.DataFrame(out).set_index("date").ic if out else pd.Series(dtype=float)


def ic_stat(s: pd.Series) -> tuple:
    s = s.dropna()
    if len(s) < 10:
        return (np.nan, np.nan, len(s))
    ic, sd = s.mean(), s.std(ddof=1)
    t = ic / sd * np.sqrt(len(s)) if sd > 0 else np.nan
    return (ic, t, len(s))


def q5(x: pd.DataFrame, col: str = "gap") -> pd.Series:
    """按当日该侧的横截面百分位，切出 0~4 五档（4 = 前 20%）。

    注意 clip 必须在 **乘 5 之后、取整之前** 且上限为 4.999。
    之前写成 (rank*5).clip(upper=0.999) 是错的——会把所有值压成 0。
    NaN（gap 缺失）保持 NaN，不参与分档。
    """
    out = pd.Series(np.nan, index=x.index, dtype="float64")
    for _k, g in x.groupby(["date", "call"]):
        if len(g) < 20:
            continue
        r = g[col].rank(pct=True)
        out.loc[g.index] = np.floor(r * 5).clip(0, 4)
    return out


# ---------------------------------------------------------------- 主流程

def main():
    print("=" * 104)
    print("准备基座（只建一次，各 H 复用精简列）")
    print("=" * 104)
    p = dwcore.build_panel()
    d = dwcore.prepare(p)
    # otm 是 load_panel 才加的列，attach_skew 依赖它（偏斜只取 |价外|<=10% 的权证）
    d["otm"] = np.where(d.call, (d.strike / d.S - 1) * 100,
                        (1 - d.strike / d.S) * 100)
    d = dwcore.attach_skew(d)
    d = d[d.iv.notna() & d.d_bs.notna()].copy()
    # 标的 20 日动量（用于 E/F 节检验「高波区反向做」）
    d = d.sort_values(["underlying", "date"])
    d["mom20"] = d.groupby("underlying").S.pct_change(20) * 100
    # 区制标签
    from . import regime_monitor as rm
    wu = rm.warrant_universe()
    sw = rm.vol_series(wu, "warrant")
    rlo, rhi = sw.quantile(1 / 3), sw.quantile(2 / 3)
    reg = rm.stable_regime(sw, rlo, rhi)
    d["regime"] = d.date.map(reg)
    cal = {x: i for i, x in enumerate(sorted(d.date.unique()))}
    print(f"  行数 {len(d):,}  权证 {d.code.nunique():,}  标的 "
          f"{d.underlying.nunique()}  天数 {d.date.nunique()}")
    print(f"  区间 {d.date.min().date()} ~ {d.date.max().date()}")

    frames = {}
    rowsA, rowsB = [], []
    # 数据末尾的 (t, t+H] 窗口会被截断 —— 必须剔除，否则 H=60 的最后 60 天
    # 实际持有 1~59 天，收益分布完全不同（实测：截断样本中位 +20.9%，
    # 完整窗口 −2.8%）。只在 di <= max_di - h 的日期上比较。
    max_di = len(cal) - 1
    print()
    print("=" * 104)
    print("A. 同一套 v5 规则，不同持有期（只保留窗口完整的日期）")
    print("=" * 104)
    print(f"  {'H':>4s}{'≈':>6s}{'样本':>8s}{'R':>7s}{'95%区间':>18s}"
          f"{'门槛%':>7s}{'对赚%':>7s}{'错亏%':>7s}{'方向对%':>8s}"
          f"{'下注':>6s}{'天数':>6s}")
    for h in HORIZONS:
        x = d.copy()
        x["ret"] = dwcore.forward_return(x, h)
        x["di"] = x.date.map(cal)
        x = x.dropna(subset=["ret"])
        x = x[x.di <= max_di - h]          # 剔除被数据末尾截断的窗口
        x["gap_q"] = q5(x)
        x = x[[c for c in KEEP if c in x.columns] + ["gap_q", "di"]].copy()
        frames[h] = x

        s = x[(~x.call) & (x.gap_q == 4) & (x.d_bs.abs() <= 0.30)
              & (x.vwap >= 0.05) & x.dte.between(25, 250)]
        if "iv_skew" in s.columns and len(s):
            s = s[s.iv_skew < s.groupby("date").iv_skew.transform("median")]
        if len(s) < 100:
            print(f"  {h:>4d}{HLAB[h]:>6s}{len(s):>8d}  样本不足")
            continue
        m = payoff(s)
        if not m:
            print(f"  {h:>4d}{HLAB[h]:>6s}{len(s):>8d}  无法计算")
            continue
        lo_, hi_ = boot_ci(s)
        nb = bets(s, cal, h)
        print(f"  {h:>4d}{HLAB[h]:>6s}{len(s):>8d}{m['R']:>7.2f}"
              f"  [{lo_:>5.2f},{hi_:>6.2f}]{m['pstar']:>7.1f}"
              f"{m['win']:>7.1f}{m['lose']:>7.1f}{m['hit']:>8.1f}"
              f"{nb:>6d}{m['days']:>6d}")
        rowsA.append((h, HLAB[h], m["R"], lo_, hi_, m["pstar"], nb,
                      len(s), m["hit"]))

    print()
    print("=" * 104)
    print("B. gap 信号本身对各持有期的 IC（权证层面逐日秩相关）")
    print("=" * 104)
    print(f"  {'H':>4s}{'≈':>6s}{'IC':>9s}{'t':>7s}{'天数':>7s}  判定")
    for h in HORIZONS:
        ic, t, n = ic_stat(ic_by_day(frames[h], "gap"))
        v = "显著" if abs(t) > 1.96 else ("弱" if abs(t) > 1.6 else "不显著")
        print(f"  {h:>4d}{HLAB[h]:>6s}{ic:>9.4f}{t:>7.2f}{n:>7d}  {v}")
        rowsB.append((h, ic, t, n))

    print()
    print("=" * 104)
    print("C. 波动率回看窗口 × 持有期（表内是 R，认沽三层，只换 gap 的定义）")
    print("=" * 104)
    print(f"  {'gap 定义':18s}" + "".join(f"{HLAB[h]:>8s}" for h in HORIZONS))
    cells = []
    for name, cols in RV_COLS.items():
        line = f"  {name:18s}"
        for h in HORIZONS:
            x = frames[h]
            if not all(c in x.columns for c in cols):
                line += f"{'—':>8s}"
                continue
            g2 = x[cols].min(axis=1) - x.iv
            tmp = x.assign(g2=g2)
            gq = q5(tmp, "g2")
            s = tmp[(~tmp.call) & (gq == 4) & (tmp.d_bs.abs() <= 0.30)
                    & (tmp.vwap >= 0.05) & tmp.dte.between(25, 250)]
            if "iv_skew" in s.columns and len(s) > 100:
                s = s[s.iv_skew < s.groupby("date").iv_skew.transform("median")]
            if len(s) < 100:
                line += f"{'—':>8s}"
                continue
            m = payoff(s)
            if not m:
                line += f"{'—':>8s}"
                continue
            nb = bets(s, cal, h)
            line += f"{m['R']:>8.2f}"
            cells.append((name, h, m["R"], nb, len(s)))
        print(line)

    print()
    ok = [c for c in cells if c[3] >= 40]
    if ok:
        ok.sort(key=lambda c: -c[2])
        print("  独立下注 >=40 的组合，按 R 排序前 8：")
        print(f"    {'gap 定义':18s}{'H':>5s}{'R':>8s}{'下注':>7s}{'样本':>9s}")
        for name, h, R, nb, ns in ok[:8]:
            print(f"    {name:18s}{h:>5d}{R:>8.2f}{nb:>7d}{ns:>9d}")

    print()
    print("=" * 104)
    print("D. 多重比较参考")
    print("=" * 104)
    m_total = len(HORIZONS) + len(cells)
    print(f"  本页一共做了约 {m_total} 次检验（8 个持有期 + {len(cells)} 个窗口组合）。")
    print(f"  若每个都按 5% 判显著，至少出现一个假阳性的概率是 "
          f"{1 - 0.95 ** m_total:.0%}。")
    print(f"  Bonferroni 校正后，单次检验的双侧门槛应从 1.96 提到 "
          f"{2.0 + 0.8 * np.log10(m_total):.2f} 左右（粗略）。")
    print("  所以：只有 |t| 明显大于 2.6 的才值得当结论，其余都当探索。")

    # ---------- E：高波区反向做，全周期
    print()
    print("=" * 104)
    print("E. 高波区「反向做」在所有持有期下是否有效（涨了买认沽 / 跌了买认购）")
    print("=" * 104)
    print("  背景：高波区 mom20 对标的 20 日前向收益的 IC = −0.025（t=−1.85），")
    print("  方向是轻微反转。但 IC 衡量的是标的方向，不等于权证能赚到钱。")
    print()
    print(f"  {'H':>4s}{'≈':>6s}{'策略':16s}{'R':>7s}{'95%区间':>18s}"
          f"{'下注':>6s}")
    rowsE = []
    for h in HORIZONS:
        x = frames[h]
        hv = x[(x.regime == "高波期") & x.mom20.notna()]
        if len(hv) < 200:
            continue
        cand = (
            ("反向认沽", hv[(~hv.call) & (hv.mom20 > 0)]),
            ("全买认沽", hv[~hv.call]),
            ("反向认购", hv[hv.call & (hv.mom20 < 0)]),
            ("全买认购", hv[hv.call]),
        )
        for lab, s in cand:
            if len(s) < 150:
                continue
            m = payoff(s)
            if not m:
                continue
            lo_, hi_ = boot_ci(s)
            print(f"  {h:>4d}{HLAB[h]:>6s}{lab:16s}{m['R']:>7.2f}"
                  f"  [{lo_:>5.2f},{hi_:>6.2f}]{bets(s, cal, h):>6d}")
            rowsE.append((h, lab, m["R"], lo_, hi_))
        print()

    print("  ── 增量判定（反向 相对 全买，同周期同侧）──")
    print(f"  {'H':>4s}{'侧':6s}{'全买':>8s}{'反向':>8s}{'增量':>9s}  判定")
    for h in HORIZONS:
        for side, b_lab, t_lab in (("认沽", "全买认沽", "反向认沽"),
                                   ("认购", "全买认购", "反向认购")):
            b = next((r for r in rowsE if r[0] == h and r[1] == b_lab), None)
            t_ = next((r for r in rowsE if r[0] == h and r[1] == t_lab), None)
            if not b or not t_:
                continue
            if t_[3] > b[4]:
                v = "↑ 显著更好"
            elif t_[4] < b[3]:
                v = "↓ 显著更差"
            else:
                v = "— 无显著差异"
            print(f"  {h:>4d}{side:6s}{b[2]:>8.2f}{t_[2]:>8.2f}"
                  f"{t_[2]-b[2]:>+9.2f}  {v}")

    # ---------- F：高波区 mom20 的 IC 在各周期
    print()
    print("=" * 104)
    print("F. 高波区：mom20 对各持有期标的走势的预测力")
    print("=" * 104)
    print(f"  {'H':>4s}{'≈':>6s}{'IC':>9s}{'t':>7s}{'天数':>7s}  判定")
    for h in HORIZONS:
        x = frames[h]
        hv = x[(x.regime == "高波期") & x.mom20.notna()]
        if len(hv) < 500:
            continue
        # 需要标的层面的前向收益 —— 这里用权证 ret 的同期中位近似不合适，
        # 直接构造：同一标的所有权证 ret 取中位，再与该标的 mom20 配对
        u = hv.groupby(["date", "underlying"]).agg(
            m=("mom20", "first"), r=("ret", "median")).reset_index()
        ics = []
        for _d, g in u.groupby("date"):
            if len(g) < 15 or g.m.nunique() < 5:
                continue
            ics.append(g.m.rank().corr(g.r.rank()))
        if len(ics) < 10:
            continue
        s = pd.Series(ics)
        ic, sd = s.mean(), s.std(ddof=1)
        t = ic / sd * np.sqrt(len(s)) if sd > 0 else np.nan
        v = "显著" if abs(t) > 1.96 else ("弱" if abs(t) > 1.6 else "不显著")
        print(f"  {h:>4d}{HLAB[h]:>6s}{ic:>9.4f}{t:>7.2f}{len(s):>7d}  {v}")


if __name__ == "__main__":
    main()
