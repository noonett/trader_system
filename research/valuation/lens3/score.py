# -*- coding: utf-8 -*-
"""L3 账本打分：到期后回看，判断方向对不对。

关键设计——三层报分，防止选择偏差：
    ALL     全部 127 条  → 规则的方向判断准不准（未被任何事后标准筛选）
    A       可交易 78 条 → 加上 R:R 过滤后的实际战绩
    B      不可交易 49 条 → 对照组；若 B 命中率不低于 A，
                           说明 R:R 过滤无增量甚至有害

用法：
    python -m lens3.score          # 未到期只报浮动
    python -m lens3.score --force  # 强制按当前价打分（即使未到期）
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lens3.core import Ledger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "out", "baseline.json")
S = requests.Session()
S.trust_env = False
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}
DUE = dt.date.fromisoformat(os.environ.get("LENS3_DUE", "2027-02-03"))


def px(code: str):
    for _ in range(3):
        try:
            r = S.get(f"https://qt.gtimg.cn/q=hk{code}", headers=H, timeout=15,
                      proxies={"http": None, "https": None})
            return float(r.text.split("~")[3])
        except Exception:  # noqa: BLE001
            pass
    return None


def block(title: str, agg: dict):
    print(f"\n{title}")
    print(f"  样本 {agg['n']:3d}  命中率 "
          f"{(agg['hit']/agg['n']*100 if agg['n'] else 0):5.1f}%  "
          f"平均涨跌 {(agg['chg']/agg['n'] if agg['n'] else 0):+6.2f}%")
    return agg


def main(force: bool = False):
    if not os.path.exists(BASE):
        print("没有基线文件，先跑 lens3.seed")
        return
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    led = Ledger(os.path.join(HERE, "out", "ledger.json"))

    today = dt.date.today()
    days_left = (DUE - today).days
    due = force or days_left <= 0

    print("=" * 76)
    print(f"L3 账本打分  |  今天 {today}  |  到期 {DUE}  |  剩余 {days_left} 天")
    print("=" * 76)

    cohorts = {"ALL": {"n": 0, "hit": 0, "chg": 0.0},
               "A_tradable": {"n": 0, "hit": 0, "chg": 0.0},
               "B_nontradable": {"n": 0, "hit": 0, "chg": 0.0}}
    rows_out = []
    pxcache: dict[str, float | None] = {}

    for vid, b in base.items():
        code = b["code"]
        if code not in pxcache:
            pxcache[code] = px(code)
        cur = pxcache[code]
        if cur is None:
            continue
        chg = (cur / b["px"] - 1) * 100
        want_up = b["dir"] == "up"
        hit = (chg > 0) if want_up else (chg < 0)
        cohort = b.get("cohort", "A_tradable")
        for key in ("ALL", cohort):
            cohorts[key]["n"] += 1
            cohorts[key]["hit"] += int(hit)
            cohorts[key]["chg"] += chg
        rows_out.append((code, b["name"], b["dir"], b["px"], cur, chg, hit,
                         b.get("rr"), cohort))

    if due:
        print(f"{'代码':7s}{'名称':13s}{'向':4s}{'基线':>8s}{'现价':>8s}"
              f"{'涨跌':>8s}{'判对':>5s}{'盈亏比':>7s}{'队列':>9s}")
        for code, nm, dr, bp, cur, chg, hit, rr, co in rows_out:
            print(f"{code:7s}{str(nm)[:12]:13s}{dr:4s}{bp:>8.2f}{cur:>8.2f}"
                  f"{chg:>+7.1f}%{'✅' if hit else '❌':>5s}"
                  f"{(f'{rr:.2f}' if rr else '—'):>7s}{co:>9s}")

    print()
    print("=" * 76)
    print("三层报分（防止选择偏差）")
    print("=" * 76)
    block("ALL  全部样本 → 规则的方向判断准不准", cohorts["ALL"])
    block("A    可交易(盈亏比≥1) → 加 R:R 过滤后的战绩", cohorts["A_tradable"])
    block("B    不可交易(<1) → 对照组", cohorts["B_nontradable"])

    a, bb = cohorts["A_tradable"], cohorts["B_nontradable"]
    if due and a["n"] and bb["n"]:
        ra = a["hit"] / a["n"] * 100
        rb = bb["hit"] / bb["n"] * 100
        print()
        print(f"  A 与 B 命中率差：{ra-rb:+.1f} 个百分点")
        if rb >= ra:
            print("  → **R:R 过滤无增量甚至有害，应停用该过滤。**")
        elif ra - rb < 10:
            print("  → 差异不足 10 个百分点，视为噪声，不足以支持保留过滤。")
        else:
            print("  → A 明显优于 B，R:R 过滤有价值。")

    if not due:
        print()
        print(f"未到期，仅报浮动。{days_left} 天后用同一命令正式打分。")
        print("现在看到的方向对错**不算数**——中途可能反转。")

    print("=" * 76)


if __name__ == "__main__":
    main(force="--force" in sys.argv)
