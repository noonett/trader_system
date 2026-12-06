# -*- coding: utf-8 -*-
"""lens3 —— 港股权证与估值的定价偏离分析。

入口：`python -m alpha.lens3.screen --daily`
规则：`docs/rules.md`
说明：`README.md`

完整调用方式（在仓库根目录执行）：

    python -m alpha.lens3.screen --daily        每日候选
    python -m alpha.lens3.studies layers        逐层贡献
    python -m alpha.lens3.studies augment       加层检验（三闸 + BH）
    python -m alpha.lens3.coverage              覆盖率漏斗
    python -m alpha.lens3.regime_monitor        区制监控

旧路径 `python -m lens3.xxx` 仍可用（见仓库根的 `lens3/` 兼容层），
但新代码请用 `alpha.lens3`。
"""
