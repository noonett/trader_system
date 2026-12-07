# -*- coding: utf-8 -*-
"""纸面跟踪 —— 用真实时间积累样本外证据。

为什么要这个东西
----------------
现有的全部结论都建立在 12 个月、11 个日历 20 日块上。
无论怎么切分、怎么校正，「独立事件只有 11 次」这个限制都突破不了。
继续在同一份数据上挖只会挖出过拟合。

唯一能在不买数据的前提下突破的办法：**从现在起，把每期候选记下来，
20 个交易日后回填真实结果**。这是真正的样本外，而且不可作弊——
记录写入后就固定了，不能事后修改。

设计上的三条纪律
----------------
1. **幂等**：同一数据日只记录一次，同一条 pick 只结算一次。
   重复运行不会重复写入，也不会改写历史。
2. **只追加不修改**：已写入的记录永不覆盖。发现错误时另起一行并注明。
3. **记录当时可见的一切**：不只记代码，还记下当时的 gap / delta / 偏斜 /
   区制 / 价格，这样将来回看时能判断「是不是当时的信号本身有问题」。

存储（这两份文件要入库，因为它就是审计凭证）
    alpha/lens3/paper/picks.csv      每次筛出的候选
    alpha/lens3/paper/settled.csv    20 个交易日后的真实收益

用法
    python -m alpha.lens3.paper record     记录最新数据日的候选
    python -m alpha.lens3.paper settle     结算已到期的记录
    python -m alpha.lens3.paper report     汇总当前的样本外表现
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime

import numpy as np
import pandas as pd

from . import dwcore
from . import sample
from . import stats as st

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER = os.path.join(HERE, "paper")
PICKS = os.path.join(PAPER, "picks.csv")
SETTLED = os.path.join(PAPER, "settled.csv")
H = 20                      # 持有期，与规则一致

PICK_COLS = ["recorded_at", "data_day", "rule", "code", "underlying",
             "side", "strike", "S", "vwap", "dte", "gap", "gap_rank",
             "d_bs", "iv", "iv_skew", "rv20", "regime"]
SETTLE_COLS = ["data_day", "code", "exit_day", "entries", "exit_px",
               "ret", "settled_at"]


def _ensure():
    os.makedirs(PAPER, exist_ok=True)


def _read(path: str, cols: list) -> pd.DataFrame:
    if not os.path.exists(path):
        return pd.DataFrame(columns=cols)
    d = pd.read_csv(path, dtype={"code": str})
    for c in cols:
        if c not in d.columns:
            d[c] = np.nan
    return d[cols]


def _full():
    """完整日期范围的面板（不要求前向收益完整），返回 (DataFrame, 日期列表)。

    重构说明（2026-12-07）
    ---------------------
    这里原来自建一套面板逻辑（dwcore.prepare + attach_skew），和
    sample.panel() 是**两条独立路径**，列和过滤都可能分叉。

    现在已经统一到 sample.panel(need_forward=False)：
        · 保留最后 h 天（记录要用最新数据日，结算要用完整日历）
        · ret 为 NaN（这些日子还没有前向收益）
        · with_raw=True 带上发行商成交价/量，结算时算真实出场价要用

    仍返回日期**列表**（不是字典），因为调用方按 dates[-1] / set(dates) /
    enumerate(dates) 用；字典是给 st.evaluate 的，两者需求不同。
    """
    d, cal = sample.panel(h=H, need_forward=False, with_fin=False,
                          with_raw=True)
    return d, sorted(cal)


# ---------------------------------------------------------------- 记录

def record(rule: str = "put_v5", day=None) -> int:
    """把某个数据日的候选写入 picks.csv。幂等：同一天同一规则只记一次。"""
    _ensure()
    old = _read(PICKS, PICK_COLS)

    d, dates = _full()
    if day is None:
        day = dates[-1]
    day = pd.Timestamp(day)
    if day not in set(dates):
        print(f"  {day.date()} 不是数据日（面板里没有）")
        return 0

    if len(old) and (pd.to_datetime(old.data_day) == day).any():
        n = int((pd.to_datetime(old.data_day) == day).sum())
        print(f"  {day.date()} 已记录 {n} 条，跳过（幂等）")
        return 0

    sub = d[d.date == day].copy()
    sub["gap_rank"] = sample.gap_rank(sub)   # 在完整当日横截面上排名
    s = sample.select(sub, rule)
    if not len(s):
        reg = (str(sub.regime.iloc[0]) if "regime" in sub.columns
               and sub.regime.notna().any() else "")
        excl = sample.RULES.get(rule, {}).get("exclude_regimes", ())
        if reg and reg in excl:
            print(f"  {day.date()} 区制【{reg}】：规则 {rule} 定义本区制不交易，"
                  f"不记录候选（纸面跟踪只记可执行规则）")
        else:
            print(f"  {day.date()} 无候选")
        return 0

    # 区制（可选，失败不阻断）
    try:
        from . import regime_monitor as rm
        sw = rm.vol_series(rm.warrant_universe(), "warrant")
        lo, hi = sw.quantile(1 / 3), sw.quantile(2 / 3)
        s = s.assign(regime=rm.stable_regime(sw, lo, hi).get(day, ""))
    except Exception:                            # noqa: BLE001
        s = s.assign(regime="")

    s = s.assign(
        recorded_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        data_day=day.strftime("%Y-%m-%d"),
        rule=rule,
        side=np.where(s.call, "call", "put"),
    )
    out = s[PICK_COLS].copy()
    out["code"] = out.code.astype(str)
    pd.concat([old, out], ignore_index=True).to_csv(
        PICKS, index=False, encoding="utf-8-sig")
    print(f"  {day.date()} 记录 {len(out)} 条候选（规则 {rule}）")
    return len(out)


# ---------------------------------------------------------------- 结算

def settle() -> int:
    """对已到期的记录回填真实收益。幂等：同一条只结算一次。"""
    _ensure()
    picks = _read(PICKS, PICK_COLS)
    done = _read(SETTLED, SETTLE_COLS)
    if not len(picks):
        print("  还没有记录，先跑 record")
        return 0

    done_keys = set(zip(done.data_day.astype(str), done.code.astype(str)))
    todo = picks[~picks.apply(
        lambda r: (str(r.data_day), str(r.code)) in done_keys, axis=1)]
    if not len(todo):
        print("  全部已结算")
        return 0

    # 结算用原始面板 + build_forward：需要完整日历与真实出场价
    raw, dates = _full()
    fwd = dwcore.build_forward(raw, H, keep_index=False, require_full=True)
    fpx = dict(zip(zip(fwd.code.astype(str), fwd.date),
                   zip(fwd.vwap_fwd, fwd.di)))
    pos = {x: i for i, x in enumerate(dates)}
    last = len(dates) - 1

    rows, n_wait, n_gone = [], 0, 0
    for _, r in todo.iterrows():
        day = pd.Timestamp(r.data_day)
        code = str(r.code)
        di = pos.get(day)
        if di is None:
            n_gone += 1
            continue
        if di + H > last:
            n_wait += 1                     # 还没满 20 个交易日
            continue
        got = fpx.get((code, day))
        if got is None or pd.isna(got[0]):
            n_gone += 1                     # 窗口内无成交，无法结算
            continue
        exit_px, exit_di = got
        rows.append({
            "data_day": r.data_day, "code": code,
            "exit_day": pd.Timestamp(dates[int(exit_di)]).strftime("%Y-%m-%d"),
            "entries": di, "exit_px": exit_px,
            "ret": exit_px / r.vwap - 1,
            "settled_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })

    if rows:
        out = pd.DataFrame(rows)[SETTLE_COLS]
        pd.concat([done, out], ignore_index=True).to_csv(
            SETTLED, index=False, encoding="utf-8-sig")
        print(f"  结算 {len(out)} 条")
    else:
        print("  本次没有可结算的记录")
    if n_wait:
        print(f"  还有 {n_wait} 条未满 {H} 个交易日，等下次")
    if n_gone:
        print(f"  还有 {n_gone} 条无法结算（窗口内无成交或日期不在面板）")
    return len(rows)


# ---------------------------------------------------------------- 报告

def report() -> dict:
    """汇总样本外表现。用与回测完全相同的 stats.evaluate。"""
    _ensure()
    picks = _read(PICKS, PICK_COLS)
    done = _read(SETTLED, SETTLE_COLS)
    print("=" * 84)
    print("纸面跟踪 · 样本外表现")
    print("=" * 84)
    if not len(picks):
        print("  还没有记录。先跑：python -m alpha.lens3.paper record")
        return {}
    print(f"  已记录候选 {len(picks):,} 条，覆盖 "
          f"{picks.data_day.nunique()} 个数据日")
    if not len(done):
        print("  尚无结算记录（需要等 20 个交易日）")
        return {}

    m = done.merge(picks[["data_day", "code", "rule", "underlying",
                          "side"]],
                   on=["data_day", "code"], how="left")
    for rule in sorted(m.rule.dropna().unique()):
        sub = m[m.rule == rule].rename(columns={"data_day": "date"})
        if not len(sub):
            continue
        ev = st.evaluate(sub, cal=None, h=H, boot=800)
        if not ev:
            continue
        print()
        print(f"  【{rule}】{len(sub)} 条已结算")
        print(f"    R={ev['R']:.2f} [{ev['lo']:.2f},{ev['hi']:.2f}]  "
              f"门槛 {ev['pstar']:.1f}%  平均 {ev['mret']:+.1f}%  "
              f"方向对 {ev['hit']:.1f}%")
        print(f"    天数 {ev['days']}   标的 {sub.underlying.nunique()}")
    print()
    print("  注意：样本外记录刚起步，任何数字都还在极小样本阶段。")
    return {}


def health() -> bool:
    """港交所可达性检查。

    2026-12-07 修正：此前这里探测的是 `dwcore.BASE + "DW202612.zip"` ——
    既用了**旧的 URL 形态**（`DW2026MM.zip`），又把月份**写死**成 202612。
    港交所现在的下载链接是 `NN.zip`（`12.zip`、`11.zip`…），旧形态返回 403
    （IIS 对目录内不存在的文件返回 403 而非 404），于是这个检查报告「被阻塞」，
    后来所有文档都跟着写了「DWRC 已 403，无法更新」。

    实际 `dwcore.ensure_zip()` 一直用的是正确形态 `{month:02d}.zip`，
    从来没有下载失败过；本地 12.zip 与远端字节数完全一致。

    教训：**健康检查必须检查真正在用的那条路径**，不能凭印象另写一个。
    检查器的假阳性比没有检查器更糟 —— 它会让人相信一个不存在的故障。
    """
    import urllib.error
    import urllib.request
    from datetime import datetime

    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
    month = datetime.now().month
    print("=" * 84)
    print("港交所可达性")
    print("=" * 84)
    # 与 ensure_zip 用完全相同的 URL 构造，避免检查器与实际逻辑分叉
    checks = [
        ("主页", "https://www.hkex.com.hk/"),
        ("DW 下载页", f"{dwcore.BASE}dnfile.asp"),
        (f"DW {month:02d}.zip", f"{dwcore.BASE}{month:02d}.zip"),
    ]
    ok_all = True
    for name, url in checks:
        try:
            r = urllib.request.urlopen(
                urllib.request.Request(
                    url, headers={"User-Agent": ua,
                                  "Referer": f"{dwcore.BASE}dnfile.asp"}),
                timeout=20)
            size = r.headers.get("Content-Length") or "?"
            print(f"  {name:12s} {r.status}  {size} 字节")
        except urllib.error.HTTPError as e:
            hint = "   ← 403 通常是文件不存在（IIS 行为），先核对 URL 形态" \
                if e.code == 403 else ""
            print(f"  {name:12s} HTTP {e.code}{hint}")
            ok_all = False
        except Exception as e:                       # noqa: BLE001
            print(f"  {name:12s} {type(e).__name__}")
            ok_all = False
    if not ok_all:
        print("\n  下载失败时：先用 dnfile.asp 确认当前的链接形态，")
        print("  不要假设「被封」—— 2026-12-06 就曾把 URL 变更误判成封禁。")
        print("  兜底：用本地已有归档，或改用付费历史数据。")
    return ok_all


def main():
    ap = argparse.ArgumentParser(prog="paper", description="纸面跟踪")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("record", help="记录最新数据日的候选")
    p.add_argument("--rule", default="put_v5")
    p.add_argument("--day", default=None)
    p.set_defaults(func=lambda a: record(a.rule, a.day))

    p = sub.add_parser("settle", help="结算已到期的记录")
    p.set_defaults(func=lambda a: settle())

    p = sub.add_parser("report", help="汇总样本外表现")
    p.set_defaults(func=lambda a: report())

    p = sub.add_parser("health", help="港交所可达性检查")
    p.set_defaults(func=lambda a: health())

    p = sub.add_parser("all", help="健康检查 + 记录 + 结算 + 报告")
    p.set_defaults(func=lambda a: (health(), record("put_v5"),
                                   settle(), report()))

    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
