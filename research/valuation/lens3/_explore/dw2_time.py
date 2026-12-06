# -*- coding: utf-8 -*-
"""时间约束下的信号评估：不问「信号有效吗」，问「在什么时间条件下有效」。

为什么必须这样做：
    上一版给出 t=13.93、年化 +37.9%，看起来是单一结论。
    但按月拆开是 6/11 正收益，2026-08 单月 −28.23%。
    这不是噪声，是信号强度的时间依赖性。
    把 209 天压成一个数字，等于假设「每天都一样」，而这个假设错了。

四个时间维度，逐一检验：

    ① 持有期（forward horizon）
       5 / 10 / 20 / 40 / 60 交易日。信号可能只在某个尺度上成立。

    ② 回看窗口（lookback window）
       RV20 / RV60 / RV120。这正是之前「用哪个窗口」争议的量化回答。

    ③ 区制（市场波动水平）
       按当日全市场标的的中位 RV 分高低，看信号在高波/低波期是否同样有效。

    ④ 到期时间（DTE）
       短期权证 vs 长期权证，信号强度是否不同。

输出：一张「信号强度 × 时间窗」的矩阵，用于判断当前应该用哪一组参数。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dwcore as dw2

OUT = dw2.OUT
HORIZONS = (5, 10, 20, 40, 60)


def load_panel():
    p = os.path.join(OUT, "panel_v2.pkl")
    if not os.path.exists(p):
        print("缺少 panel_v2.pkl，先运行 python -m lens3.dw2")
        return None
    df = pd.read_pickle(p)
    d = dw2.prepare(df)
    # 注意：这里必须用 dwcore.forward_return，不能用 groupby.shift(-h)。
    # shift 按观测行数位移，而权证中位只有 20 条观测、密度 0.53，
    # 会让 32.7% 的「h 日」实际跨越超过 1.25h 个交易日。
    for h in HORIZONS:
        d[f"ret{h}"] = dw2.forward_return(d, h)
    # 区制：用 regime_monitor 的标的等权口径，不用权证数量加权。
    # 后者会被权证多的发行人主导（华虹 27 只、中芯 19 只），
    # 两者的判定一致率只有 54%，那不是一个东西。
    from . import regime_monitor as RM
    wu = RM.warrant_universe()
    sw = RM.vol_series(wu, "warrant")
    lo_q, hi_q = sw.quantile(1 / 3), sw.quantile(2 / 3)
    reg = RM.stable_regime(sw, lo_q, hi_q).rename("regime_u")
    d = d.merge(reg.reset_index().rename(columns={"index": "date"}),
                on="date", how="left")
    d["mkt_vol"] = d.date.map(sw)
    return d


def ic_by(sub: pd.DataFrame, ret_col: str, sig_col: str) -> tuple:
    """逐日横截面秩相关 → (IC 均值, t 值, 天数, 正比例)。"""
    ics = []
    for _, g in sub.groupby("date"):
        if len(g) < 80:
            continue
        x = g[sig_col].values
        y = g[ret_col].values
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 80:
            continue
        rx = pd.Series(x[ok]).rank().values
        ry = pd.Series(y[ok]).rank().values
        if rx.std() == 0 or ry.std() == 0:
            continue
        ics.append(np.corrcoef(rx, ry)[0, 1])
    s = pd.Series(ics)
    if len(s) < 5:
        return None
    t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
    return s.mean(), t, len(s), (s > 0).mean()


def main():
    d = load_panel()
    if d is None:
        return

    base = d[d.iv.notna() & d.vwap.notna() & (d.vwap >= dw2.MIN_PRICE)
             & d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)
             & (d.volume >= dw2.MIN_VOLUME)].copy()
    base["otm_abs"] = np.where(
        base.cp.str.lower().str.startswith("call"),
        (base.strike / base.S - 1) * 100, (1 - base.strike / base.S) * 100)
    base = base[base.otm_abs.abs() <= 40]
    print(f"样本 {len(base):,} 行  {base.code.nunique():,} 只  "
          f"{base.date.nunique()} 天\n")

    # 三个回看窗口各自的 gap
    base["gap20"] = base.rv20 - base.iv
    base["gap60"] = base.rv60 - base.iv
    base["gap120"] = base.rv120 - base.iv
    base["gapmin"] = base[["rv20", "rv60", "rv120"]].min(axis=1) - base.iv

    # ---------- ① × ② 持有期 × 回看窗口
    print("=" * 92)
    print("① 持有期 × ② 回看窗口：IC 与 t 值矩阵")
    print("=" * 92)
    sigs = [("gap20", "RV20−IV"), ("gap60", "RV60−IV"),
            ("gap120", "RV120−IV"), ("gapmin", "三窗口最小−IV")]
    print(f"  {'信号':16s}" + "".join(f"{h:>16d}日" for h in HORIZONS))
    best = {}
    for sc, nm in sigs:
        line = f"  {nm:16s}"
        for h in HORIZONS:
            r = ic_by(base, f"ret{h}", sc)
            if r:
                line += f"  {r[0]:+.3f}(t{r[1]:+.1f})"
                best[(sc, h)] = r
            else:
                line += f"{'—':>16s}"
        print(line)
    print("\n  括号内为 t 值")

    # ---------- ③ 区制
    print()
    print("=" * 92)
    print("③ 区制：按当日全市场波动水平分组")
    print("=" * 92)
    mv = base.groupby("date")["mkt_vol"].first()
    lo, hi = mv.quantile(0.33), mv.quantile(0.67)
    print(f"  注意：区制判定用 regime_monitor 的标的等权口径（阈值 {lo:.1f}/{hi:.1f}）")
    base["regime"] = base["regime_u"]
    print(f"  全市场 RV20 中位：低波期 ≤{lo:.1f}%   高波期 ≥{hi:.1f}%")
    print(f"\n  {'区制':8s}{'天数':>6s}" + "".join(f"{h:>16d}日" for h in HORIZONS))
    for rg in ("低波期", "中波期", "高波期"):
        sub = base[base.regime == rg]
        line = f"  {rg:8s}{sub.date.nunique():>6d}"
        for h in HORIZONS:
            r = ic_by(sub, f"ret{h}", "gapmin")
            line += (f"  {r[0]:+.3f}(t{r[1]:+.1f})" if r else f"{'—':>16s}")
        print(line)

    # ---------- ④ DTE
    print()
    print("=" * 92)
    print("④ 到期时间：按剩余天数分组")
    print("=" * 92)
    base["dte_bin"] = pd.cut(base.dte, [25, 60, 100, 150, 400],
                             labels=["25-60天", "61-100天", "101-150天", "151天+"])
    print(f"  {'DTE':12s}{'样本':>8s}" + "".join(f"{h:>16d}日" for h in HORIZONS))
    for b in base.dte_bin.cat.categories:
        sub = base[base.dte_bin == b]
        line = f"  {str(b):12s}{len(sub):>8d}"
        for h in HORIZONS:
            r = ic_by(sub, f"ret{h}", "gapmin")
            line += (f"  {r[0]:+.3f}(t{r[1]:+.1f})" if r else f"{'—':>16s}")
        print(line)

    # ---------- 组合层面：按月
    print()
    print("=" * 92)
    print("组合层面：每次买 gapmin 最高 10%，20 日持有，按月拆解")
    print("=" * 92)
    b20 = base.dropna(subset=["ret20"])
    pr = []
    for dt, g in b20.groupby("date"):
        if len(g) < 150:
            continue
        n = max(int(len(g) * 0.10), 15)
        pr.append(dict(date=dt, top=g.nlargest(n, "gapmin").ret20.mean(),
                       allm=g.ret20.mean()))
    P = pd.DataFrame(pr).dropna()
    P["month"] = pd.to_datetime(P.date).dt.to_period("M")
    gg = P.groupby("month").agg(期数=("top", "count"),
                                top=("top", "mean"),
                                allm=("allm", "mean"),
                                超额=("top", "mean"))
    gg["top%"] = gg.top * 100
    gg["all%"] = gg.allm * 100
    gg["超额%"] = (gg.top - gg.allm) * 100
    print(gg[["期数", "top%", "all%", "超额%"]].round(2).to_string())
    tot = gg.top.sum()
    if tot != 0:
        top3 = gg.top.nlargest(3).sum()
        print(f"\n  前 3 个月贡献 {top3/tot*100:.0f}% 总收益"
              f"（{'不稳健' if top3/tot > 0.6 else '可接受'}）")
    print(f"  正收益月份 {(gg.top>0).sum()}/{len(gg)}")
    print(f"  最好月 {gg['top%'].max():+.1f}%   最差月 {gg['top%'].min():+.1f}%")

    # ---------- 当前区制
    print()
    print("=" * 92)
    print("当前所处的区制（决定该用哪一组参数）")
    print("=" * 92)
    last = base.date.max()
    cur = base[base.date == last]
    if len(cur):
        curb = cur.mkt_vol.iloc[0]
        if curb <= lo:
            rg = "低波期"
        elif curb >= hi:
            rg = "高波期"
        else:
            rg = "中波期"
        print(f"  最新交易日 {last.date()}  全市场 RV20 中位 {curb:.1f}%")
        print(f"  → 处于【{rg}】（低波阈值 {lo:.1f}%，高波阈值 {hi:.1f}%）")
        sub = base[base.regime == rg]
        r = ic_by(sub, "ret20", "gapmin")
        if r:
            print(f"  该区制历史：IC {r[0]:+.3f}  t {r[1]:+.1f}  "
                  f"天数 {r[2]}  正比例 {r[3]*100:.0f}%")

    base.to_pickle(os.path.join(OUT, "bt_time.pkl"))


if __name__ == "__main__":
    main()
