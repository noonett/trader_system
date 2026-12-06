# -*- coding: utf-8 -*-
"""生成今日盘前文件 —— σ 引擎唯一最高频动作的脚手架。

为什么需要这个
--------------
σ 引擎建好之后停了 7 个月。复盘原因：**最高频的动作摩擦最大**。

每天要做的第一件事（写盘前规则）此前是：手动复制
`sigma/templates/pre-market.md` → `traders/default/daily/YYYY-MM/YYYY-MM-DD-pre.md`，
再手填日期。而周报、月报这些低频动作反倒都有脚本。

人的行为就是这样：**摩擦最大的环节最先死**。所以把最高频那一步做成一条命令。

它做什么
--------
1. 从模板生成当日盘前文件（含正确路径、自动填日期）
2. **在文件顶部插入「诚实上下文」**：
   - 上次交易 / 上次盘前距今多少天
   - 当前 KPI 退化级别
   - 未确认的 alert 清单
3. 不覆盖已存在的文件（要覆盖必须显式 --force）
4. **不自动 commit** —— 盘前文件必须本人填完再提交，
   否则「有文件」会变成「有纪律」的假证据

为什么顶部要放诚实上下文
------------------------
一个停了 7 个月的人打开模板，最容易做的事是把日期一填、规则一抄，
假装自己在训练。把「你上次交易在 213 天前、当前级别 L0、
有 1 份 alert 未确认」放在最上面，就没法自欺。

用法
    python sigma/scripts/new_day.py
    python sigma/scripts/new_day.py --date 2026-12-08
    python sigma/scripts/new_day.py --force
    python sigma/scripts/new_day.py --trader default
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import WORKSPACE, get_paths  # noqa: E402

TEMPLATE = WORKSPACE / "sigma" / "templates" / "pre-market.md"


def _last_day_with(files, pattern: str = r"(\d{4}-\d{2}-\d{2})"):
    """从一批文件路径里找最近的日期。"""
    best = None
    for f in files:
        m = re.search(pattern, f.name)
        if not m:
            continue
        try:
            d = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError:
            continue
        if best is None or d > best:
            best = d
    return best


def _context(trader: str, today: date) -> str:
    """拼出「诚实上下文」段落。所有数字现场算，不写死。"""
    p = get_paths(trader)
    lines = ["## 零、开工前必须看的上下文（脚本自动填）", ""]

    # 上次盘前
    pre_files = list(p["daily"].rglob("*-pre.md")) if p["daily"].exists() else []
    last_pre = _last_day_with(pre_files)
    if last_pre:
        gap = (today - last_pre).days
        lines.append(f"- **上次写盘前**：{last_pre}（{gap} 天前）")
    else:
        lines.append("- **上次写盘前**：无记录")

    # 上次交易
    trade_files = [
        f for f in (p["trades"].rglob("*.md") if p["trades"].exists() else [])
        if not f.name.isupper() and not f.name.startswith("TEMPLATE")
    ]
    last_trade = _last_day_with(trade_files)
    if last_trade:
        gap = (today - last_trade).days
        lines.append(f"- **上次交易记录**：{last_trade}（{gap} 天前）")
    else:
        lines.append("- **上次交易记录**：无记录")

    # KPI 级别
    try:
        import kpi_alert as K

        K._init_paths(trader)
        k4 = K.compute_kpis(4)
        k8 = K.compute_kpis(8)
        k12 = K.compute_kpis(12)
        lvl, why = K.determine_level(k4, k8, k12)
        lines.append(f"- **当前 KPI 级别**：`{lvl}` — {why}")
        lines.append(f"  - 近 4 周：盘前 {K._pct(k4['pre_rate'])} / "
                     f"决策链 {K._pct(k4['chain_rate'])} / "
                     f"EMA {K._pct(k4['ema_rate'])}")
    except Exception as e:                             # noqa: BLE001
        lines.append(f"- **当前 KPI 级别**：计算失败（{type(e).__name__}: {e}）")

    # 未确认的 alert
    pending = []
    if p["alerts"].exists():
        for f in sorted(p["alerts"].glob("*.md")):
            t = f.read_text(encoding="utf-8", errors="replace")
            if "- [ ] 我已于" in t:
                pending.append(f.name)
    if pending:
        lines.append(f"- **未确认的 alert（{len(pending)} 份）**："
                     + "、".join(f"`{x}`" for x in pending))
        lines.append("  - 按设计，未确认前不应当写新的交易规则。先读、先填 acknowledge。")
    else:
        lines.append("- **未确认的 alert**：无")

    lines.append("")
    lines.append("> 上面这些不是提醒，是事实。如果上次盘前距今很久、"
                 "或 alert 没确认，先处理它，再往下填。")
    lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


def build(trader: str, day: date) -> tuple[Path, str]:
    p = get_paths(trader)
    if not TEMPLATE.exists():
        raise SystemExit(f"模板缺失: {TEMPLATE}")
    tpl = TEMPLATE.read_text(encoding="utf-8")

    # 填日期占位
    body = tpl.replace("## 今日日期：____", f"## 今日日期：{day.isoformat()}")

    # 模板里的陈旧路径一并纠正（重构后不再是 sigma/daily/）
    body = body.replace(
        "> **每个交易日 8:30–9:15 填写一份到 sigma/daily/YYYY-MM/YYYY-MM-DD-pre.md**",
        f"> **每个交易日 8:30–9:15 填写一份到 "
        f"traders/{trader}/daily/{day:%Y-%m}/{day.isoformat()}-pre.md**")

    outdir = p["daily"] / f"{day:%Y-%m}"
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / f"{day.isoformat()}-pre.md"
    return out, body


def main():
    ap = argparse.ArgumentParser(prog="new_day", description="生成当日盘前文件")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD，默认今天")
    ap.add_argument("--trader", default=None)
    ap.add_argument("--force", action="store_true", help="覆盖已存在的文件")
    a = ap.parse_args()

    trader = a.trader or "default"
    day = (datetime.strptime(a.date, "%Y-%m-%d").date()
           if a.date else date.today())

    out, body = build(trader, day)
    if out.exists() and not a.force:
        print(f"已存在，未改动：{out}")
        print("  要覆盖请加 --force（通常不该覆盖——那是你今天已经写过的证据）")
        return 0

    ctx = _context(trader, day)
    # 上下文插在标题之后、第一个 --- 之前
    parts = body.split("\n---\n", 1)
    if len(parts) == 2:
        body = parts[0] + "\n\n" + ctx + "\n---\n" + parts[1]

    out.write_text(body, encoding="utf-8")
    print("=" * 70)
    print(f"已生成：{out}")
    print("=" * 70)
    print()
    print(ctx)
    print()
    print("下一步：")
    print(f"  1. 填完 {out.name} 的 §一~§五")
    print(f"  2. git add {out.as_posix().replace(str(WORKSPACE.as_posix()) + '/', '')}")
    print(f'  3. git commit -m "pre {day.isoformat()}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
