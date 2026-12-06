# -*- coding: utf-8 -*-
"""赚钱的那些标的，有什么共同点？

问题来源（用户）：
    「已经成功的有获取的标的，特点是什么你也可以看看找找看呢」

这件事必须做两层，否则就是过拟合工厂：

    第一层（描述）：哪些标的在 v5 规则下赚钱？它们有什么共同点？
    第二层（检验）：这些共同点在后半段样本里**还能不能预测**？

第二层是关键。24~80 个标的里挑特征，几乎一定能挑出「看起来很有道理」的东西，
但那些多半只是历史巧合。只有跨时间稳定的特征才值得用。

方法：
    · v5 三层规则，20 日持有，剔除被数据末尾截断的窗口
    · 按标的聚合：成交笔数、平均收益、命中率、盈亏比
    · 候选特征：价格水平、RV、IV、gap、R²、权证数量、财务（PB/PE/净利率/毛利率）
    · 第一层：按标的收益排序，比较头部 vs 尾部在这些特征上的差异
    · 第二层：把样本按时间切两半，用前半段算出「特征 → 收益」的关系，
      再看这个关系在**后半段**是否成立（样本外）

诚实标记：
    · 标的层面的样本很小（认沽约 80 个标的），任何分组都只有几十个点
    · 同一标的的多笔交易高度相关，不能当作独立样本
    · 第二层的样本外检验只有一次切分，仍可能偶然成立
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import dwcore
from . import regime_monitor as rm

H = 20
OUT = dwcore.OUT
CACHE = os.path.join(OUT, "winner_profile.pkl")


def q5(x: pd.DataFrame, col: str = "gap") -> pd.Series:
    out = pd.Series(np.nan, index=x.index, dtype="float64")
    for _k, g in x.groupby(["date", "call"]):
        if len(g) < 20:
            continue
        out.loc[g.index] = np.floor(g[col].rank(pct=True) * 5).clip(0, 4)
    return out


def build() -> pd.DataFrame:
    if os.path.exists(CACHE):
        return pd.read_pickle(CACHE)

    from . import sweep_full            # 复用带财务与动量的面板
    d = sweep_full.build().copy()

    # sweep_full 的面板没有 iv_skew —— 必须自己补，否则三层规则会静默退化成两层。
    # （这个坑踩过一次：if "iv_skew" in cols 的保护判断让规则悄悄少了一层。）
    d = dwcore.attach_skew(d)
    if "iv_skew" not in d.columns:
        raise RuntimeError("attach_skew 没有产生 iv_skew，不能继续——"
                           "否则跑的是两层规则，不是 v5 三层")

    # 区制
    wu = rm.warrant_universe()
    sw = rm.vol_series(wu, "warrant")
    lo, hi = sw.quantile(1 / 3), sw.quantile(2 / 3)
    reg = rm.stable_regime(sw, lo, hi)
    d["regime"] = d.date.map(reg)

    d.to_pickle(CACHE)
    return d


def per_underlying(s: pd.DataFrame) -> pd.DataFrame:
    """按标的聚合规则的表现。"""
    g = s.groupby("underlying")
    out = pd.DataFrame({
        "n": g.size(),
        "mean": g.ret.mean() * 100,
        "med": g.ret.median() * 100,
        "hit": g.ret.apply(lambda r: (r > 0).mean() * 100),
        "days": g.date.nunique(),
    })
    # 标的层面盈亏比
    def R(r):
        w, l = r[r > 0], r[r <= 0]
        if len(w) < 1 or len(l) < 1:
            return np.nan
        return w.mean() / abs(l.mean())
    out["R"] = g.ret.apply(R)
    return out.sort_values("mean", ascending=False)


def main():
    d = build()
    print("=" * 100)
    print("一、构造 v5 认沽样本（20 日，剔除被截断的窗口）")
    print("=" * 100)
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    max_di = len(cal) - 1
    d = d.assign(di=d.date.map(pos))
    x = d[d.di <= max_di - H].copy()
    x["gap_q"] = q5(x)
    s = x[(~x.call) & (x.gap_q == 4) & (x.d_bs.abs() <= 0.30)
          & (x.vwap >= 0.05) & x.dte.between(25, 250)]
    if "iv_skew" in s.columns:
        s = s[s.iv_skew < s.groupby("date").iv_skew.transform("median")]
    s = s.copy()
    print(f"  {len(s):,} 笔    标的 {s.underlying.nunique()}    "
          f"独立下注 {s.assign(b=s.di//H).groupby(['underlying','b']).ngroups}")

    pu = per_underlying(s)
    print()
    print("=" * 100)
    print("二、哪些标的赚了（按平均收益排序）")
    print("=" * 100)
    print(f"  {'标的':10s}{'笔数':>5s}{'平均%':>8s}{'中位%':>8s}"
          f"{'命中%':>7s}{'R':>7s}{'天数':>6s}")
    nm = d.drop_duplicates("underlying").set_index("underlying")
    for u, r in pu.iterrows():
        name = nm.name.get(u, "") if "name" in nm.columns else ""
        print(f"  {str(u):10s}{int(r.n):>5d}{r['mean']:>8.1f}{r['med']:>8.1f}"
              f"{r.hit:>7.1f}{r.R:>7.2f}{int(r.days):>6d}   {name}")

    # ---------- 特征比较
    print()
    print("=" * 100)
    print("三、头部 vs 尾部：它们在哪些特征上不同")
    print("=" * 100)
    feat = ["vwap", "d_bs", "otm_abs", "dte", "iv", "gap", "rv20", "gap_q",
            "pb", "pe", "net_margin", "gross_margin", "roe_simple"]
    feat = [f for f in feat if f in s.columns]
    # 标的层面的特征中位
    uf = s.groupby("underlying")[feat].median()
    uf["mean_ret"] = pu["mean"]
    uf["n"] = pu["n"]
    uf = uf[uf.n >= 5]                     # 只看有足够交易的标的
    if len(uf) < 10:
        print("  标的太少，跳过")
        return
    top = uf[uf.mean_ret > uf.mean_ret.median()].mean(numeric_only=True)
    bot = uf[uf.mean_ret <= uf.mean_ret.median()].mean(numeric_only=True)
    print(f"  样本 {len(uf)} 个标的（每人 >=5 笔）")
    print(f"  {'特征':16s}{'头部均值':>12s}{'尾部均值':>12s}{'差异':>10s}  判定")
    for f in feat:
        a, b = top.get(f, np.nan), bot.get(f, np.nan)
        if pd.isna(a) or pd.isna(b) or b == 0:
            continue
        rel = (a - b) / abs(b) * 100
        flag = "  <-- 差异大" if abs(rel) > 25 else ""
        print(f"  {f:16s}{a:>12.3f}{b:>12.3f}{rel:>+9.1f}%{flag}")

    # ---------- 样本外：前半段的表现能否预测后半段
    print()
    print("=" * 100)
    print("四、样本外检验：前半段的标的排名，能预测后半段吗")
    print("=" * 100)
    mid = s.date.quantile(0.5)
    a = per_underlying(s[s.date <= mid])
    b = per_underlying(s[s.date > mid])
    common = a.index.intersection(b.index)
    common = [u for u in common if a.loc[u, "n"] >= 3 and b.loc[u, "n"] >= 3]
    if len(common) < 8:
        print(f"  两段都 >=3 笔的标的只有 {len(common)} 个，无法检验")
    else:
        ra = a.loc[common, "mean"]
        rb = b.loc[common, "mean"]
        rho = ra.rank().corr(rb.rank())
        print(f"  两段都有 >=3 笔的标的：{len(common)} 个")
        print(f"  前半段收益排名 vs 后半段收益排名：秩相关 = {rho:+.3f}")
        print()
        if abs(rho) < 0.2:
            print("  判定：几乎没有持续性 —— 前半段赚的标的，后半段不见得还赚。")
            print("        这意味着「哪些标的赚钱」主要是时间上的运气，不是标的属性。")
        elif rho > 0:
            print("  判定：有正持续性 —— 好标的倾向于继续好。")
        else:
            print("  判定：负持续性 —— 前半段好的后半段反而差（均值回复）。")

    # ---------- 时间集中度：收益是不是集中在少数几天
    print()
    print("=" * 100)
    print("五、收益的时间集中度：是不是靠少数几天")
    print("=" * 100)
    dd = s.groupby("date").ret.mean().sort_values(ascending=False)
    tot = dd.sum()
    if tot != 0:
        for k in (5, 10, 20):
            share = dd.head(k).sum() / tot * 100
            print(f"  最好的 {k:>2d} 天贡献了总收益的 {share:>6.1f}%")
    print(f"  （共 {len(dd)} 个交易日）")

    # ---------- 标的集中度
    print()
    print("=" * 100)
    print("六、标的集中度：收益是不是靠少数几个标的")
    print("=" * 100)
    uu = s.groupby("underlying").ret.sum().sort_values(ascending=False)
    tot2 = uu.sum()
    if tot2 != 0:
        for k in (3, 5, 10):
            share = uu.head(k).sum() / tot2 * 100
            names = ", ".join(str(u) for u in uu.head(k).index)
            print(f"  最好的 {k:>2d} 个标的贡献 {share:>6.1f}%   （{names}）")
    print(f"  （共 {len(uu)} 个标的）")


if __name__ == "__main__":
    main()
