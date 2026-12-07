# -*- coding: utf-8 -*-
"""稳健性：R=2.56 到底是规律，还是几个幸运的块撑起来的。

为什么必须做
------------
现在所有结论都建立在 209 个交易日、**11 个独立的 20 日块**上。
这基本就是样本内。R 的置信区间 [2.07, 2.99] 已经反映了这一点，
但区间宽不代表结构稳 —— 也可能是「大部分块很平庸、一两块极高」拉出来的。

本模块做四组检验，每组都回答一个具体的质疑：

    ① 留一块（leave-one-block-out）
       删掉任意一个 20 日块，R 还剩多少？
       如果某一块一删 R 就塌，说明结果由那一块决定。

    ② 留一标的（leave-one-underlying-out）
       删掉收益贡献最大的几只标的，R 还剩多少？
       此前已知前 3 只标的贡献 66.3% 的收益，这是最直接的脆弱点。

    ③ 前后分段
       2026 上半年 vs 下半年。方向是否稳定？

    ④ 删最好的 N 天
       收益高度集中在少数几天（top 10 天 = 46.3%）。删掉它们还剩什么？

判读标准（事先定好，不许事后找理由）
------------------------------------
· ①最差情形 R > 1.5 → 结构稳
· ②删前 3 大标的后 R > 1.5 → 不依赖个别标的
· ③两段 R 都 > 1.5 且方向一致 → 不是单边行情产物
· ④删最好 10 天后 R > 1.5 → 不是少数幸运日

四条全过才算稳。任何一条不过，结论要降级。

用法
    python -m alpha.lens3.robust
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from . import dwcore
from . import sample
from . import stats as st

H = 20
GATE = 1.5          # 事先定好的判读门槛


def _ev(df: pd.DataFrame, cal: dict, boot: int = 300):
    if len(df) < 50:
        return None
    return st.evaluate(df, cal=cal, h=H, boot=boot)


def _line(lab: str, ev, base: float | None = None):
    if not ev:
        print(f"  {lab:34s}  样本不足")
        return
    extra = ""
    if base is not None:
        extra = f"  Δ{ev['R'] - base:+.2f}"
    print(f"  {lab:34s} R={ev['R']:.2f} "
          f"[{ev['lo']:.2f},{ev['hi']:.2f}]  "
          f"平均 {ev['mret']:+.1f}%  下注 {ev.get('bets', 0):>4d}{extra}")


def main():
    ap = argparse.ArgumentParser(prog="robust")
    ap.add_argument("--rule", default="put_v5")
    ap.add_argument("--boot", type=int, default=300)
    a = ap.parse_args()

    w, cal = sample.panel(h=H)
    w["price"] = w["vwap"]
    sub = sample.select(w, a.rule)
    if not len(sub):
        raise SystemExit(f"{a.rule} 没选出样本")

    base_ev = _ev(sub, cal, a.boot)
    base = base_ev["R"]

    print("=" * 96)
    print(f"稳健性检验 · {a.rule} · 持有 {H} 个交易日")
    print("=" * 96)
    print(f"  基准：{len(sub):,} 行  {sub.date.nunique()} 个入场日  "
          f"{sub.underlying.nunique()} 只标的")
    _line("基准（全样本）", base_ev)
    print()

    # ---- ① 留一块
    print("=" * 96)
    print("① 留一块：各删掉一个 20 日块")
    print("=" * 96)
    # 块号必须用**全样本日历索引**切（与 stats.bets 同口径）。
    # 用子集内的序号切是错的：条件子集的日期不连续，会把相隔 5 天的观测算成不同块。
    sub = sub.assign(_blk=(sub.date.map(cal) // H))
    blocks = sorted(int(b) for b in sub._blk.dropna().unique())
    rows = []
    for b in blocks:
        keep = sub[sub._blk != b]
        e = _ev(keep, cal, a.boot)
        if e:
            rows.append((b, e["R"], e["mret"], len(keep)))
    verdict1 = False
    if rows:
        rs = [r[1] for r in rows]
        print(f"  共 {len(rows)} 个块")
        print(f"  删块后 R 范围 [{min(rs):.2f}, {max(rs):.2f}]  "
              f"中位 {np.median(rs):.2f}")
        worst = min(rows, key=lambda x: x[1])
        best = max(rows, key=lambda x: x[1])
        print(f"  最差：删第 {worst[0]} 块 → R={worst[1]:.2f}（{worst[3]:,} 行）")
        print(f"  最好：删第 {best[0]} 块 → R={best[1]:.2f}（{best[3]:,} 行）")
        print()
        print("  各块单独看（只留这一块）：")
        for b in blocks:
            one = sub[sub._blk == b]
            e = _ev(one, cal, 100)
            if e:
                print(f"    块 {b:>2}  n={len(one):>5,}  "
                      f"R={e['R']:>5.2f}  平均 {e['mret']:>+7.1f}%")
            else:
                print(f"    块 {b:>2}  n={len(one):>5,}  样本不足")
        verdict1 = min(rs) > GATE
        print(f"\n  判定：最差 {min(rs):.2f} {'>' if verdict1 else '≤'} "
              f"门槛 {GATE} → {'通过' if verdict1 else '不通过'}")
    print()

    # ---- ② 留一标的
    print("=" * 96)
    print("② 留一标的：删掉收益贡献最大的标的")
    print("=" * 96)
    contrib = sub.groupby("underlying").apply(
        lambda g: (g.ret * 1).sum(), include_groups=False).sort_values(
        ascending=False)
    tot = contrib.sum()
    print("  收益贡献前 6（按 sum(ret)）：")
    for s, v in contrib.head(6).items():
        print(f"    {s}  {v:>8.2f}  占 {v / tot * 100:>5.1f}%")
    for k in (1, 3, 5, 10):
        drop = set(contrib.head(k).index)
        e = _ev(sub[~sub.underlying.isin(drop)], cal, a.boot)
        _line(f"删前 {k} 大标的（{k} 只）", e, base)
    e = _ev(sub[~sub.underlying.isin(set(contrib.head(3).index))], cal, a.boot)
    verdict2 = bool(e and e["R"] > GATE)
    print(f"\n  判定：删前 3 大后 R={e['R']:.2f} "
          f"{'>' if verdict2 else '≤'} {GATE} → {'通过' if verdict2 else '不通过'}"
          if e else "")
    print()

    # ---- ③ 前后分段
    print("=" * 96)
    print("③ 前后分段")
    print("=" * 96)
    days = sorted(sub.date.unique())
    mid = days[len(days) // 2]
    print(f"  中点 {pd.Timestamp(mid).date()}")
    for lab, part in (("前半段", sub[sub.date < mid]),
                      ("后半段", sub[sub.date >= mid])):
        e = _ev(part, cal, a.boot)
        _line(f"{lab}（{part.date.nunique()} 个入场日）", e, base)
    e1 = _ev(sub[sub.date < mid], cal, a.boot)
    e2 = _ev(sub[sub.date >= mid], cal, a.boot)
    verdict3 = bool(e1 and e2 and min(e1["R"], e2["R"]) > GATE)
    print(f"\n  判定：两段最小 R="
          f"{min(e1['R'], e2['R']) if e1 and e2 else float('nan'):.2f} "
          f"{'>' if verdict3 else '≤'} {GATE} → {'通过' if verdict3 else '不通过'}")
    print()

    # ---- ④ 删最好的 N 天
    print("=" * 96)
    print("④ 删掉收益最好的 N 个入场日")
    print("=" * 96)
    by_day = sub.groupby("date").ret.mean().sort_values(ascending=False)
    for n in (5, 10, 20):
        drop = set(by_day.head(n).index)
        e = _ev(sub[~sub.date.isin(drop)], cal, a.boot)
        _line(f"删最好 {n} 天（{n} 天）", e, base)
    e = _ev(sub[~sub.date.isin(set(by_day.head(10).index))], cal, a.boot)
    verdict4 = bool(e and e["R"] > GATE)
    print(f"\n  判定：删最好 10 天后 R={e['R']:.2f} "
          f"{'>' if verdict4 else '≤'} {GATE} → {'通过' if verdict4 else '不通过'}"
          if e else "")

    # ---- ⑤ 收益是不是来自市场下跌
    print("=" * 96)
    print("⑤ 收益来源：赚钱的块是不是恰好市场在跌")
    print("=" * 96)
    print("  这是最关键的一项。若块 R 与该块标的平均 20 日收益强负相关，")
    print("  那这个策略本质是「买下跌保险」，超额里含承担崩盘风险的补偿，")
    print("  不是纯粹的定价错误。这不否定策略，但必须知道钱从哪来。")
    print()
    uv = dwcore.underlying_vols()
    uv = uv.assign(date=pd.to_datetime(uv.date))
    px = uv.pivot_table(index="date", columns="underlying", values="S").sort_index()
    fwd = px.shift(-H) / px - 1
    mkt = fwd.mean(axis=1).dropna()          # 等权标的 20 日收益
    cal_list = sorted(sub.date.unique())
    pos = {d: i for i, d in enumerate(cal_list)}
    mk = []
    for b in blocks:
        days = [d for d in cal_list if pos[d] // H == b]
        vals = mkt.reindex([pd.Timestamp(d) for d in days]).dropna()
        mk.append({"blk": b, "mkt": float(vals.mean()) if len(vals) else np.nan})
    mk = pd.DataFrame(mk)

    per_b = []
    for b in blocks:
        e = _ev(sub[sub._blk == b], cal, 100)
        if e:
            per_b.append({"blk": b, "R": e["R"], "mret": e["mret"],
                          "n": len(sub[sub._blk == b]),
                          "start": str(sub[sub._blk == b].date.min())[:10]})
    pb = pd.DataFrame(per_b).merge(mk, on="blk").dropna()

    print(f"  {'块':>3s}{'起始日':>12s}{'样本':>7s}{'R':>7s}"
          f"{'策略平均':>10s}{'标的20日':>10s}")
    for _, r in pb.iterrows():
        print(f"  {int(r.blk):>3d}{r.start:>12s}{int(r.n):>7d}"
              f"{r.R:>7.2f}{r.mret:>9.1f}%{r.mkt * 100:>9.1f}%")

    c1 = pb.R.corr(pb.mkt)
    neg_b, pos_b = pb[pb.mkt < 0], pb[pb.mkt >= 0]
    print()
    print(f"  相关系数  R ~ 标的 20 日收益          {c1:+.3f}")
    print(f"  标的下跌的块（{len(neg_b)} 个）："
          f"策略平均 {neg_b.mret.mean():+.1f}%  R 中位 {neg_b.R.median():.2f}")
    print(f"  标的上涨的块（{len(pos_b)} 个）："
          f"策略平均 {pos_b.mret.mean():+.1f}%  R 中位 {pos_b.R.median():.2f}")
    # 第⑤条的判定文案与逻辑曾经不一致（2026-12-07 修）：
    # 旧代码要求 pos>1 且 neg>pos，但打印只写「上涨块 R 中位 > 1」，
    # 于是出现「判读说不是纯保险，判定却写不通过」的自相矛盾。
    #
    # 现在只判「上涨块 R 中位 > 1」——这才是「不依赖市场下跌」的定义；
    # 而 neg>pos 恰恰是「依赖下跌」的证据，不该作为通过条件。
    # 另加最少块数：1 个块的「中位数」是单点，不构成证据。
    MIN_B = 2
    verdict5 = bool(len(neg_b) >= MIN_B and len(pos_b) >= MIN_B
                    and pos_b.R.median() > 1.0)
    print()
    if len(neg_b) and len(pos_b):
        if pos_b.R.median() > 1.0:
            print("  判读：上涨的块 R 中位仍 > 1 → 不是纯粹的下跌保险，")
            print("        存在与市场方向无关的部分。")
        else:
            print("  判读：上涨的块 R 中位 ≤ 1 → 赚钱依赖市场下跌，")
            print("        本质是买保险，不是全天候的定价错误。")
    if len(pos_b) < MIN_B or len(neg_b) < MIN_B:
        print(f"  ⚠ 块数不足（下跌 {len(neg_b)} / 上涨 {len(pos_b)}，"
              f"各需 ≥{MIN_B}）：本条无法判定，按不通过处理。")
    print(f"\n  判定（上涨块 R 中位 > 1，且两侧各≥{MIN_B}块）："
          f"{'通过' if verdict5 else '不通过'}")
    print()

    # ---- 总判定
    print("=" * 96)
    print(f"总判定（前四条门槛 R > 1.5；第⑤条：上涨块 R 中位>1 且两侧各≥{MIN_B}块；"
          f"全过才算稳）")
    print("=" * 96)
    vs = [("① 留一块最差", verdict1), ("② 删前 3 大标的", verdict2),
          ("③ 前后两段", verdict3), ("④ 删最好 10 天", verdict4),
          (f"⑤ 上涨块 R 中位>1（两侧≥{MIN_B}块）", verdict5)]
    for lab, ok in vs:
        print(f"  {lab:22s} {'通过' if ok else '不通过'}")
    npass = sum(1 for _, ok in vs if ok)
    print(f"\n  {npass}/{len(vs)} 通过")
    if npass == len(vs):
        print("  结论：结构稳健，不是少数块/标的/日子撑起来的，也不纯粹靠市场下跌。")
    else:
        print("  结论：未通过的项指出的正是脆弱点，结论必须降级表述。")


if __name__ == "__main__":
    main()
