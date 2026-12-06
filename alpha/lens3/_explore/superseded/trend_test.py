# -*- coding: utf-8 -*-
"""高波区做趋势跟随，有没有搞头？

问题来源（用户）：
    「高波区顺应趋势呢？是否有搞头」

四个子问题：
    Q1  动量本身在高波区预测力更强吗？
        —— mom20/mom60 对标的 20 日前向收益的逐日秩相关，分区制比较。
    Q2  顺着动量方向买权证，在高波区赚不赚？
    Q3  顺势 vs 全买 vs v5 三层，分区制对比。
    Q4  顺势相对全买的增量是否显著。

口径（沿用本项目已确立的纪律）：
    · 收益 = 权证的 20 日前向收益，日历对齐（dwcore.build_forward 已修过行位移 bug）
    · 盈亏比 R = 对的时候平均赚 / 错的时候平均亏，门槛 p* = 1/(R+1)
    · 逐日先算、再按日等权平均——不让权证数量多的日子主导
    · 独立下注 = 不同 (标的, **日历**20日块)
    · 分位阈值只用当日横截面，避免前视

本版修掉的四个问题（2026-12-06 自审）：
    ① IC 按权证行算 → 每个 (标的, 日) 平均有 11 只权证，等于把「权证多的标的」
       的权重放大 11 倍。改为先降到 (标的, 日) 唯一行再算秩相关。
    ② 独立下注按「子集内序号 // 20」切块 → 区制子集的日期不连续，
       不是日历意义上的 20 日块。改为按全样本日历索引切块。
    ③ Q2b 的五分位在认购+认沽混合分布上切 → 改为分侧切。
    ④ 删掉 _ncdf（依赖不存在的 np.math.erf）与 bh（从未调用）。

仍存的局限（诚实标记）：
    · 20 日持有意味着相邻交易日的收益窗口重叠，日度观测不独立；
      按日重采样的置信区间偏窄。R 的点估计不受影响，区间宽度偏乐观。
    · 低波期只有 2~3 段行情，任何低波期结论都不可外推。
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dwcore
from . import regime_monitor as rm

H = 20
OUT = dwcore.OUT
CACHE = os.path.join(OUT, "trend_test.pkl")


# ---------------------------------------------------------------- 基础工具

def payoff(sub: pd.DataFrame, ret_col: str = "ret") -> dict:
    """算盈亏比 R 与门槛。逐日先算再等权，避免权证多的日子主导。"""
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


def bets(sub: pd.DataFrame, cal_index: dict) -> int:
    """独立下注 = 不同 (标的, 日历 20 日块)。

    块号用**全样本日历**索引切，不能用子集内的序号——
    否则区制子集（日期不连续）会把两个相隔 5 天的观测算成不同块。
    """
    if not len(sub):
        return 0
    blk = sub.date.map(cal_index) // H
    return int(pd.DataFrame({"u": sub.underlying.values,
                             "b": blk.values}).drop_duplicates().shape[0])


def boot_ci(sub: pd.DataFrame, n: int = 2000, seed: int = 7) -> tuple:
    """按日重采样，给 R 的 95% 区间。

    注意：20 日窗口重叠，日度观测不独立，这个区间偏窄（点估计不受影响）。
    """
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


def ic_by_day(d: pd.DataFrame, col: str, ycol: str = "und_fwd",
              minn: int = 15) -> pd.Series:
    """逐日秩相关（Spearman = 先排名再算 Pearson，不依赖 scipy）。

    **先降到 (标的, 日) 唯一行**：同一天同一标的的所有权证共享同一个
    mom20 与 und_fwd，按行算等于按权证数给标的加权（平均 11 倍偏差）。
    """
    u = d[["date", "underlying", col, ycol]].drop_duplicates(
        ["date", "underlying"])
    out = []
    for _d, g in u.groupby("date"):
        s = g[[col, ycol]].dropna()
        if len(s) < minn or s[col].nunique() < 5:
            continue
        ic = s[col].rank().corr(s[ycol].rank())
        out.append({"date": _d, "ic": ic})
    return pd.DataFrame(out).set_index("date").ic if out else pd.Series(dtype=float)


def ic_stat(s: pd.Series) -> tuple:
    """IC 均值、t 值、天数。"""
    s = s.dropna()
    if len(s) < 10:
        return (np.nan, np.nan, len(s))
    ic = s.mean()
    sd = s.std(ddof=1)
    t = ic / sd * np.sqrt(len(s)) if sd > 0 else np.nan
    return (ic, t, len(s))


# ---------------------------------------------------------------- 建数据

def build() -> pd.DataFrame:
    if os.path.exists(CACHE):
        return pd.read_pickle(CACHE)

    from . import sweep_full
    d = sweep_full.build().copy()

    wu = rm.warrant_universe()
    sw = rm.vol_series(wu, "warrant")
    lo, hi = sw.quantile(1 / 3), sw.quantile(2 / 3)
    reg = rm.stable_regime(sw, lo, hi)
    d["regime"] = d.date.map(reg)
    d = d[d.regime.notna()].copy()

    d.to_pickle(CACHE)
    return d


# ---------------------------------------------------------------- 主流程

def main():
    d = build()
    # 全样本日历索引 —— 独立下注的块号统一用它切
    cal = {x: i for i, x in enumerate(sorted(d.date.unique()))}

    print("=" * 96)
    print("样本")
    print("=" * 96)
    print(f"  行数 {len(d):,}   标的 {d.underlying.nunique()}   "
          f"天数 {d.date.nunique()}   区间 {d.date.min().date()} ~ "
          f"{d.date.max().date()}")
    print(f"  认购 {int(d.call.sum()):,}   认沽 {int((~d.call).sum()):,}")
    print(f"  (标的,日) 唯一组合 {d.drop_duplicates(['date','underlying']).shape[0]:,}"
          f"   平均每组合 {len(d)/d.drop_duplicates(['date','underlying']).shape[0]:.1f} 只权证")

    # ---------- Q1
    print()
    print("=" * 96)
    print("Q1  动量对标的 20 日前向收益的预测力（逐日秩相关，已按标的去重）")
    print("=" * 96)
    print(f"  {'变量':10s}{'区制':8s}{'IC':>9s}{'t':>7s}{'天数':>7s}")
    for col in ("mom20", "mom60"):
        for rg in ("低波期", "中波期", "高波期"):
            sub = d[d.regime == rg]
            ic, t, n = ic_stat(ic_by_day(sub, col))
            print(f"  {col:10s}{rg:8s}{ic:>9.4f}{t:>7.2f}{n:>7d}")
        ic, t, n = ic_stat(ic_by_day(d, col))
        print(f"  {col:10s}{'全样本':8s}{ic:>9.4f}{t:>7.2f}{n:>7d}")
        print()

    # ---------- Q2b（分侧五分位，放前面便于看形状）
    print("=" * 96)
    print("Q2b 高波区：分侧按动量强度分五档（分位在各自侧内切）")
    print("=" * 96)
    print("  注：mom20 在同一天有大量重复值，pd.qcut 会切出极不均匀的箱。")
    print("      这里改用 rank(pct=True) 再切，保证每档行数接近。")
    hi_r = d[d.regime == "高波期"].copy()
    print(f"  {'侧':6s}{'档':5s}{'mom20中位':>10s}{'R':>7s}{'95%区间':>18s}"
          f"{'下注':>6s}{'行数':>8s}")
    for side, lab in ((True, "认购"), (False, "认沽")):
        s_side = hi_r[hi_r.call == side].copy()
        # 按日做百分位排名再切五档 —— 避免重复值导致箱子塌缩
        s_side["mq"] = s_side.groupby("date")["mom20"].rank(pct=True)
        s_side = s_side[s_side.mq.notna()]
        s_side["mq"] = np.clip((s_side.mq * 5).astype(int), 0, 4)
        for q in range(5):
            s = s_side[s_side.mq == q]
            if len(s) < 200:
                continue
            m = payoff(s)
            if not m:
                continue
            lo_, hi_ = boot_ci(s)
            print(f"  {lab:6s}Q{q+1:<4d}{s.mom20.median():>10.1f}"
                  f"{m['R']:>7.2f}  [{lo_:>5.2f},{hi_:>6.2f}]"
                  f"{bets(s, cal):>6d}{len(s):>8d}")

    # ---------- Q3 / Q4
    print()
    print("=" * 96)
    print("Q3  分区间对比：顺势 vs 全买 vs v5 三层")
    print("=" * 96)
    print(f"  {'区制':8s}{'策略':18s}{'R':>7s}{'95%区间':>18s}{'门槛%':>7s}"
          f"{'下注':>6s}{'天数':>6s}")
    allres = {}
    for rg in ("低波期", "中波期", "高波期"):
        s_r = d[d.regime == rg]
        # v5 三层，补齐回测口径的两个成本/期限约束
        v5 = s_r[(~s_r.call) & (s_r.gap_q >= 4) & (s_r.d_bs.abs() <= 0.30)
                 & (s_r.vwap >= 0.05) & s_r.dte.between(25, 250)]
        if "iv_skew" in s_r.columns:
            v5 = v5[v5.iv_skew < v5.groupby("date").iv_skew.transform("median")]
        cand = (
            ("全部认购（基线）", s_r[s_r.call]),
            ("顺势认购", s_r[s_r.call & (s_r.mom20 > 0)]),
            ("全部认沽（基线）", s_r[~s_r.call]),
            ("顺势认沽", s_r[(~s_r.call) & (s_r.mom20 < 0)]),
            ("v5 三层认沽", v5),
        )
        for lab, s in cand:
            if len(s) < 200:
                print(f"  {rg:8s}{lab:18s}  样本不足 {len(s)}")
                continue
            m = payoff(s)
            if not m:
                continue
            lo_, hi_ = boot_ci(s)
            print(f"  {rg:8s}{lab:18s}{m['R']:>7.2f}  [{lo_:>5.2f},{hi_:>6.2f}]"
                  f"{m['pstar']:>7.1f}{bets(s, cal):>6d}{m['days']:>6d}")
            allres[(rg, lab)] = (m["R"], lo_, hi_)
        print()

    print("=" * 96)
    print("Q4  顺势过滤器相对「全买」的增量（同区制、同侧）")
    print("=" * 96)
    print(f"  {'区制':8s}{'侧':6s}{'全买 R':>9s}{'顺势 R':>9s}{'增量':>9s}  判定")
    for rg in ("低波期", "中波期", "高波期"):
        for side, b_lab, t_lab in (
                ("认购", "全部认购（基线）", "顺势认购"),
                ("认沽", "全部认沽（基线）", "顺势认沽")):
            b = allres.get((rg, b_lab))
            t_ = allres.get((rg, t_lab))
            if not b or not t_:
                continue
            if t_[1] > b[2]:
                v = "↑ 显著更好"
            elif t_[2] < b[1]:
                v = "↓ 显著更差"
            else:
                v = "— 无显著差异"
            print(f"  {rg:8s}{side:6s}{b[0]:>9.2f}{t_[0]:>9.2f}"
                  f"{t_[0]-b[0]:>+9.2f}  {v}")

    # ---------- Q5：既然高波区动量轻微为负，反着做呢
    print()
    print("=" * 96)
    print("Q5  高波区反向做：mom20>0 买认沽 / mom20<0 买认购")
    print("=" * 96)
    print("  Q1 显示高波区 mom20 的 IC = −0.025（t=−1.85），方向是反转不是趋势。")
    print("  那反着做是否比顺着做、比全买更好？")
    print()
    print(f"  {'策略':22s}{'R':>7s}{'95%区间':>18s}{'门槛%':>7s}"
          f"{'下注':>6s}{'天数':>6s}")
    hv = d[d.regime == "高波期"]
    contra = (
        ("反向认沽（涨了买跌）", hv[(~hv.call) & (hv.mom20 > 0)]),
        ("反向认购（跌了买涨）", hv[hv.call & (hv.mom20 < 0)]),
        ("全部认沽（基线）", hv[~hv.call]),
        ("全部认购（基线）", hv[hv.call]),
    )
    q5 = {}
    for lab, s in contra:
        if len(s) < 200:
            continue
        m = payoff(s)
        if not m:
            continue
        lo_, hi_ = boot_ci(s)
        print(f"  {lab:22s}{m['R']:>7.2f}  [{lo_:>5.2f},{hi_:>6.2f}]"
              f"{m['pstar']:>7.1f}{bets(s, cal):>6d}{m['days']:>6d}")
        q5[lab] = (m["R"], lo_, hi_)
    print()
    for side, c_lab, t_lab in (
            ("认沽", "全部认沽（基线）", "反向认沽（涨了买跌）"),
            ("认购", "全部认购（基线）", "反向认购（跌了买涨）")):
        b = q5.get(c_lab)
        t_ = q5.get(t_lab)
        if not b or not t_:
            continue
        if t_[1] > b[2]:
            v = "↑ 显著更好"
        elif t_[2] < b[1]:
            v = "↓ 显著更差"
        else:
            v = "— 无显著差异"
        print(f"  反向{side} 相对基线：{b[0]:.2f} → {t_[0]:.2f}"
              f"（{t_[0]-b[0]:+.2f}）  {v}")

    # ---------- v5 各区制的独立爆发次数
    print()
    print("=" * 96)
    print("附：v5 三层在各区制的独立下注数（判断是否只是少数几次事件）")
    print("=" * 96)
    for rg in ("低波期", "中波期", "高波期"):
        s_r = d[d.regime == rg]
        v5 = s_r[(~s_r.call) & (s_r.gap_q >= 4) & (s_r.d_bs.abs() <= 0.30)
                 & (s_r.vwap >= 0.05) & s_r.dte.between(25, 250)]
        if "iv_skew" in s_r.columns:
            v5 = v5[v5.iv_skew < v5.groupby("date").iv_skew.transform("median")]
        if not len(v5):
            continue
        n_bet = bets(v5, cal)
        n_blk = v5.date.map(cal).floordiv(H).nunique()
        print(f"  {rg}: {len(v5):>6,} 行  {n_bet:>4d} 个独立下注  "
              f"分布在 {n_blk:>3d} 个日历 20 日块内")


if __name__ == "__main__":
    main()
