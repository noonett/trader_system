# 仓库结构重设计方案

**日期**：2026-12-06
**范围**：`D:\project_x` 全仓
**原则**：先归位，再重组内部。每一步可独立回滚。

---

## 一、现状（实测）

| 路径 | 文件数 | 体积 | 性质 | 问题 |
|---|---|---|---|---|
| `research/` | 9,433 | **3,030 MB** | 调研交付 | 混入了一个 3 GB 的工具 |
| `research/valuation/lens3/` | 9,162 | 2,902 MB | **工具** | 放错位置 |
| `webui/` | 517 | 60 MB | UI | `.pw-bc/` 59.6 MB 未忽略 |
| `_sec/` | 8 | 22 MB | SEC 财报 HTML | 未声明、未跟踪 |
| `graphify-out/` | 143 | 4.8 MB | 代码图产物 | 未声明、未跟踪 |
| `tmp_cat_analysis/` | 7 | 1.1 MB | 临时实验 | 未声明、未跟踪、是垃圾 |
| `tools/` | 36 | 1.0 MB | 工具 | 正常 |
| `traders/` | 41 | 0.5 MB | 交易员数据 | 正常 |
| `knowledge/` | 13 | 0.2 MB | 知识库 | 正常 |
| `scripts/` | 8 | 0.1 MB | 共享脚本 | 归属模糊（σ 用的） |
| `sigma/` | 9 | 0.0 MB | 模板 | 正常 |
| `atas-plugin/` | 3 | 0.0 MB | ATAS 桥接 | 正常 |

**另发现：`Makefile` 第 45 行 `LENS_DIR ?= research/valuation/lens` —— 这个目录不存在，只有 `lens3`。陈旧路径。**

---

## 二、三个结构性错误

### ① 工具被放进了研究目录

`research/` 按定义是「Plan/Design 调研与设计交付」。
`lens3` 是**每日定时运行的工具**（数据管道 + 筛选器）。

它是 12-05 从「港股估值研究」长出来的，长出工具形态后没搬。
后果：`research/` 从几 MB 变成 3 GB。

### ② 两个引擎不成体系

`AGENTS.md` 定义了两个引擎：

- **σ 引擎**：管住自己（决策链、仓位、止损、日志、复盘）
- **α 引擎**：看懂市场（环境识别、资金流向、基本面筛选、技术时机、每日简报）

但代码层面：
- σ 的实现散在 `sigma/templates/` + `scripts/`（两处，无统属）
- α 的实现整个埋在 `research/valuation/lens3/`

**架构在文档里是清晰的，在目录里是碎的。**

### ③ 临时/生成物没有归宿

`_sec/`（22 MB）、`graphify-out/`（4.8 MB）、`tmp_cat_analysis/`（1.1 MB）都在根目录，未声明、未忽略、无人管。

---

## 三、目标结构

```
project_x/
├── AGENTS.md                      项目上下文
├── README.md                      仓库导航（新建）
├── Makefile                       σ 批处理入口
│
├── sigma/                         ── σ 引擎：管住自己
│   ├── templates/                     盘前/决策链/周月复盘模板
│   └── scripts/                       违规扫描、周报月报、KPI、对账、对账通知
│
├── alpha/                         ── α 引擎：看懂市场（新建）
│   └── lens3/                         港股权证/估值分析工具
│       ├── (19 个 .py)
│       ├── out/                       数据缓存 + 规则文档 + 周报
│       ├── _explore/                  历史验证脚本
│       └── _deprecated/               已废弃模块
│
├── tools/                         独立工具
│   ├── sigma-relay/
│   └── dsh-alpha-dashboard/
│
├── traders/                       交易员数据
├── knowledge/                     知识库
├── webui/                         WebUI Agent
├── atas-plugin/                   ATAS 桥接
│
├── research/                      ── 调研交付（只放文档/论文/原始数据）
│   ├── foundations/                   foundation_2026.md 等宪法级文档
│   ├── reviews/                       pr_*_review_*.md（从顶层归拢）
│   ├── analysis/                      分析输出与图表
│   ├── data/                          CFTC/COMEX 原始数据
│   ├── papers/                        学术 PDF
│   └── notes/
│
└── attic/                         ── 归档与临时（gitignore）
    ├── _sec/                          SEC 财报原文
    ├── graphify-out/                  代码图产物
    └── tmp_cat_analysis/              临时实验
```

**与 AGENTS.md 的对齐**：`sigma/` 和 `alpha/` 成为平级，直接对应两个引擎。这是这次重构的核心价值——**让目录讲出架构**。

---

## 四、数据策略

`alpha/lens3/out/` 下的数据分三类：

| 类别 | 内容 | 体积 | 处理 |
|---|---|---|---|
| **可重新下载** | hkex_dw zip、kline_cache、fin_hist | 870 MB | 保留在库（你已决定） |
| **可重算** | 15 个 pkl | 1,993 MB | 已 gitignore，不入库 |
| **必须入库** | rules_v*.md、coverage.md、周报 | < 0.1 MB | 入库 |

**`.git` 现在 286 MB，其中 221.5 MB 是日线 CSV。按你的决定保留。**

---

## 五、执行计划（三阶段，每阶段独立可回滚）

### 阶段 1：清理（零风险，不动代码）

| 动作 | 影响 |
|---|---|
| 建 `attic/`，移入 `_sec/`、`graphify-out/`、`tmp_cat_analysis/` | 根目录立刻清爽 |
| `.gitignore` 加 `attic/`、`webui/.pw-bc/` | 少 87 MB 干扰 |
| `research/` 顶层 10+ 个 `pr_*_review_*.md` → `research/reviews/` | 顶层不再散乱 |

**验证**：`git status` 无异常，无代码引用受影响。

### 阶段 2：归位（改路径）

| 动作 | 需要同步改 |
|---|---|
| `research/valuation/lens3` → `alpha/lens3` | 定时任务的 `cd` 路径、`dwcore` 内无绝对路径（用 `__file__`）、文档里的引用 |
| `scripts/` → `sigma/scripts/` | `Makefile` 全部 6 处引用 |
| `research/` 顶层宪法文档 → `research/foundations/` | 文档间相对链接 |
| 修 `Makefile` 的 `LENS_DIR` 陈旧路径 | — |

**关键：lens3 整体迁移，不拆 `src/data/docs`。** 内部结构不动，零代码改动，只改位置。

### 阶段 3：验证与文档

| 动作 |
|---|
| 跑 `python -m alpha.lens3.screen --daily`（包名会变） |
| 跑 `verify_v5`、`regime_monitor`、`coverage` |
| 改定时任务的 `cd` 路径与模块名 |
| 重写 `AGENTS.md` 的目录段 |
| 新建 `README.md` 作仓库导航 |

---

## 六、风险与对策

| 风险 | 对策 |
|---|---|
| 包名 `lens3` → `alpha.lens3`，所有 `python -m lens3.x` 失效 | 提供兼容：`alpha/lens3/__init__.py` + 顶层 `lens3` 软链接或 shim |
| 定时任务路径失效 | 阶段 2 完成后立即 `schedule_edit` |
| `dwcore.OUT` 依赖 `__file__` 相对定位 | 整体迁移不影响；若拆 src/data 则需改 |
| 9,000 文件 rename 让 diff 噪音大 | 单独一个 commit，commit message 注明「纯路径变更，无内容改动」 |

**兼容方案（推荐）**：`alpha/lens3` 迁完后，在仓库根加一个 `lens3.py` shim：
```python
# 兼容旧调用：python -m lens3.xxx
import sys, importlib
sys.modules['lens3'] = importlib.import_module('alpha.lens3')
```
这样旧的 `python -m lens3.screen` 还能跑。

---

## 七、不做什么

| 不做 | 理由 |
|---|---|
| 拆 `lens3/src` `lens3/data` `lens3/docs` | 需要改 `dwcore.OUT` 的定义，属于代码改动，等架构稳定再说 |
| 把 227 MB 数据 un-track | 你已决定保留 |
| 删 `_sec/` 的 22 MB SEC 原文 | 可能有引用价值，只移不删 |
| 删 `tmp_cat_analysis/` | 不是我的文件，移入 `attic/` 而非删除 |
| 动 `webui/` 内部 | 独立子系统，只加 gitignore |

---

## 八、执行后的效果

| 指标 | 现在 | 之后 |
|---|---|---|
| 根目录条目 | 11 个目录 + 文件 | 9 个目录（sigma/alpha/tools/traders/knowledge/webui/atas-plugin/research/attic） |
| `research/` 体积 | 3,030 MB | **约 130 MB** |
| 架构可见性 | 两个引擎埋在目录里 | `sigma/` 与 `alpha/` 平级，一眼看出 |
| 未声明目录 | 3 个 | 0 |

---

**本文只做设计，未执行任何改动。等你确认后再动手。**
