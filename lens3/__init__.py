# -*- coding: utf-8 -*-
"""兼容层：把 `lens3` 重定向到 `alpha/lens3/`。

存在的理由：
    2026-12-06 仓库重构把 `research/valuation/lens3` 迁到了 `alpha/lens3`。
    但外部调用（定时任务、历史文档、我给的命令）里到处是 `python -m lens3.xxx`。
    与其逐个改，不如留一个只做路径重定向的空包。

怎么工作：
    把本包的 `__path__` 指向 `alpha/lens3`，于是
    `import lens3.screen` 实际加载 `alpha/lens3/screen.py`，
    而 `dwcore` 内基于 `__file__` 算出的 `OUT` 仍然正确指向
    `alpha/lens3/out/`。

什么时候该删：
    等所有调用点都改成 `alpha.lens3.xxx` 之后。
    届时删掉本目录即可，不需要改任何业务代码。
"""
import os

_here = os.path.dirname(os.path.abspath(__file__))
_target = os.path.join(os.path.dirname(_here), "alpha", "lens3")

if not os.path.isdir(_target):
    raise ImportError(
        f"兼容层找不到目标 {_target}；"
        f"如果 lens3 又被移动了，改 lens3/__init__.py 的 _target"
    )

__path__ = [_target]
