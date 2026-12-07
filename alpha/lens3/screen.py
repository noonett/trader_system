# -*- coding: utf-8 -*-
"""screen —— 港股权证筛选的唯一入口。

规则来源：docs/rules.md（经 32 变量 × 2 品种 = 64 次检验 + 六项验证，2026-12-06 重构后重算）
    看跌 → gap 前20% + BS|delta| <= 0.30 + IV偏斜 < 当日中位   R=2.56 [2.08]
    看涨 → gap 前20% + BS|delta| <= 0.30                       R=1.17 [1.03]（平均收益为负）

为什么认沽是三层：
    三个信号两两正交（IV偏斜与 delta 相关 +0.014、与 gap −0.183、delta 与 gap +0.013）。
    逐层贡献（2026-12-06 重构后重算，规范面板）：全部认沽 1.60 → +delta 1.79 → +gap 2.36 → +偏斜 2.56。

为什么认购只有两层：
    认购的 gap 基础层失效——同一层在认沽上 R=1.35，在认购上只有 0.84（低于 1）。
    重构后重算：认购两层 R=1.17，平均收益 −20.9%、方向对 25.9%，不应使用。

用法：
    python -m lens3.screen                    全量排序
    python -m lens3.screen 00700 put          单标的
    python -m lens3.screen --daily            每日/每周检查
    python -m lens3.screen --date 2026-12-04  指定数据日
"""
from __future__ import annotations

from . import dwcore
from . import sample

import argparse
import os

import numpy as np
import pandas as pd

OUT = dwcore.OUT

def _perf(name: str) -> dict:
    """从 sample.PERF 取业绩数字，保证全项目只有一处定义。"""
    p = dict(sample.PERF[name])
    return {
        "R": p["R"], "R_lo": p["R_lo"], "p_be": p["p_be"],
        "p_cons": round(1 / (1 + p["R_lo"]) * 100, 1),
        "n_firm": p["n_firm"], "n_bet": p["n_bet"], "n_obs": p["n_obs"],
        "blocks": p.get("blocks"), "kelly_quarter": p.get("kelly_quarter"),
        "caveat": p.get("caveat", ""),
    }


RULE = dict(
    delta_max=sample.RULES["put_v5"]["abs_delta_max"],
    gap_pct=sample.RULES["put_v5"]["gap_top"],
    horizon=20,
    **_perf("put_v5"),
    ok_ret=50.9, bad_ret=-17.9,
)

# 认购侧：只有两层，且明显弱于认沽。
# 根因是认购的 gap 基础层失效——同一层在认沽上 R=1.35，在认购上只有 0.84（低于 1）。
# 2026-12-06 重构后重算：平均收益 −20.9%、方向对 25.9%，比之前记的更糟。
RULE_C = dict(
    delta_max=sample.RULES["call_v5"]["abs_delta_max"],
    gap_pct=sample.RULES["call_v5"]["gap_top"],
    **_perf("call_v5"),
)


def tags_of(dte, vwap, r2, delta):
    t = []
    if 25 <= dte <= 60:
        t.append("期限优")
    elif 61 <= dte <= 120:
        t.append("期限可")
    elif dte > 250:
        t.append("期限过长")
    if vwap >= 0.10:
        t.append("成本可")
    elif vwap < 0.05:
        t.append("成本差")
    if pd.notna(r2) and r2 < 0.2:
        t.append("R²低")
    if abs(delta) < 0.10:
        t.append("极虚值")
    return t


def verdict(side, delta):
    if side == "认购":
        return "✗认购无规则"
    if pd.isna(delta):
        return "—"
    d = abs(float(delta))
    return "✓" if d <= RULE["delta_max"] else f"✗δ{d:.2f}"


def render(df, n, title):
    if not len(df):
        print(f"\n{title}：无")
        return
    print()
    print("=" * 132)
    print(f"{title}   共 {len(df)} 只   按 gap 降序")
    print("=" * 132)
    print(f"{'代码':7s}{'标的':14s}{'行权':>8s}{'现价':>8s}{'价外':>7s}"
          f"{'剩':>4s}{'均价':>8s}{'BSδ':>7s}{'IV':>6s}{'偏斜':>7s}"
          f"{'最低波':>7s}{'gap':>7s}{'R²':>6s}  标记")
    for r in df.head(n).itertuples():
        nm = str(getattr(r, "name", ""))[:12]
        r2 = f"{r.r2:.2f}" if pd.notna(getattr(r, "r2", np.nan)) else "—"
        sk = f"{r.iv_skew:+.1f}" if pd.notna(getattr(r, "iv_skew", np.nan)) else "—"
        tg = tags_of(r.dte, r.vwap, getattr(r, "r2", np.nan), r.d_bs)
        print(f"{r.code:7s}{nm:14s}{r.strike:>8.2f}{r.S:>8.2f}{r.otm:>+7.1f}"
              f"{r.dte:>4d}{r.vwap:>8.4f}{r.d_bs:>+7.3f}{r.iv:>5.0f}%{sk:>7s}"
              f"{r.vmin:>6.1f}%{r.gap:>+6.1f}{r2:>6s}  "
              f"{'·'.join(tg) if tg else '—'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("underlying", nargs="?", default=None)
    ap.add_argument("side", nargs="?", choices=["call", "put", "c", "p"],
                    default=None)
    ap.add_argument("--date", default=None)
    ap.add_argument("--daily", action="store_true")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--otm", type=float, default=None,
                    help="展示用 |价外| 上限（%%）。默认取规则值（put_v5 的 "
                         "otm_abs_max），即与研究口径一致；传 25 可收紧到更可执行的子集")
    args = ap.parse_args()

    # 面板统一走 sample.panel（need_forward=False 保留最新一天）。
    # 之前这里调 dwcore.load_panel()，是第四条独立面板路径；
    # 那条路和 sample.panel 的列与过滤都可能分叉（实测研究面板
    # 因为要求前向收益完整会剔掉最后 20 天，直接拿它算「今日候选」是错的）。
    full, _cal = sample.panel(h=20, need_forward=False,
                              with_fin=True, with_raw=True)
    day = full.date.max() if args.date is None else pd.Timestamp(args.date)
    d = full[full.date == day].copy()
    if not len(d):
        print(f"无数据（面板最新 {pd.Timestamp(full.date.max()).date()}）")
        return
    # 展示口径默认**与研究口径一致**（规则里的 otm_abs_max，当前 40）。
    #
    # 2026-12-07 之前这里硬编码 25%，导致「简报看到 15 只、规则实际 24 只」——
    # 展示层和研究层各一套数字，违反「看到的必须是测过的」。
    # 需要更严的可执行性收紧时显式传 --otm 25，并在输出里标注。
    otm_cap = (args.otm if args.otm is not None
               else sample.RULES["put_v5"]["otm_abs_max"])
    d = d[d.otm.abs() <= otm_cap].copy()
    # 只用自算的 BS delta，不用港交所的 delta 字段：
    # 实测两者相关仅 0.6245，绝对误差中位 0.243，71% 的观测误差 >0.10。
    d = d[d.d_bs.notna()].copy()

    # 单标的
    if args.underlying and args.side:
        und = args.underlying.zfill(5)
        want_call = args.side in ("call", "c")
        sub = d[(d.underlying == und) & (d.call == want_call)]
        sub = sub[sub.d_bs.notna()]
        if not len(sub):
            print(f"{und} 没有{'认购' if want_call else '认沽'}权证")
            return
        sd = "认购" if want_call else "认沽"
        nm = sub.name.iloc[0] if "name" in sub else ""
        print("=" * 132)
        print(f"{und} {nm}  {sd}   标的 {sub.S.iloc[0]:.2f}   "
              f"数据日 {day.date()}")
        print(f"规则：{sd} → " + (
            f"gap 前{RULE['gap_pct']*100:.0f}% + |delta|<={RULE['delta_max']}"
            + ("" if want_call else " + IV偏斜<当日中位")))
        if want_call:
            print(f"      R={RULE_C['R']} [{RULE_C['R_lo']}, ...]  "
                  f"门槛 {RULE_C['p_be']}%  （认购只有两层，且弱于认沽）")
        else:
            print(f"      R={RULE['R']} [{RULE['R_lo']}, ...]  "
                  f"门槛 {RULE['p_be']}%  方向对 {RULE['ok_ret']}% / "
                  f"错 {RULE['bad_ret']}%")
        print(f"      该标的 BS|delta| 区间 {sub.d_bs.abs().min():.3f}~"
              f"{sub.d_bs.abs().max():.3f}   "
              f"IV偏斜 {sub.iv_skew.iloc[0]:+.1f}（当日中位 "
              f"{sub.skew_med.iloc[0]:+.1f}）" if "iv_skew" in sub
              else "")
        print("=" * 132)
        render(sub.sort_values("gap", ascending=False), args.top, "")
        return

    # 筛选统一走 sample.select —— 生产必须显示研究实测出来的那个规则。
    #
    # 2026-12-07 修正。此前这里把规则手写了一遍，和 sample.select 有四处分叉：
    #   vwap>=0.05 / dte.between(25,250)  硬编码（RULES 里明明有）
    #   gap 前20%  用 qcut(...)==4        （select 用 rank(pct) > 1-gap_top）
    #   **gap > 0**  多出来的条件           （RULES 里没有，回测也没测过）
    # 实测后果（2026-12-04）：认沽两边都是 15 只；认购 screen 只给 1 只，
    # 而规则实际是 6 只 —— 5 只被那个没测过的 gap>0 挡掉了。
    #
    # R=3.91 / R=1.23 这些基准全部来自 sample.select（不含 gap>0），
    # 所以生产多一道闸就是"看到的不是测过的"。要加条件就写进 RULES 并重测。
    hit = sample.select(d, "put_v5").sort_values("gap", ascending=False)
    hit_c = sample.select(d, "call_v5").sort_values("gap", ascending=False)

    # 未筛选的全池，只用于打印漏斗（多少只 → 过 delta 的多少只 → 可行动多少只）
    puts = d[~d.call].copy()
    calls = d[d.call].copy()

    if args.daily:
        # 区制是规则的硬前提（sample.RULES 里 put_v5/call_v5 都带
        # exclude_regimes=("高波期",)）。生产输出必须把它写成结论，
        # 否则又会「展示看到的不是规则测过的」——2026-12-07 的教训。
        reg = (str(d.regime.iloc[0]) if "regime" in d.columns
               and d.regime.notna().any() else "未知")
        gated = "高波期" in sample.RULES["put_v5"].get("exclude_regimes", ())
        blocked = gated and reg == "高波期"

        print()
        print("=" * 132)
        print(f"数据日 {day.date()}   区制【{reg}】")
        print("=" * 132)
        if blocked:
            print("  ⚠ 高波期：规则已定义本区制不交易。下列候选仅供观察，不可执行。")
            print("    依据（滚动 250 日区制阈值，H=20）：高波期 R=1.39 [1.06, 1.77]、")
            print("    平均 −9.3%、方向对 33.0%。R 的区间下界虽 > 1，但期望为负——")
            print("    赔率与期望背离，赢得多但胜率低。短持有期在高波期全部为负期望。")
            print("    复核：python -m alpha.lens3.studies regime")
        elif reg == "未知":
            print("  ⚠ 区制未知（regime 未接入）：规则无法确认可否执行，按不可执行处理。")
        else:
            print(f"  ✓ {reg}：不在排除区制内，候选可执行（仍受 20 日平仓与仓位约束）。")

        if blocked or reg == "未知":
            # 观察视图：为展示而临时去掉闸门。执行口径（hit）仍是空的，
            # 所以两套数字不会混——这里只解释「假如允许，规则会看上谁」。
            view = sample.select(d, "put_v5", exclude_regimes=())
            view_c = sample.select(d, "call_v5", exclude_regimes=())
        else:
            view, view_c = hit, hit_c
        if not len(view):
            print("  【认沽】无 —— 今日没有同时满足三层条件 + 成本可的权证")
        else:
            render(view.sort_values("gap", ascending=False), 20,
                   "【认沽 · 符合 v5 三层规则（仅供观察，当前区制不可执行）】"
                   if blocked else "【认沽 · 符合 v5 三层规则】")
        if view_c is not None and len(view_c):
            render(view_c.sort_values("gap", ascending=False), 10,
                   "【认购 · 符合两层规则（弱，仅供参考）】")
        # 漏斗只作解释，筛选已经由 sample.select 做完。
        # delta 门槛从 RULES 读，避免这里再硬编码一个 0.30 跟规则走散。
        _dm = sample.RULES["put_v5"]["abs_delta_max"]
        n_d = int((puts.d_bs.abs() <= _dm).sum())
        n_s = int(((puts.d_bs.abs() <= _dm)
                   & (puts.iv_skew < puts.skew_med)).sum())
        act = 0 if blocked or reg == "未知" else len(hit)
        print()
        print(f"[每日] {day.date()}  区制 {reg} → "
              f"{'禁止开仓' if blocked else ('区制未知，按禁止处理' if reg == '未知' else '允许开仓')}")
        print(f"  认沽 {len(puts)} 只 → BS|δ|≤0.30 的 {n_d} 只"
              f" → 再叠偏斜的 {n_s} 只 → 规则命中 {len(hit)} 只"
              f" → 可执行 {act} 只")
        print(f"  认购 {len(calls)} 只 → BS|δ|≤0.30 + gap 前20% 的 "
              f"{len(hit_c) if hit_c is not None else 0} 只"
              f"（弱规则{'；高波期同样禁止' if gated else ''}）")
        print(f"  认沽规则：gap前20% + BS|delta|≤0.30 + IV偏斜<当日中位"
              f"{' + 非高波期' if gated else ''}")
        print(f"    R={RULE['R']} [{RULE['R_lo']}]  门槛 {RULE['p_be']}%  "
              f"{RULE['n_firm']}标的/{RULE['n_bet']}下注  1/4凯利 "
              f"{RULE['kelly_quarter']}%")
        print(f"  认购规则：gap前20% + BS|delta|≤0.30（两层，地基不牢）")
        print(f"    R={RULE_C['R']} [{RULE_C['R_lo']}]  门槛 {RULE_C['p_be']}%（不建议单独使用）")
        print(f"  注意：{RULE['caveat']}；腾讯单标的贡献约 19%")
        return

    print("=" * 132)
    print(f"全量排序   数据日 {day.date()}   |价外|≤{otm_cap:g}% {len(d)} 只"
          f"（认购 {len(calls)} / 认沽 {len(puts)}）"
          + ("   ← 展示口径已收紧（规则口径 40%）" if args.otm is not None else ""))
    print(f"规则 v5：认沽 gap前20%+BS|delta|≤0.30+偏斜<中位  R={RULE['R']} [{RULE['R_lo']}]  "
          f"门槛 {RULE['p_be']}%   认购两层 R={RULE_C['R']} [{RULE_C['R_lo']}] 门槛 {RULE_C['p_be']}%")
    print("=" * 132)
    render(calls, args.top, "【认购】全量")
    render(puts.sort_values("gap", ascending=False), args.top, "【认沽】全量")
    render(hit, 30, "【认沽·合规】v5 三层命中")
    if hit_c is not None and len(hit_c):
        render(hit_c, 15, "【认购·合规】两层命中（弱规则）")

    cols = ["code", "underlying", "name", "cp", "strike", "S", "otm", "dte",
            "vwap", "delta", "iv", "rv20", "rv60", "rv120", "vmin", "gap",
            "gq", "r2", "pb", "roe"]
    cols = [c for c in cols if c in d.columns]
    allr = pd.concat([calls, puts]).sort_values(["call", "gap"],
                                                ascending=[True, False])
    allr[cols].to_csv(os.path.join(OUT, "screen_all.csv"), index=False,
                      encoding="utf-8-sig")
    print(f"\n→ 全部 {len(allr)} 只已导出 out/screen_all.csv")


if __name__ == "__main__":
    main()
