"""σ 路径解析 — 多交易员目录结构支持

所有脚本 import 此模块获取路径。支持 --trader 参数（默认 "default"）。
对应 research/designs/design_webui_multitrader_2026.md §五。

注意
----
2026-12-06 的重构把 `scripts/` 挪进了 `sigma/scripts/`，
原先 `Path(__file__).parent.parent` 正好是仓库根，挪完就变成了 `sigma/`，
于是交易员目录被算成 `sigma/traders/default` —— 全部脚本直接崩。

所以这里不再数 parent，而是往上找仓库根标记（`.git` 或 `AGENTS.md`）。
这样以后再挪目录也不会静默算错。
"""

import os
from pathlib import Path

# 仓库根标记：任意一个存在即可
_MARKERS = (".git", "AGENTS.md", "Makefile")


def _find_repo_root(start: Path) -> Path:
    """从 start 往上找仓库根。找不到就退回上两级并给出提示。"""
    for p in [start, *start.parents]:
        if any((p / m).exists() for m in _MARKERS):
            return p
    # 兜底：不让调用方拿到错误路径却不自知
    raise RuntimeError(
        f"找不到仓库根（向上查找 {'/'.join(_MARKERS)} 均失败），起点 {start}")


WORKSPACE = _find_repo_root(Path(__file__).resolve().parent)


def get_trader_root(trader_id=None):
    if trader_id is None:
        trader_id = os.environ.get("SIGMA_TRADER", "default")
    root = WORKSPACE / "traders" / trader_id
    if not root.exists():
        raise FileNotFoundError(f"交易员目录不存在: {root}")
    return root


def get_paths(trader_id=None):
    root = get_trader_root(trader_id)
    return {
        "root": root,
        "daily": root / "daily",
        "trades": root / "trades",
        "reviews": root / "reviews",
        "weekly": root / "reviews" / "weekly",
        "monthly": root / "reviews" / "monthly",
        "violations": root / "reviews" / "violations",
        "alerts": root / "reviews" / "alerts",
        "reconcile": root / "reviews" / "reconcile",
        "profile": root / "profile",
        "config": root / "config.yaml",
    }


def get_shared_paths():
    return {
        "templates": WORKSPACE / "sigma" / "templates",
        "knowledge": WORKSPACE / "knowledge",
        # 重构后脚本自己就在 sigma/scripts/
        "scripts": WORKSPACE / "sigma" / "scripts",
    }
