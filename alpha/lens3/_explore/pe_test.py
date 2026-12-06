# -*- coding: utf-8 -*-
"""加估值维度（PE / PB）能不能改善盈亏比。

为什么这个问题重要：
    现在的规则只用了 ROE（纯会计，不含价格）和 gap（权证的隐含波动）。
    两者都不涉及「这只股票现在贵不贵」。
    而 PE = PB / ROE，三者只有两个独立——加 PE 等于加「价格」维度。

历史的教训：
    本项目早期测过 PB 历史分位选股，结论是证伪的
    （IC t=-1.15，策略年化 -4.7%）。
    但那测的是「PB 分位单独选股」，
    不是「在同一 ROE 带内用 PE/PB 分层」。

数据：
    fin_hist 有 bps 和 eps（PIT 对齐），权证面板有标的现价 S。
    → PB = S / bps，PE = S / eps_ttm。
    亏损公司的 PE 无意义，标记为缺失。
"""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
H = 20


def load_fin_ttm() -> pd.DataFrame:
    """带 PIT 的 BPS 与 TTM EPS（财年识别已修正）。"""
    cache = os.path.join(OUT, "fin_ttm.pkl")
    if os.path.exists(cache):
        return pd.read_pickle(cache)
    rows = []
    fh = os.path.join(OUT, "fin_hist")
    for f in os.listdir(fh):
        if not f.endswith(".json"):
            continue
        code = f[:-5]
        try:
            js = json.loads(open(os.path.join(fh, f), encoding="utf-8").read())
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(js, list) or len(js) < 2:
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
        mon = {}
        for d in rds:
            mon[d.month] = mon.get(d.month, 0) + 1
        fy = max(mon, key=lambda m: (mon[m], m == 12))
        for i, rd in enumerate(rds):
            eps = recs[rd].get("eps")
            bps = recs[rd].get("bps")
            if eps is None or bps is None or bps == 0:
                continue
            if rd.month == fy:
                e = eps
            else:
                fp = ps = None
                for j in range(i - 1, -1, -1):
                    d = rds[j]
                    if d.month == fy and fp is None:
                        fp = recs[d].get("eps")
                    if d.month == rd.month and d.year == rd.year - 1 and ps is None:
                        ps = recs[d].get("eps")
                    if fp is not None and ps is not None:
                        break
                e = eps * 2 if (fp is None or ps is None) else eps + fp - ps
            rows.append(dict(code=code, avail=rd + pd.Timedelta(days=90),
                             eps_ttm=e, bps=bps))
    d = pd.DataFrame(rows)
    d.to_pickle(cache)
    return d


def boot(a, b, n=1500, seed=9):
    rng = np.random.default_rng(seed)
    ia, ib = a.values, b.values
    out = []
    for _ in range(n):
        sa = ia[rng.integers(0, len(ia), len(ia))].mean()
        sb = ib[rng.integers(0, len(ib), len(ib))].mean()
        if sb < 0:
            out.append(sa / abs(sb))
    return np.array(out)


def stat(s, is_call):
    ok = s[s.und_fwd > 0] if is_call else s[s.und_fwd <= 0]
    no = s[s.und_fwd <= 0] if is_call else s[s.und_fwd > 0]
    a = ok.groupby("date").ret.mean()
    b = no.groupby("date").ret.mean()
    if len(a) < 8 or len(b) < 6 or b.mean() >= 0:
        return None
    R = a.mean() / abs(b.mean())
    bs = boot(a, b)
    lo = np.percentile(bs, 2.5) if len(bs) > 100 else np.nan
    return dict(ra=a.mean(), rb=b.mean(), R=R, lo=lo,
                n=len(ok), nfirm=ok.underlying.nunique(),
                na=len(a), nb=len(b))


def main():
    eq = pd.read_pickle(os.path.join(OUT, "panel_fix_h20.pkl"))
    eq["date"] = pd.to_datetime(eq.date)
    # 面板聚合时丢了 S，从原始面板补回
    core = pd.read_pickle(os.path.join(OUT, "panel_core.pkl"))
    smap = (core[["underlying", "date", "close"]]
            .drop_duplicates(["underlying", "date"]))
    # 港交所的 close 是权证价，不是标的价；用标的日线
    uv = pd.read_pickle(os.path.join(OUT, "uv_core.pkl"))
    uv["date"] = pd.to_datetime(uv.date)
    eq = eq.merge(uv[["underlying", "date", "S"]], on=["underlying", "date"],
                  how="left")
    fin = load_fin_ttm()
    fin = fin.rename(columns={"code": "underlying", "avail": "date"})
    fin = fin.sort_values("date")
    eq = eq.sort_values("date")
    # 只保留最新一期 PIT 数据
    fin = fin.drop_duplicates(["underlying", "date"], keep="last")
    eq = pd.merge_asof(eq, fin[["underlying", "date", "eps_ttm", "bps"]],
                       on="date", by="underlying", direction="backward")
    eq["pb"] = eq.S / eq.bps
    eq["pe"] = np.where(eq.eps_ttm > 0, eq.S / eq.eps_ttm, np.nan)
    ok_pb = eq.pb.between(0.1, 50).sum()
    ok_pe = eq.pe.between(0.5, 200).sum()
    print(f"面板 {len(eq):,}  有 PB 的 {ok_pb:,}  有正 PE 的 {ok_pe:,} "
          f"({ok_pe/len(eq)*100:.0f}%)")

    put = eq[(~eq.call) & (eq.roe >= 10) & (eq.roe < 20) & (eq.gap_q == 4)]
    print(f"\n认沽 ROE 10~20% 高gap 样本：{len(put):,}")

    print()
    print("=" * 96)
    print("一、基准（不加估值）")
    print("=" * 96)
    b = stat(put, False)
    if b:
        print(f"  R = {b['R']:.2f}  [{b['lo']:.2f}, ...]  "
              f"方向对 {b['ra']*100:+.1f}%  错 {b['rb']*100:+.1f}%  "
              f"独立标的 {b['nfirm']}")

    print()
    print("=" * 96)
    print("二、按 PB 分档（PE = PB/ROE，所以 PB 就是价格维度）")
    print("=" * 96)
    p = put.dropna(subset=["pb"]).copy()
    p = p[p.pb.between(0.1, 50)]
    p["pbbin"] = pd.qcut(p.pb, 3, labels=["低PB", "中PB", "高PB"])
    print(f"  {'分档':8s}{'PB范围':>16s}{'R':>7s}{'R下界':>7s}"
          f"{'对':>8s}{'独立标的':>9s}")
    for bb in p.pbbin.cat.categories:
        s = p[p.pbbin == bb]
        r = stat(s, False)
        if not r:
            print(f"  {bb:8s} 样本不足")
            continue
        rng = f"{s.pb.min():.1f}~{s.pb.max():.1f}"
        print(f"  {bb:8s}{rng:>16s}{r['R']:>7.2f}{r['lo']:>7.2f}"
              f"{r['ra']*100:>+7.1f}%{r['nfirm']:>9d}")

    print()
    print("=" * 96)
    print("三、按 PE 分档（只用正 PE）")
    print("=" * 96)
    q = put.dropna(subset=["pe"]).copy()
    q = q[q.pe.between(0.5, 200)]
    if len(q) > 60:
        q["pebin"] = pd.qcut(q.pe, 3, labels=["低PE", "中PE", "高PE"])
        print(f"  {'分档':8s}{'PE范围':>18s}{'R':>7s}{'R下界':>7s}"
              f"{'对':>8s}{'独立标的':>9s}")
        for bb in q.pebin.cat.categories:
            s = q[q.pebin == bb]
            r = stat(s, False)
            if not r:
                print(f"  {bb:8s} 样本不足")
                continue
            rng = f"{s.pe.min():.1f}~{s.pe.max():.1f}"
            print(f"  {bb:8s}{rng:>18s}{r['R']:>7.2f}{r['lo']:>7.2f}"
                  f"{r['ra']*100:>+7.1f}%{r['nfirm']:>9d}")
    else:
        print(f"  正 PE 样本仅 {len(q)}，不足")

    print()
    print("=" * 96)
    print("四、加入估值后，是否减少对腾讯的依赖")
    print("=" * 96)
    for tag, sub in (("不加估值", put),
                     ("加 PB 低档", p[p.pbbin == "低PB"] if len(p) else put)):
        if not len(sub):
            continue
        s0 = stat(sub, False)
        s1 = stat(sub[sub.underlying != "00700"], False)
        if not s0 or not s1:
            continue
        print(f"  {tag:12s} R={s0['R']:5.2f} (剔腾讯 {s1['R']:5.2f}, "
              f"变化 {(s1['R']-s0['R'])/s0['R']*100:+.0f}%)  "
              f"标的 {s0['nfirm']}")

    print()
    print("=" * 96)
    print("结论")
    print("=" * 96)
    print("  若 PE/PB 分档后 R 的区间下界明显高于基准，且独立标的不下降，")
    print("  说明估值维度有增量。")
    print("  若分档后 R 反而更不稳（下界下降、标的大幅减少），说明是过拟合。")


if __name__ == "__main__":
    main()
