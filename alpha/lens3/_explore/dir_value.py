# -*- coding: utf-8 -*-
"""方向由人给定时，gap 信号能加多少价值。

问题的重新定义：
    此前我把「信号能否独立产生收益」当成核心问题，结论是不能。
    但如果使用者自己判断方向，那信号的任务就变成：
    在【给定的标的 + 给定的方向】下，挑出定价最有利的那张权证。

    这时该问的不是「多空价差多少」，而是：
        方向判断正确时，gap 高的权证比 gap 低的权证多赚多少？

检验设计：
    对每个 (标的, 日期)，比较该标的过去 20 日的涨跌方向。
    - 若标的上涨 → 看认购证，按 gap 分高低两组
    - 若标的下跌 → 看认沽证，按 gap 分高低两组
    这样「方向」由标的实际走势定义，衡量的是
    「在方向正确的前提下，gap 的选券能力」。

注意：
    这里仍然不是可交易策略（因为它用到了未来才知道的方向）。
    它衡量的是「信号在方向正确时的增益」，供人在方向判断后使用。
"""
from __future__ import annotations

import math
import os

import numpy as np
import pandas as pd

from . import dwcore as dw2
from .dwcore import build_forward

OUT = dw2.OUT


def main():
    d = pd.read_pickle(os.path.join(OUT, "panel_v2.pkl"))
    d = dw2.prepare(d)
    d = d[(d.vwap >= dw2.MIN_PRICE) & (d.volume >= dw2.MIN_VOLUME)
          & d.delta.abs().between(0.15, 0.85) & (d.dte >= 25)].copy()
    d["call"] = d.cp.str.lower().str.startswith("call")
    print("计算前向收益…", flush=True)
    d = build_forward(d)
    d = d.dropna(subset=["vwap_fwd"])
    d["ret"] = (d.vwap_fwd / d.vwap - 1).clip(-0.99, 20)

    # 标的自身未来 20 日方向
    cal = sorted(d.date.unique())
    pos = {x: i for i, x in enumerate(cal)}
    d["di"] = d.date.map(pos)
    uv = (d.groupby(["underlying", "di"]).S.first().reset_index()
          .sort_values(["underlying", "di"]))
    uv["und_fwd"] = uv.groupby("underlying").S.shift(-20) / uv.S - 1
    d = d.merge(uv[["underlying", "di", "und_fwd"]], on=["underlying", "di"],
                how="left")
    d = d.dropna(subset=["und_fwd"])
    print(f"样本 {len(d):,}   {d.code.nunique():,} 只   {d.date.nunique()} 天\n")

    # 方向正确的子集：涨看认购、跌看认沽
    right = d[((d.und_fwd > 0) & d.call) | ((d.und_fwd <= 0) & (~d.call))]
    print("=" * 90)
    print("一、方向正确时，gap 高 vs 低的收益差")
    print("=" * 90)
    for nm, sub in (("方向正确（涨买购/跌买沽）", right),
                    ("方向错误（涨买沽/跌买购）",
                     d[((d.und_fwd > 0) & (~d.call)) | ((d.und_fwd <= 0) & d.call)])):
        pr = []
        for dt, g in sub.groupby("date"):
            if len(g) < 80:
                continue
            n = max(int(len(g) * 0.20), 10)
            pr.append(dict(hi=g.nlargest(n, "gap").ret.mean(),
                           lo=g.nsmallest(n, "gap").ret.mean()))
        P = pd.DataFrame(pr).dropna()
        if len(P) < 15:
            continue
        sp = P.hi - P.lo
        t = sp.mean() / (sp.std(ddof=1) / math.sqrt(len(sp)))
        print(f"\n  {nm}")
        print(f"    天数 {len(P)}")
        print(f"    gap 高 20%: {P.hi.mean()*100:+7.2f}%")
        print(f"    gap 低 20%: {P.lo.mean()*100:+7.2f}%")
        print(f"    差值:       {sp.mean()*100:+7.2f}%   t = {t:+.2f}")

    # 逐标的层面的 IC
    print()
    print("=" * 90)
    print("二、逐日横截面 IC（只在方向正确的品种内）")
    print("=" * 90)
    for nm, sub in (("认购（标的上涨日）", d[d.call & (d.und_fwd > 0)]),
                    ("认沽（标的下跌日）", d[(~d.call) & (d.und_fwd <= 0)])):
        ics = []
        for dt, g in sub.groupby("date"):
            if len(g) < 40:
                continue
            x, y = g.gap.values, g.ret.values
            ok = np.isfinite(x) & np.isfinite(y)
            if ok.sum() < 40:
                continue
            rx = pd.Series(x[ok]).rank().values
            ry = pd.Series(y[ok]).rank().values
            if rx.std() == 0 or ry.std() == 0:
                continue
            ics.append(np.corrcoef(rx, ry)[0, 1])
        s = pd.Series(ics)
        if len(s) > 10:
            t = s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))
            print(f"  {nm:22s} IC {s.mean():+.3f}  t {t:+.2f}  天数 {len(s)}")

    # 方向正确率需要多高才抵消
    print()
    print("=" * 90)
    print("三、关键：方向正确率需要多高")
    print("=" * 90)
    good = d[((d.und_fwd > 0) & d.call) | ((d.und_fwd <= 0) & (~d.call))]
    bad = d[((d.und_fwd > 0) & (~d.call)) | ((d.und_fwd <= 0) & d.call)]
    # 取 gap 高 20%
    def top_ret(sub):
        pr = []
        for dt, g in sub.groupby("date"):
            if len(g) < 80:
                continue
            n = max(int(len(g) * 0.20), 10)
            pr.append(g.nlargest(n, "gap").ret.mean())
        return pd.Series(pr)
    rg, rb = top_ret(good), top_ret(bad)
    print(f"  方向正确：{rg.mean()*100:+.2f}%/20日")
    print(f"  方向错误：{rb.mean()*100:+.2f}%/20日")
    if len(rg) and len(rb) and rb.mean() < 0:
        p = -rb.mean() / (rg.mean() - rb.mean())
        print(f"  盈亏平衡的正确率：{p*100:.0f}%")
        print(f"  （低于这个正确率，方向错误会吃掉信号的全部增益）")

    d.to_pickle(os.path.join(OUT, "bt_direction.pkl"))


if __name__ == "__main__":
    main()
