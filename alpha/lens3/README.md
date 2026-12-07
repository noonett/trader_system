# lens3 —— 港股权证定价偏离分析

**复现**：所有结论都可从 `python -m alpha.lens3.xxx` 重算

---

## 文档索引

六份文档，按「先看哪个」排序：

| 文档 | 回答什么问题 |
|---|---|
| **[docs/rules.md](docs/rules.md)** | **规则是什么、每层贡献多少、哪些已证伪**（唯一规则版本）|
| [docs/robustness.md](docs/robustness.md) | **R 可信吗**——五组稳健性检验，4/5 通过，第⑤条因块数不足无法判定 |
| [docs/execution_cost.md](docs/execution_cost.md) | **扣掉真实成本还剩多少**——15% 价差下 R 仍 2.89 |
| [docs/capacity.md](docs/capacity.md) | **能吃多大资金**——稳态约 830 万港币 |
| [docs/options_data.md](docs/options_data.md) | 股票期权的数据从哪来（另一条独立通道）|
| [docs/options_gap.md](docs/options_gap.md) | 同一套规则跑在期权上——delta+gap 通用，偏斜是发行商行为 |

**一句话结论**：加区制闸门后（高波期不交易，阈值用滚动 250 日分位消除前视），
窝轮三层规则 R=4.03 [3.21, 4.92]、平均 +60.7%；两层 3.68。
**delta + gap 是通用规律**；第三层（IV 偏斜）只在窝轮有效，那是发行商定价行为。
成本吃掉 60% 里的约 1.5 个百分点（主口径），容量约 830 万。
**但高波期平均收益 −9.3%（R 下界 1.06 却仍亏）——赔率与期望背离，闸门是止损不是优化。**
第⑤条稳健性检验无法判定（非高波期的上涨块太少），
「是否依赖市场下跌」这个问题要等样本积累才能回答。

---

## 架构：一个面板入口 + 四个原语 + 一个生产入口

第一性原理重构（2026-12-06）后的结构。之前是 23 个模块、5,233 行，
同一个统计量被重写了 5 遍（`day_ret` 9 次、`boot` 8 次），
导致同一份数据算出 R = 2.38 / 2.64 / 2.85 / 3.29 四个值，且无法判断
差异是「规则变了」还是「样本变了」。

### 2026-12-07 再修一次：面板曾有四条路径

重构后还剩一个问题：**样本构建散在四处**，各自的列与过滤都不同。

| 路径 | 谁在用 | 差别 |
|---|---|---|
| `dwcore.build_panel + prepare` | 原始层 | 全字段，不筛 |
| `dwcore.load_panel()` | `screen.py` | 单日 + 财务 + 偏斜，第四条 |
| `paper._full()` | `paper.py` | 保留尾部，但**没有** ret/因子/区制 |
| `sample.panel(h)` | 研究 | 有 ret/因子，但**剔掉尾部 h 天** |

后果是真实的：`sample.panel(h=20)` 的最后一天是 **2026-11-06**，
而数据到 **2026-12-04**（差整整 20 个交易日）。拿它算「今日候选」
会得到 20 天前的候选，而 `screen.py` 又在走另一条路。

**现在只有一个入口**，用显式开关表达差异：

```python
panel(h=20, need_forward=True)    # 研究：要求前向收益完整，剔掉最后 h 天
panel(h=20, need_forward=False)   # 生产：保留全部日期，ret 为 NaN
panel(h=20, with_raw=True)        # 附发行商成交价/量（成本与容量分析用）
panel(h=20, with_fin=False)       # 不要 PIT 财务（更快）
```

**研究面板的列是生产面板的严格子集**（实测「研究独有」为空集）。

统一过程中丢过一列（`vmin`），`screen.py` 直接崩——是跑真实命令
才发现的，不是读代码能看出来的。所以改完必须跑全入口。

| 模块 | 职责 | 行数 |
|---|---|---|
| `dwcore.py` | **数据层**：港交所解析、VWAP、PIT 财务、前向收益 | 537 |
| `bs.py` | **BS 数学**：向量化 price / delta / implied_vol，全项目唯一实现 | 186 |
| `sample.py` | **样本层**：唯一面板入口（四开关）+ 规则掩码 + `PERF` | 455 |
| `stats.py` | **统计层**：`day_stats` / `summarize` / `bootstrap` / `bets` / `ic` / `strata` / BH | 265 |
| `studies.py` | **研究层**：所有研究合并成一个 CLI，含窝轮 vs 期权对照 | 401 |
| `screen.py` | **生产入口**：当日候选（走 `panel(need_forward=False)`）| 267 |
| `paper.py` | **纸面跟踪**：用真实时间积累样本外证据 | 331 |
| `robust.py` | 稳健性五检验 | 266 |
| `costs.py` | 执行成本测量与敏感性 | 138 |
| `capacity.py` | 容量分析 | 162 |
| `options.py` | 港交所股票期权每日报告：抓取与解析 | 300 |
| `options_iv.py` | 期权 IV 口径检查 | 143 |
| `harvest.py` | **采集骨架**：并发 / 重试 / 确定性失败标记 | 119 |

数据生成：`universe.py`、`klines.py`、`fin_history.py`、`fin_cache.py`
区制监控：`regime_monitor.py`　覆盖率审计：`coverage.py`

**共 19 个模块 / 4,455 行**（历史最高 23 个 / 5,233 行，且当时有大量重复实现）。

---

## 三条硬约束（写在代码注释里，也写在这里）

### ① 点估计与置信区间必须出自同一个函数

`stats.summarize` 是唯一的汇总函数，`stats.bootstrap` 只是把它重复调用。
重构前 `payoff` 用「按日平均」、`boot_ci` 用「混合所有收益」，
两个统计量不一致，出现过 `R=2.64 [2.92, 4.58]`——下界大于点估计。

### ② 面板只建一次，规则只是掩码

重构前样本构建散在四处（`load_panel` / `sweep_full.build` /
`winner_profile.build` / `horizon_test.base`），过滤顺序各不相同。

现在 `sample.panel(h)` 只做「能不能分析」的过滤，不按信号过滤；
规则是 `sample.RULES` 里的字典。所以「换一个条件」和「换一份数据」彻底分开。

### ③ 前向收益默认要求完整窗口

`dwcore.build_forward(require_full=True)` 丢弃被数据末尾截断的观测。
数据最后 H 天里窗口只有 1~H-1 天，实测这类样本中位收益 +20.9%，
完整窗口 −2.8%。混在一起会把长周期结果严重带偏。

---

## 用法

```bash
python -m alpha.lens3.screen --daily         # 当日候选
python -m alpha.lens3.screen 00700 put       # 单标的
python -m alpha.lens3.studies layers         # 逐层贡献
python -m alpha.lens3.studies horizon        # 持有期扫描（3~60 日）
python -m alpha.lens3.studies regime         # 分区制
python -m alpha.lens3.studies full           # 全量 vs 规则子集（防子集效应）
python -m alpha.lens3.studies rr             # 单张权证盈亏比与翻倍需跌
python -m alpha.lens3.studies perf           # 校验写死数字与实测一致
python -m alpha.lens3.studies strata pb      # 按任意变量分档
python -m alpha.lens3.studies augment        # 加层检验（三闸 + BH）
python -m alpha.lens3.studies winner         # 标的画像与样本外持续性
```

旧路径 `python -m lens3.xxx` 仍可用（仓库根的兼容层）。

---

## 关键数字（规范面板，H=20，已含高波期闸门）

| | R | 95% 区间 | 平均收益 | 下注 |
|---|---|---|---|---|
| 全部认沽（无 delta 限制） | 2.16 | [2.02, 2.34] | +32.7% | 475 |
| + BS\|delta\|≤0.30 | 2.46 | [2.28, 2.66] | +36.8% | 386 |
| + gap 前20% | 3.68 | [3.24, 4.17] | +55.3% | 134 |
| **+ IV偏斜<中位（=规则）** | **4.03** | **[3.21, 4.92]** | **+60.7%** | **87** |
| 认购规则 | 1.14 | [0.96, 1.36] | **−28.7%** | 252 |

**gap 层最强（+1.22），delta 与偏斜各约 +0.3。**
**认购规则平均收益为负、R 下界低于 1，不应使用。**

**历史口径对照：未剔高波期时是 1.60 / 1.79 / 2.36 / 2.56——
那个 2.56 把不能交易的日子也平均了进去。**

---

## 三条第一性原理

1. **价格只用 VWAP = 成交额 ÷ 成交量。** 港交所的 `Closing Price`
   19.25% 的观测落在当日最高最低之外。
2. **IV 自己反解。** 三个口径互不相符：成交均价反解 71.9% /
   收市价反解 92.1% / 港交所 67.95%。
3. **delta 自己算。** 港交所字段与 BS delta 相关仅 0.6245，
   绝对误差中位 0.243，71% 的观测误差 >0.10。

**重构中发现 `screen.py` 一直在用港交所 delta 预过滤（|delta| 0.15~0.85），**
**等于每天基于一个不可靠字段砍掉一半候选。已移除。**

---

## 目录

| 目录 | 内容 |
|---|---|
| `docs/` | 六份文档，见上方索引 |
| `_explore/superseded/` | 15 个被 `studies.py` 取代的研究脚本 |
| `_explore/rules_history/` | rules_v1~v5 及旧研究文档（口径已过时，仅留档） |
| `_explore/` 其他 | 更早的探索脚本与历史简报 |
| `_deprecated/` | 63 个早期废弃模块 |

**数据不在本目录**：在 `<repo>/data/lens3/`（gitignore，可用脚本重建）。
