# -*- coding: utf-8 -*-
"""研究接口 —— 所有历史「研究脚本」合并成一个。

重构前，趋势、周期、加层、赢家画像、区制、分层各自是一个脚本，
每个都自带一份 payoff / boot_ci / bets / 分位切档（`day_ret` 被写了 9 次）。

现在它们都是 `panel + 规则掩码 + stats` 的参数组合：

    python -m alpha.lens3.studies layers            三层各加多少
    python -m alpha.lens3.studies horizon           不同持有期
    python -m alpha.lens3.studies regime            分区制
    python -m alpha.lens3.studies strata PB         按某变量分档
    python -m alpha.lens3.studies augment           逐条测试加层条件
    python -m alpha.lens3.studies winner            哪些标的赚了 + 样本外持续性

每个子命令都从同一个 `sample.panel()` 派生，差异只来自掩码，
所以「规则变了」和「样本变了」永远不会混在一起。
"""
from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd

from . import sample
from . import stats as st


# ---------------------------------------------------------------- 通用

def _fmt(m: dict, w: int = 7) -> str:
    """一行指标。点估计和区间来自同一个 stats.evaluate，不会错位。"""
    if not m:
        return "  （无有效样本）"
    return (f"R={m['R']:>5.2f} [{m['lo']:.2f},{m['hi']:.2f}]  "
            f"门槛 {m['pstar']:>4.1f}%  平均 {m['mret']:>+6.1f}%  "
            f"方向对 {m['hit']:>4.1f}%  n={m['n']:>6,}  "
            f"下注 {m.get('bets', 0):>4d}  块 {m.get('blocks', 0):>3d}")


def _load(h: int, fin: bool = True):
    d, cal = sample.panel(h=h, with_fin=fin)
    return d, cal


# ---------------------------------------------------------------- 子命令

def cmd_layers(args):
    """三层各加多少 —— 用同一份面板，逐层追加条件。

    逐层贡献必须在**可交易区制内**比较：规则已经定义了高波期不做，
    若这里仍跨区制算，得到的是「含不可交易日」的稀释版增量
    （实测 gap 层 +0.57 vs 闸门内 +1.22）。
    """
    d, cal = _load(args.h)
    gate = {"exclude_regimes": ("高波期",)}
    print("=" * 100)
    print(f"逐层贡献（H={args.h}，同一面板，只改掩码，已剔高波期）")
    print("=" * 100)
    steps = [
        ("① 全部认沽（无 delta 限制）", dict(side=False, gap_top=None,
                                        skew_below_median=False,
                                        abs_delta_max=1.0)),
        ("② + BS|delta|<=0.30", dict(side=False, gap_top=None,
                                   skew_below_median=False,
                                   abs_delta_max=0.30)),
        ("③ + gap 前20%", dict(side=False, gap_top=0.20,
                              skew_below_median=False,
                              abs_delta_max=0.30)),
        ("④ + IV偏斜<中位（=v5）", dict(side=False, gap_top=0.20,
                                    skew_below_median=True,
                                    abs_delta_max=0.30)),
    ]
    prev = None
    for lab, cfg in steps:
        s = sample.select(d, "put_raw", **gate, **cfg)
        m = st.evaluate(s, cal=cal, h=args.h, boot=args.boot)
        delta = "" if prev is None else f"  ΔR={m['R'] - prev:+.2f}"
        print(f"  {lab:26s} {_fmt(m)}{delta}")
        prev = m["R"] if m else prev

    print()
    print("  认购侧对照：")
    for rule in ("call_v5",):
        s = sample.select(d, rule)
        m = st.evaluate(s, cal=cal, h=args.h, boot=args.boot)
        print(f"  {rule:26s} {_fmt(m)}")


def cmd_horizon(args):
    """不同持有期。每次重建面板（前向收益随 h 变）。"""
    hs = [int(x) for x in args.horizons.split(",")]
    print("=" * 100)
    print("持有期扫描（同一规则，只改 H）")
    print("=" * 100)
    print(f"  {'H':>4s}{'规则':10s}{'R':>7s}{'95%区间':>16s}{'门槛%':>7s}"
          f"{'平均%':>8s}{'方向对%':>8s}{'笔数':>8s}{'下注':>6s}{'块':>4s}")
    rows = []
    for h in hs:
        d, cal = sample.panel(h=h)
        for rule in ("put_v5",):
            s = sample.select(d, rule)
            m = st.evaluate(s, cal=cal, h=h, boot=args.boot)
            if not m:
                continue
            print(f"  {h:>4d}{rule:10s}{m['R']:>7.2f}  [{m['lo']:.2f},{m['hi']:.2f}]"
                  f"{m['pstar']:>7.1f}{m['mret']:>8.1f}{m['hit']:>8.1f}"
                  f"{m['n']:>8,}{m['bets']:>6d}{m['blocks']:>4d}")
            rows.append((h, m))
    if rows:
        best = max(rows, key=lambda x: x[1]["R"])
        print(f"\n  最高 R 在 H={best[0]}（R={best[1]['R']:.2f}）")
        print("  注意：这里比了 "
              f"{len(rows)} 个周期，至少一个假阳性的概率约 "
              f"{1 - 0.95 ** len(rows):.0%}，Bonferroni 门槛约 "
              f"{2.0 + 0.8 * np.log10(len(rows)):.2f}。")


def cmd_regime(args):
    """分区制。

    研究用途：必须**去掉区制闸门**才能看到各区制的表现——
    否则高波期一片空白，而那正是要度量的对象。
    """
    d, cal = _load(args.h)
    print("=" * 100)
    print(f"分区制（H={args.h}，研究口径：临时去掉区制闸门）")
    print("=" * 100)
    for rule in ("put_all", "put_two", "put_v5"):
        print(f"\n  【{rule}】")
        for rg in ("低波期", "中波期", "高波期"):
            sub = d[d.regime == rg]
            s = sample.select(sub, rule, exclude_regimes=())
            m = st.evaluate(s, cal=cal, h=args.h, boot=args.boot)
            print(f"    {rg:6s} {_fmt(m)}")


def cmd_strata(args):
    """按某变量当日横截面分档。"""
    var = args.var
    d, cal = _load(args.h, fin=var in ("pb", "pe", "ep", "roe_simple",
                                       "net_margin", "gross_margin",
                                       "ocf_sales", "yoy"))
    if var not in d.columns:
        print(f"  面板里没有 {var}；可用：{ [c for c in d.columns] }")
        return
    print("=" * 100)
    print(f"按 {var} 分 {args.n} 档（当日横截面，rank 分档）")
    print("=" * 100)
    for rule in ("put_v5",):
        s = sample.select(d, rule)
        s = s.assign(_q=st.strata(s, var, n=args.n))
        print(f"\n  【{rule}】")
        for q in sorted(s._q.dropna().unique()):
            sub = s[s._q == q]
            m = st.evaluate(sub, cal=cal, h=args.h, boot=args.boot)
            med = sub[var].median()
            print(f"    Q{int(q) + 1}（中位 {med:>8.2f}） {_fmt(m)}")


def cmd_augment(args):
    """逐条测试「在 v5 之上再加一个条件」。"""
    d, cal = _load(args.h)
    base = sample.select(d, "put_v5")
    bm = st.evaluate(base, cal=cal, h=args.h, boot=args.boot)
    print("=" * 100)
    print(f"加层检验（基线 = put_v5，H={args.h}）")
    print("=" * 100)
    print(f"  基线 {_fmt(bm)}")

    mid = base.date.quantile(0.5)
    b1 = st.evaluate(base[base.date <= mid], cal=cal, h=args.h, boot=600)
    b2 = st.evaluate(base[base.date > mid], cal=cal, h=args.h, boot=600)
    print(f"  前半段 R={b1.get('R', np.nan):.2f}   "
          f"后半段 R={b2.get('R', np.nan):.2f}")

    rank = lambda c: base.groupby("date")[c].rank(pct=True)  # noqa: E731
    cands = {
        "gap > 0（绝对便宜）": base.gap > 0,
        "|delta| < 0.20": base.d_bs.abs() < 0.20,
        "|delta| < 0.25": base.d_bs.abs() < 0.25,
        "价格 < 0.08": base.vwap < 0.08,
        "价格 < 0.05": base.vwap < 0.05,
        "期限 120-220": base.dte.between(120, 220),
        "期限 < 120": base.dte < 120,
        "期限 > 220": base.dte > 220,
        "RV20 高半": rank("rv20") >= 0.5,
        "IV 高半": rank("iv") >= 0.5,
        "非高波期": base.regime != "高波期",
        "开仓在周一": base.date.dt.dayofweek == 0,
    }
    for c, lab in (("pb", "PB 高半"), ("pe", "PE 高半"),
                   ("roe_simple", "ROE 高半"),
                   ("net_margin", "净利率 高半"),
                   ("gross_margin", "毛利率 高半")):
        if c in base.columns:
            cands[lab] = rank(c) >= 0.5

    print()
    print(f"  {'条件':22s}{'R':>7s}{'ΔR':>8s}{'p':>7s}{'前段':>7s}{'后段':>7s}"
          f"{'下注':>6s}  闸1 闸2")
    rows, pv = [], []
    for lab, mask in cands.items():
        sub = base[mask.fillna(False)]
        if len(sub) < 100:
            continue
        m = st.evaluate(sub, cal=cal, h=args.h, boot=600)
        if not m:
            continue
        cmp = st.compare(base, sub)
        p = cmp.get("p", np.nan)
        pv.append((lab, p if not np.isnan(p) else 1.0))
        r1 = st.evaluate(sub[sub.date <= mid], cal=cal, h=args.h,
                         boot=400).get("R", np.nan)
        r2 = st.evaluate(sub[sub.date > mid], cal=cal, h=args.h,
                         boot=400).get("R", np.nan)
        g1 = (not np.isnan(p)) and p < 0.10 and m["R"] > bm["R"]
        g2 = (r1 > b1.get("R", 1)) and (r2 > b2.get("R", 1))
        print(f"  {lab:22s}{m['R']:>7.2f}{m['R'] - bm['R']:>+8.2f}"
              f"{(p if not np.isnan(p) else 9):>7.3f}"
              f"{r1:>7.2f}{r2:>7.2f}{m['bets']:>6d}"
              f"   {'✓' if g1 else '·'}  {'✓' if g2 else '·'}")
        rows.append((lab, m, g1, g2))

    okbh = st.bw_pass(pv, q=0.10)
    final = [r for r in rows if r[2] and r[3] and r[0] in okbh]
    print()
    if final:
        print("  三闸全过：")
        for lab, m, _, _ in final:
            print(f"    {lab:22s} R={m['R']:.2f}  下注 {m['bets']}")
    else:
        print("  三闸全过：无")
    print("  闸1 = 全样本显著改善；闸2 = 前后半段都改善；"
          "另需过 BH 校正。")


def cmd_winner(args):
    """哪些标的赚钱 + 样本外持续性 + 集中度。"""
    d, cal = _load(args.h)
    s = sample.select(d, "put_v5")
    print("=" * 100)
    print(f"标的层面（put_v5，H={args.h}）")
    print("=" * 100)
    g = s.groupby("underlying")
    pu = pd.DataFrame({"n": g.size(), "mean": g.ret.mean() * 100,
                       "hit": g.ret.apply(lambda r: (r > 0).mean() * 100)})
    pu = pu.sort_values("mean", ascending=False)
    print(f"  {'标的':10s}{'笔数':>6s}{'平均%':>9s}{'方向对%':>9s}")
    for u, r in pd.concat([pu.head(8), pu.tail(5)]).iterrows():
        print(f"  {str(u):10s}{int(r.n):>6d}{r['mean']:>9.1f}{r.hit:>9.1f}")

    mid = s.date.quantile(0.5)
    a = s[s.date <= mid].groupby("underlying").ret.agg(["mean", "size"])
    b = s[s.date > mid].groupby("underlying").ret.agg(["mean", "size"])
    common = [u for u in a.index.intersection(b.index)
              if a.loc[u, "size"] >= 3 and b.loc[u, "size"] >= 3]
    print()
    if len(common) >= 8:
        rho = a.loc[common, "mean"].rank().corr(b.loc[common, "mean"].rank())
        print(f"  样本外持续性：{len(common)} 个标的，"
              f"前半段 vs 后半段收益排名秩相关 = {rho:+.3f}")
        print("  " + ("几乎没有持续性 —— 「谁赚钱」是时间运气，不是标的属性"
                      if abs(rho) < 0.2 else "有一定持续性"))
    else:
        print(f"  两段都有 >=3 笔的标的只有 {len(common)} 个，无法检验")

    uu = s.groupby("underlying").ret.sum().sort_values(ascending=False)
    tot = uu.sum()
    if tot:
        for k in (3, 5, 10):
            print(f"  前 {k:>2d} 个标的贡献 {uu.head(k).sum() / tot * 100:>5.1f}%")
    dd = s.groupby("date").ret.mean().sort_values(ascending=False)
    td = dd.sum()
    if td:
        for k in (5, 10, 20):
            print(f"  最好的 {k:>2d} 天贡献 {dd.head(k).sum() / td * 100:>5.1f}%")


def cmd_compare(args):
    """同一套规则跑在两种工具上 —— 判断哪些结论是通用的、哪些是品种特有的。

    这是本轮重构的核心：窝轮与期权产出同一套 schema（sample.COMMON），
    所以规则（sample.RULES）和评估（stats.evaluate）完全共用，
    两边数字可以直接比。差异只可能来自工具本身，不可能来自统计口径。
    """
    print("=" * 100)
    print("窝轮 vs 期权：同一套规则、同一套评估")
    print("=" * 100)
    print("  schema 与评估器完全共用；唯一差别是入场价（窝轮 VWAP / 期权结算价）")
    print()

    res = {}
    for inst in ("warrant", "option"):
        try:
            if inst == "warrant":
                d, cal = sample.panel(h=args.h)
            else:
                d, cal = sample.panel_option(h=args.h)
        except SystemExit as e:
            print(f"  {inst}: 跳过（{e}）")
            continue
        print(f"  【{inst}】{len(d):,} 条观测，{d.underlying.nunique()} 标的，"
              f"{d.date.nunique()} 天")
        # 所有规则必须同一区制口径，否则「逐层增量」会把闸门效应
        # 混进最后一层的增量里（put_raw/put_all/put_two 本身不带闸门）。
        gate = {"exclude_regimes": ("高波期",)}
        for rule in ("put_raw", "put_all", "put_two", "put_v5", "call_v5"):
            s = sample.select(d, rule, **gate)
            if len(s) < 100:
                continue
            m = st.evaluate(s, cal=cal, h=args.h, boot=args.boot)
            if m:
                res[(inst, rule)] = m
        print()

    rules = ("put_raw", "put_all", "put_two", "put_v5", "call_v5")
    LBL = {"put_raw": "全部认沽（无 delta 限制）", "put_all": "＋BS|delta|≤0.30",
           "put_two": "＋gap 前20%", "put_v5": "＋IV偏斜<中位（=v5）",
           "call_v5": "认购两层"}
    print(f"  {'规则':26s}{'窝轮 R':>9s}{'期权 R':>9s}{'差':>8s}  判定")
    for r in rules:
        a, b = res.get(("warrant", r)), res.get(("option", r))
        if not a or not b:
            continue
        dlt = b["R"] - a["R"]
        if a["lo"] > b["hi"]:
            v = "窝轮显著更高"
        elif b["lo"] > a["hi"]:
            v = "期权显著更高"
        else:
            v = "— 区间重叠，无显著差异"
        print(f"  {LBL[r]:26s}{a['R']:>9.2f}{b['R']:>9.2f}{dlt:>+8.2f}  {v}")

    # 逐层增量在两种工具上的差别
    print()
    print("  逐层增量 ΔR：")
    print(f"  {'层':26s}{'窝轮':>9s}{'期权':>9s}")
    chain = [("put_raw", "put_all", "＋delta"),
             ("put_all", "put_two", "＋gap"),
             ("put_two", "put_v5", "＋偏斜")]
    for a0, b0, lab in chain:
        da = (res[("warrant", b0)]["R"] - res[("warrant", a0)]["R"]
              if ("warrant", a0) in res and ("warrant", b0) in res else np.nan)
        db = (res[("option", b0)]["R"] - res[("option", a0)]["R"]
              if ("option", a0) in res and ("option", b0) in res else np.nan)
        print(f"  {lab:26s}{da:>+9.2f}{db:>+9.2f}")

    print()
    print("  判读：")
    print("    某层的增量在两种工具上都为正 → 该层是通用规律；")
    print("    只在窝轮上为正 → 该层利用的是发行商定价行为，不可移植到交易所产品。")


def cmd_screen(args):
    """当日候选（生产用）。"""
    from . import screen
    screen.main()


# ---------------------------------------------------------------- 入口

def main(argv=None):
    ap = argparse.ArgumentParser(prog="studies", description="统一研究接口")
    sub = ap.add_subparsers(dest="cmd", required=True)

    common = dict(h=dict(type=int, default=20, help="持有期，默认 20"),
                  boot=dict(type=int, default=800, help="自举次数"))

    p1 = sub.add_parser("layers", help="三层各加多少")
    p1.add_argument("--h", **common["h"])
    p1.add_argument("--boot", **common["boot"])
    p1.set_defaults(func=cmd_layers)

    p2 = sub.add_parser("horizon", help="不同持有期")
    p2.add_argument("--horizons", default="3,5,10,15,20,30,40,60")
    p2.add_argument("--boot", **common["boot"])
    p2.set_defaults(func=cmd_horizon)

    p3 = sub.add_parser("regime", help="分区制")
    p3.add_argument("--h", **common["h"])
    p3.add_argument("--boot", **common["boot"])
    p3.set_defaults(func=cmd_regime)

    p4 = sub.add_parser("strata", help="按变量分档")
    p4.add_argument("var")
    p4.add_argument("--n", type=int, default=5)
    p4.add_argument("--h", **common["h"])
    p4.add_argument("--boot", **common["boot"])
    p4.set_defaults(func=cmd_strata)

    p5 = sub.add_parser("augment", help="加层检验")
    p5.add_argument("--h", **common["h"])
    p5.add_argument("--boot", **common["boot"])
    p5.set_defaults(func=cmd_augment)

    p7 = sub.add_parser("compare", help="窝轮 vs 期权：同一套规则")
    p7.add_argument("--h", **common["h"])
    p7.add_argument("--boot", **common["boot"])
    p7.set_defaults(func=cmd_compare)

    p6 = sub.add_parser("winner", help="标的画像")
    p6.add_argument("--h", **common["h"])
    p6.add_argument("--boot", **common["boot"])
    p6.set_defaults(func=cmd_winner)

    a = ap.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main(sys.argv[1:])
