# -*- coding: utf-8 -*-
"""L3 账本打分：到期后回看，判断方向对不对。

用法：
    python -m lens3.score          # 查看进度（未到期只报当前浮动）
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

    print("=" * 74)
    print(f"L3 账本打分  |  今天 {today}  |  到期 {DUE}  |  剩余 {days_left} 天")
    print("=" * 74)
    print(f"{'代码':8s}{'名称':14s}{'方向':6s}{'基线':>9s}{'现价':>9s}"
          f"{'涨跌':>9s}{'判对?':>7s}")

    hits, n = 0, 0
    for code, b in base.items():
        cur = px(code)
        if cur is None:
            print(f"{code:8s}{b['name']:14s}  取价失败")
            continue
        chg = (cur / b["px"] - 1) * 100
        want_up = b["dir"] == "up"
        hit = (chg > 0) if want_up else (chg < 0)
        if due:
            n += 1
            hits += int(hit)
        mark = ("✅" if hit else "❌") if due else ("·" if hit else "·")
        print(f"{code:8s}{b['name']:14s}{b['dir']:6s}{b['px']:>9.2f}{cur:>9.2f}"
              f"{chg:>+8.1f}%{mark:>7s}")

    print()
    if due:
        print(f"命中 {hits}/{n} = {hits/n*100:.0f}%" if n else "无样本")
        print("（注：±10% 幅度是否达成另行统计，此处只判方向）")
    else:
        print(f"未到期，仅报浮动。{days_left} 天后用同一命令打分。")
        print("现在看到的方向对错**不算数**——中途可能反转。")

    print(f"\n账本记录数：{len(led.rows)}")
    print("=" * 74)


if __name__ == "__main__":
    main(force="--force" in sys.argv)
