#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合并后本地清理 —— 每次合入 master 后跑一次，不留债务。

这是基线，不是 ROI 项
--------------------
本地清理不需要论证「值不值得」。它和刷牙一样：做到了不加分，
做不到就会在不知情的情况下用错数据、跑错版本。

所以本工具的输出先报**状态**（有债/无债），字节数只作细节。
不写「释放了 X GB 很划算」——那会把基线问题变成投资问题。

为什么需要它
------------
2026-12 一次清理里，`data/lens3` 躺着 31 个 .pkl 共 5.1 GB，
其中 22 个（1.7 GB）只被 `_deprecated/` 和 `_explore/` 里的历史脚本引用，
活代码早就不读了。它们不是一天堆出来的，是每次改口径忘了删。

靠人记住「合完顺手清一下」是不会发生的。所以做成一条命令 + 一条纪律。

判定原则（写死在这里，不每次凭感觉）
------------------------------------
  ① 只删能一条命令重建、且不含任何独有信息的东西
  ② 含唯一脚本 / 唯一数据 / 登录态 / 或已无法重新获取的，一律不删
  ③ 删之前必须确认代码真的不读它 —— 包括**代码里拼出来的路径**
  ④ 删之后必须跑一遍管线，确认没删坏

第 ③ 条是踩过的坑：
    sample.py 里写的是 f"sample_{CACHE_VER}_h{h}.pkl"，
    字面搜 "sample_v2_h20.pkl" 搜不到，差点把 1.3 GB 的活缓存当孤儿删掉。

第 ①② 条意味着**没有权衡余地**：
    「能重建才删、不能重建就不删」是规则，不需要征求批准。
    数据端点一旦被封（如 DWRC 403），那份数据就从「可重建」变成「不可重建」，
    判定随之改变，也不需要重新讨论。

用法
    python tools/repo_clean.py            # 执行清理
    python tools/repo_clean.py --dry-run  # 只报告，不动手
    python tools/repo_clean.py --no-verify  # 跳过清理后的管线验证
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------- 永不删除
# 每一条都要写清理由，否则下次没人敢动或乱动
NEVER_DELETE = {
    "data/lens3/hkex_dw": "港交所窝轮月度 zip —— DWRC 已 403，删了无法重建",
    "data/lens3/opt": "12 个月期权日报 —— 能重下，但 stat 端点有被封风险，视同不可重建",
    "data/lens3/kline_cache": "日线缓存 —— 能重抓（12 分钟），但删了下次跑要等",
    "data/lens3/fin_cache": "财务缓存 —— 能重抓（akshare）",
    "data/lens3/fin_hist": "财务历史 —— 能重抓",
    "webui/.pw-bc": "Playwright 持久化 profile —— 含 Barchart 登录态",
    "attic": "归档目录 —— 设计上就是留东西的地方",
    ".scratch": "临时脚本 —— 可能含唯一脚本，按目录清需人工判断",
    "traders": "交易员数据 —— 交易记录与复盘，永久保存",
}

# 明确可删（可再生 / 无独有信息）
SAFE_REMOVE = [
    "webui/node_modules",          # npm install
    "tools/dsh-alpha-dashboard/node_modules",
]

SKIP_WALK = (".git", "node_modules", ".pw-bc", "attic", ".scratch")
SRC_EXT = (".py", ".sh", ".mjs", ".js", ".md", ".yaml", ".yml", ".toml")

HIT = "\033[31m" if sys.stdout.isatty() else ""
OK = "\033[32m" if sys.stdout.isatty() else ""
OFF = "\033[0m" if sys.stdout.isatty() else ""


def mb(x: float) -> str:
    return f"{x / 1048576:,.1f} MB"


def du(p: str) -> tuple[int, int]:
    if not os.path.exists(p):
        return 0, 0
    if os.path.isfile(p):
        return 1, os.path.getsize(p)
    n = t = 0
    for r, _, fs in os.walk(p):
        for f in fs:
            fp = os.path.join(r, f)
            try:
                t += os.path.getsize(fp)
                n += 1
            except OSError:
                pass
    return n, t


def git_clean() -> bool:
    r = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return not r.stdout.strip()


def source_text() -> dict:
    """收集所有源码文本，用于判断某个缓存是否还被读。"""
    blobs = {}
    for base in ("alpha", "lens3", "sigma", "tools", "webui", "research/analysis"):
        d = os.path.join(ROOT, base)
        if not os.path.isdir(d):
            continue
        for r, _, fs in os.walk(d):
            if any(s in r for s in SKIP_WALK):
                continue
            for f in fs:
                if not f.endswith(SRC_EXT):
                    continue
                p = os.path.join(r, f)
                try:
                    blobs[p] = open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    pass
    return blobs


def pkl_status(blobs: dict) -> tuple[list, list]:
    """返回 (活的, 死的) pkl 文件名列表。

    活 = 活代码里出现（排除 _deprecated/_explore/superseded），
         同时支持字面文件名与「代码里拼路径」两种写法。
    """
    pkdir = os.path.join(ROOT, "data", "lens3")
    if not os.path.isdir(pkdir):
        return [], []
    dead_dirs = ("_deprecated", "_explore", "superseded")
    pkls = sorted(f for f in os.listdir(pkdir) if f.endswith(".pkl"))
    live, dead = [], []
    for pk in pkls:
        stem = pk[:-4]
        base = re.split(r"_v\d|_h\d", stem)[0]     # sample_v2_h20 -> sample
        found_live = False
        for path, text in blobs.items():
            if any(s in path for s in dead_dirs):
                continue
            literal = pk in text
            # 拼路径写法：f"{base}_{VAR}_h{H}.pkl" 之类
            constructed = (len(base) >= 5 and f"{base}_" in text
                           and ".pkl" in text)
            if literal or constructed:
                found_live = True
                break
        (live if found_live else dead).append(pk)
    return live, dead


def main() -> int:
    ap = argparse.ArgumentParser(prog="repo_clean")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-verify", action="store_true")
    a = ap.parse_args()

    print("=" * 78)
    print("合并后本地清理" + ("（演练，不动手）" if a.dry_run else ""))
    print("=" * 78)

    if not git_clean():
        print(f"{HIT}✗ 工作区不干净 —— 先提交或回滚，再清理{OFF}")
        subprocess.run(["git", "status", "--short"], cwd=ROOT)
        return 1
    print(f"  {OK}✓ 工作区干净{OFF}")

    blobs = source_text()
    live, dead = pkl_status(blobs)
    pkdir = os.path.join(ROOT, "data", "lens3")

    print()
    print("① 未引用的缓存（可删）")
    print("-" * 78)
    freed = 0
    if not dead:
        print("  无")
    for pk in dead:
        p = os.path.join(pkdir, pk)
        sz = os.path.getsize(p)
        freed += sz
        print(f"  {mb(sz):>12s}  {pk}")
        if not a.dry_run:
            os.remove(p)
    print(f"  活缓存保留：{len(live)} 个，{mb(sum(os.path.getsize(os.path.join(pkdir, x)) for x in live))}")

    print()
    print("② __pycache__")
    print("-" * 78)
    n = t = 0
    for r, _, fs in os.walk(ROOT):
        if any(s in r for s in SKIP_WALK):
            continue
        if os.path.basename(r) == "__pycache__":
            for f in fs:
                try:
                    t += os.path.getsize(os.path.join(r, f))
                    n += 1
                except OSError:
                    pass
            if not a.dry_run:
                shutil.rmtree(r, ignore_errors=True)
    print(f"  {n} 个 .pyc，{mb(t)}")
    freed += t

    print()
    print("③ 可重建的依赖目录")
    print("-" * 78)
    for rel in SAFE_REMOVE:
        p = os.path.join(ROOT, rel)
        if not os.path.isdir(p):
            continue
        _, sz = du(p)
        print(f"  {mb(sz):>12s}  {rel}  （重装可恢复）")
        freed += sz
        if not a.dry_run:
            shutil.rmtree(p, ignore_errors=True)

    print()
    print("④ 明确保留")
    print("-" * 78)
    for rel, why in NEVER_DELETE.items():
        p = os.path.join(ROOT, rel)
        if not os.path.isdir(p):
            continue
        n2, sz = du(p)
        print(f"  {mb(sz):>12s}  {rel:28s} {n2:>6,} 个")
        print(f"  {'':>12s}  → {why}")

    print()
    print("=" * 78)
    # 先报状态，不报「价值」。清理是基线，不是投资。
    if a.dry_run:
        print(f"演练：将清理 {mb(freed)}")
    else:
        print(f"{OK}✓ 本地无债务{OFF}"
              + (f"（本轮清掉 {mb(freed)} 可重建内容）" if freed > 1048576 else ""))
    print("=" * 78)

    if a.dry_run or a.no_verify:
        return 0

    print()
    print("⑤ 清理后管线验证")
    print("-" * 78)
    checks = [
        ("screen", ["python", "-m", "alpha.lens3.screen", "--daily"]),
        ("paper", ["python", "-m", "alpha.lens3.paper", "report"]),
        ("robust", ["python", "-m", "alpha.lens3.robust"]),
        ("kpi", ["python", "sigma/scripts/kpi_alert.py"]),
    ]
    bad = []
    for name, cmd in checks:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True)
        ok = r.returncode == 0
        print(f"  {'✓' if ok else '✗'} {name}")
        if not ok:
            bad.append(name)
    if bad:
        print(f"\n{HIT}✗ 清理后有 {len(bad)} 项失败：{bad}{OFF}")
        print("  用 git 恢复，然后检查是不是删了活缓存。")
        return 1
    print(f"\n{OK}✓ 全部通过{OFF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
