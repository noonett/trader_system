# -*- coding: utf-8 -*-
"""screen —— 港股权证筛选的唯一入口（合并原 rank_all / combined / pick / screen2）。

用法：
    python -m lens3.screen                    全量排序（含 ROE 档位）
    python -m lens3.screen 00700 put          单标的全部权证
    python -m lens3.screen --daily            每日检查（供定时任务用）
    python -m lens3.screen --date 2026-12-04  指定数据日

决策规则（来自 rules_v1，经六道验证）：
    看涨 → 只要 ROE Q1（最低档）   方向对 +42.55%，方向错 −37.39%，门槛 46.8%
    看跌 → 优先 ROE Q4，其次 Q3    方向对 +48.51%，方向错 −21.97%，门槛 31.2%
    选券 → 该品种权证按 gap 排序取前 20%
    持有 → 20 个交易日
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

from . import dwcore

OUT = dwcore.OUT

# 验证结果（payoff.py / payoff_h.py / payoff_wealth.py，2026-12-06）
# R = 方向对收益 / |方向错收益|；门槛 = 1/(R+1)；保守门槛用 R 的 2.5% 分位
RULE = {
    "call": dict(
        band=(0, 5), label="无有效规则（PB 阈值全部无效）",
        ok_ret=30.9, bad_ret=-33.6, R=0.92, R_lo=0.77,
        p_be=52.1, p_cons=56.4, bets=104,
        verdict="R 区间含 1，认购侧无统计优势——不建议做"),
    "put": dict(
        band=(10, 20), label="PB >= 2.5 且 盈利为正（高估值 + 不亏损）",
        ok_ret=42.5, bad_ret=-25.2, R=1.69, R_lo=1.39,
        p_be=37.1, p_cons=41.8, bets=78,
        verdict="R 显著>1，18 标的 78 下注；剔腾讯+阿里后仍为 1.39"),
}
# 为什么用 PB 不用 ROE：
#   PE = PB / ROE，三者只有两个独立。
#   ROE 版本 R=1.95 但只有 12 个标的、腾讯占 30%；
#   PB>=2.5 版本 R=1.48，22 个标的、96 个独立下注、剔两家后仍>1。
#   且 PB 日频更新，ROE 半年才变一次。

# 持有期与凯利（payoff_wealth 的自举结果，h=20、p=55%）
KELLY = dict(h=20, p=0.55, R=1.69, f_full=0.26, f_quarter=0.065,
             median_wealth=2.2, p_profit=0.70, tail5=0.20)
E_P_LABEL = ""   # 占位，避免 f-string 里出现花括号


def classify(r: pd.Series) -> list:
    """给一行加标记。"""
    tags = []
    if 25 <= r.dte <= 60:
        tags.append("期限优")
    elif 61 <= r.dte <= 120:
        tags.append("期限可")
    if r.vwap >= 0.10:
        tags.append("成本可")
    elif r.vwap < 0.05:
        tags.append("成本差")
    if pd.notna(r.get("r2")) and r.r2 < 0.2:
        tags.append("R²低")
    # ROE 低于 -100% 意味着净资产为负，ROE 失去意义（不是"最差"，是无法比较）
    if pd.notna(r.get("roe")) and r.roe < -100:
        tags.append("负净资产")
    return tags


def roe_verdict(side: str, pb, ep=None) -> str:
    """判断是否符合规则。

    认沽 → 标的 PB >= 2.5 且 盈利为正（E/P > 0）
           高估值才跌得狠；亏损公司即使便宜也赚不到（实测 R=0.60）
    认购 → 无有效规则（PB 三档 R=0.92~0.97，区间含 1）
    """
    if side == "认购":
        return "✗认购无有效规则"
    if pd.isna(pb):
        return "—PB缺失"
    if pb < 2.5:
        return f"✗PB {pb:.1f}"
    if ep is None or pd.isna(ep):
        return "✓PB(无盈利数据)"
    if ep <= 0:
        return f"✗亏损{E_P_LABEL}"
    return "✓合规则"


def render(df: pd.DataFrame, n: int, title: str, show_roe: bool = True):
    if not len(df):
        print(f"\n{title}：无")
        return
    print()
    width = 150 if show_roe else 130
    print("=" * width)
    print(f"{title}   共 {len(df)} 只，按 gap 降序，前 {min(n, len(df))} 只")
    print("=" * width)
    head = (f"{'代码':7s}{'标的':13s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
            f"{'剩':>4s}{'均价':>8s}{'IV':>7s}{'最低波':>7s}{'gap':>7s}")
    if show_roe:
        head += f"{'PB':>8s}{'R²':>6s}  合规"
    else:
        head += f"{'R²':>6s}"
    head += "  标记"
    print(head)
    for r in df.head(n).itertuples():
        line = (f"{r.code:7s}{str(getattr(r, 'name', ''))[:11]:13s}"
                f"{r.strike:>8.2f}{r.S:>8.2f}{r.otm:>+7.1f}{r.dte:>4d}"
                f"{r.vwap:>8.4f}{r.iv:>6.1f}%{r.vmin:>6.1f}%{r.gap:>+6.1f}")
        if show_roe:
            rr = f"{r.r2:.2f}" if pd.notna(getattr(r, "r2", np.nan)) else "—"
            pb_s = f"{r.pb:.1f}" if pd.notna(getattr(r, "pb", np.nan)) else "—"
            vd = roe_verdict("认购" if r.call else "认沽",
                             getattr(r, "pb", np.nan),
                             getattr(r, "ep", np.nan))
            line += f"{pb_s:>8s}{rr:>6s}  {vd}"
        else:
            rr = f"{r.r2:.2f}" if pd.notna(getattr(r, "r2", np.nan)) else "—"
            line += f"{rr:>6s}"
        sd = "认购" if r.call else "认沽"
        tags = classify(pd.Series(dict(dte=r.dte, vwap=r.vwap,
                                       r2=getattr(r, "r2", np.nan),
                                       roe=getattr(r, "roe", np.nan))))
        line += f"  {sd}·{'·'.join(tags) if tags else '—'}"
        print(line)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("underlying", nargs="?", help="标的代码，如 00700")
    ap.add_argument("side", nargs="?", choices=["call", "put", "c", "p"],
                    help="方向")
    ap.add_argument("--date", default=None)
    ap.add_argument("--daily", action="store_true", help="每日检查格式")
    ap.add_argument("--top", type=int, default=20)
    args = ap.parse_args()

    d, day = dwcore.load_panel(args.date, with_roe=True)
    if not len(d):
        print("无数据")
        return
    d = dwcore.attach_meta(d)
    d = d[d.otm.abs() <= 25].copy()      # IV 可信区间

    # ---------- 单标的模式
    if args.underlying and args.side:
        und = args.underlying.zfill(5)
        want_call = args.side in ("call", "c")
        sub = d[(d.underlying == und) & (d.call == want_call)]
        sub = sub[sub.delta.abs().between(0.10, 0.95)]
        if not len(sub):
            print(f"{und} 没有{'认购' if want_call else '认沽'}权证")
            return
        sd = "认购" if want_call else "认沽"
        nm = sub.name.iloc[0] if "name" in sub else ""
        print("=" * 130)
        print(f"{und} {nm}  {sd}   标的现价 {sub.S.iloc[0]:.2f}   数据日 {day.date()}")
        rule = RULE["call" if want_call else "put"]
        print(f"规则：{sd} → {rule['label']}")
        print(f"      方向对 {rule['ok_ret']:+.2f}% / 方向错 {rule['bad_ret']:+.2f}%")
        print(f"      盈亏比 R = {rule['R']:.2f}（下界 {rule['R_lo']:.2f}）  "
              f"门槛 {rule['p_be']:.1f}%  保守门槛 {rule['p_cons']:.1f}%")
        print(f"      独立下注 {rule['bets']} 个 —— {rule['verdict']}")
        pv = sub.pb.iloc[0] if "pb" in sub else np.nan
        if pd.notna(pv):
            vd = roe_verdict(sd, pv)
            print(f"该标的 PB = {pv:.2f}   {vd}")
            if not vd.startswith("✓"):
                print("      按规则不该做这个方向")
        print("=" * 130)
        render(sub.sort_values("gap", ascending=False), args.top, "", True)
        return

    # ---------- 全量 / 每日
    calls = d[d.call].sort_values("gap", ascending=False)
    puts = d[~d.call].sort_values("gap", ascending=False)

    if args.daily:
        # 每日检查：只报符合规则的
        hit = []
        for side, sub, cond in (("认购", calls, ("call",)),
                                  ("认沽", puts, ("put",))):
            if "roe" not in sub:
                continue
            if side == "认沽":
                need_ep = (sub.eps_ttm > 0) if "eps_ttm" in sub else True
                ok = (sub.pb >= 2.5) & need_ep
            else:
                ok = pd.Series(False, index=sub.index)
            s = sub[ok]
            s = s[(s.gap > 0) & (s.vwap >= 0.10) & s.dte.between(25, 120)]
            if len(s):
                hit.append((side, s))
        total = sum(len(s) for _, s in hit)
        print()
        print("=" * 130)
        print(f"每日检查   数据日 {day.date()}   "
              f"符合规则的候选 {total} 只")
        print("=" * 130)
        if not total:
            print("  【无】今日没有同时满足「ROE 档位 + gap>0 + 成本可 + 期限可」的标的")
        for side, s in hit:
            render(s, 15, f"【{side}】符合规则")
        n_c = 0
        n_p = len(puts[(puts.pb >= 2.5) & (puts.eps_ttm > 0)]) if "pb" in puts else 0
        print()
        print(f"[每日] {day.date()}  认购 {len(calls)} 只  认沽 {len(puts)} 只  "
              f"可行动 {total} 只")
        print(f"       看涨：无有效规则（R 区间含 1，不建议做）")
        print(f"       看跌：标的 PB>=2.5 且盈利为正 + gap 前20%（R=1.69 区间[1.39,...]，保守门槛41.8%）")
        print(f"       持有20日  成本≤1%  凯利建议 1/4 = 资金6.5%  依据：18标的/78独立下注")
        return

    print("=" * 130)
    print(f"全量排序   数据日 {day.date()}   |价外|≤25% 的权证 {len(d)} 只")
    print(f"  认购 {len(calls)} 只   认沽 {len(puts)} 只   "
          f"有 ROE 的 {d.roe.notna().sum() if 'roe' in d else 0} 只")
    print("=" * 130)
    print("  rules_v1：看涨→ROE Q1（门槛 46.8%）   看跌→ROE Q4（门槛 31.2%）")
    render(calls, args.top, "【认购】全量", True)
    render(puts, args.top, "【认沽】全量", True)

    if "pb" in d:
        ok = puts[(puts.pb >= 2.5) & (puts.eps_ttm > 0)].copy()
        # 剔除负净资产与无 ROE 的，再按 gap 排序
        render(ok.sort_values("gap", ascending=False), 40,
               "【合规】PB>=2.5 且盈利为正 的认沽（认购侧无有效规则）", True)

    cols = ["code", "underlying", "name", "cp", "strike", "S", "otm", "dte",
            "vwap", "iv", "rv20", "rv60", "rv120", "vmin", "gap", "delta",
            "out_pct", "volume", "turnover", "r2", "roe", "roe_q"]
    cols = [c for c in cols if c in d.columns]
    d.sort_values(["call", "gap"], ascending=[True, False])[cols].to_csv(
        os.path.join(OUT, "screen_all.csv"), index=False, encoding="utf-8-sig")
    print()
    print(f"→ 全部 {len(d)} 只已导出 out/screen_all.csv")


if __name__ == "__main__":
    main()
