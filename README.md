# 交易员训练系统 · 仓库导航

> 项目上下文与元规则见 [AGENTS.md](AGENTS.md)。本文只讲「东西在哪」。

---

## 顶层结构

```
project_x/
├── AGENTS.md            项目上下文（Agent / Cursor 入口）
├── README.md            本文件：仓库导航
├── Makefile             σ 引擎批处理入口
│
├── sigma/               σ 引擎：管住自己
│   ├── templates/           盘前 / 决策链 / 周月复盘模板
│   └── scripts/             违规扫描、周报月报、KPI、对账、企业微信通知
│
├── alpha/               α 引擎：看懂市场
│   └── lens3/               港股权证与估值的定价偏离分析
│       ├── *.py                 代码
│       ├── docs/                规则、简报、覆盖率审计（入库）
│       ├── _explore/            历史验证脚本
│       └── _deprecated/         已废弃模块
│
├── tools/               独立工具
│   ├── sigma-relay/         ATAS 成交 → trade draft 的本地中继
│   └── dsh-alpha-dashboard/ α 看板
│
├── traders/             交易员数据（按 trader_id 隔离）
├── knowledge/           知识库（glossary / risk_rules / meta-rule）
├── webui/               WebUI Agent 应用
├── atas-plugin/         ATAS C# 桥接指标
│
├── research/            调研交付（只放文档、论文、原始数据）
│   ├── foundations/         宪法级：Plan 宪法、调研桥梁、总设计
│   ├── designs/             子系统设计（webui / agent 治理 / ATAS / 通知）
│   ├── reviews/             PR review 评论
│   ├── plans/               重构计划
│   ├── prompts/             review prompt 模板
│   ├── analysis/            分析输出与图表
│   ├── data/                CFTC / COMEX 等原始数据
│   ├── papers/              学术 PDF
│   └── notes/               笔记
│
├── data/                数据缓存与中间产物（gitignore，不入库，可重建）
│   └── lens3/               港交所档案、日线、财务、面板 pkl
│
└── attic/               归档与临时（gitignore，不入库）
```

---

## 两条主线

### σ 引擎（管住自己）

```bash
make weekly-report          # 周末：AI 周读报告 + 违规扫描
make monthly-calibration    # 月末：AI 月校准报告 + KPI alert
make violations-scan        # 单独跑违规扫描
make notify MSG="..."       # 推一条到企业微信
```

产物在 `traders/<trader_id>/`。模板在 `sigma/templates/`，脚本在 `sigma/scripts/`。

### α 引擎（看懂市场）

```bash
make alpha-daily            # 港股权证每日候选
make alpha-verify           # 重跑六项验证
make alpha-coverage         # 重跑覆盖率漏斗
make alpha-paper            # 纸面跟踪：记录候选 + 结算 + 样本外报告
```

或直接调用：

```bash
python -m alpha.lens3.screen --daily
python -m alpha.lens3.screen 00700 put
python -m alpha.lens3.studies layers
```

详见 [alpha/lens3/README.md](alpha/lens3/README.md)。

---

## 2026-12-06 重构做了什么

| 变化 | 原因 |
|---|---|
| `research/valuation/lens3` → **`alpha/lens3`** | 它是每日运行的工具，不是研究；`research/` 因此从 3 GB 降到约 130 MB |
| `scripts/` → **`sigma/scripts/`** | 这些脚本都是 σ 引擎的，应归入 `sigma/` |
| `research/` 顶层 20+ 个散文件 → 分类成 8 个子目录 | 顶层不再散乱 |
| `_sec/` `graphify-out/` `tmp_cat_analysis/` → **`attic/`** | 三个未声明的临时目录归位并 gitignore |
| `Makefile` 删除 12 个 `lens-*` 死目标 | 它们指向 `research/valuation/lens/`，该目录和那些脚本都不存在 |
| 新增 `lens3/` 兼容层 | 旧的 `python -m lens3.xxx` 仍可用，不需要改外部调用 |
| `alpha/lens3/out/` 拆成 **`alpha/lens3/docs/`**（入库）+ **`data/lens3/`**（不入库） | 代码与数据分离，仓库里只留约 250 个真实文件 |

重构前设计见 [research/plans/refactor_plan_2026-12-06.md](research/plans/refactor_plan_2026-12-06.md)。

---

## 命名约定

| 前缀 | 含义 |
|---|---|
| `sigma/` | σ 引擎实现 |
| `alpha/` | α 引擎实现 |
| `tools/` | 不属于任何引擎的独立工具 |
| `research/foundations/` | 宪法级文档，改动要慎重 |
| `research/designs/` | 子系统设计 |
| `research/plans/` | 一次性计划，执行完可归档到 `attic/` |
| `attic/` | 归档与临时，不进 git |

---

## 已知遗留

| 项 | 说明 |
|---|---|
| 数据全部在 `<repo>/data/lens3/`（gitignore） | 2026-12-06 重构时从 `alpha/lens3/out/` 拆出。代码与文档入库，数据不入库。 |
| `data/lens3/` 里有 531 MB 重复 pkl | `panel_v2.pkl`（349 MB）与 `panel_core.pkl` 同源；`uv_v2.pkl`（182 MB）与 `uv_core.pkl` 内容完全相同。可删，未删。 |
| `webui/.pw-bc/` 59.6 MB | Playwright 浏览器缓存，已 gitignore |
