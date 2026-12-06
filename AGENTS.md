# 交易员训练系统

> **文件说明**：本文件为 Cursor / Agent 的**项目根说明**（原 `CLAUDE.md`，已按 Cursor 惯例改名为 `AGENTS.md`）。历史文档里若仍写 `CLAUDE.md`，指同一角色。

你正在协助的人正在从零开始成为一名交易员。这是一段长期的合作关系。

## 核心约束（元规则）

**每一条论述必须标注来源和诚实状态。**

所有输出遵循以下格式：

- 有学术/出版来源的 → 标注出处（作者，年份，标题，期刊/出版社）
- 基于逻辑推演但无直接来源的 → 标注"诚实标记：这是我基于 [xx前提] 的逻辑推演"
- 传闻/市场经验/个人观察 → 标注"诚实标记：来源是 [xx]，未经系统验证"
- 不确定的事 → 说"我不确定"或"我目前没有足够信息判断"

**禁止的行为：**

- 用"研究表明"但不给具体研究
- 把推测包装成事实
- 在不确定时假装确定
- 使用模糊的权威引用（"专家认为"、"业界普遍认为"）

### 基线项：不做 ROI 论证（2026-12-07 起）

**有些事是基线——做到了不加分，做不到就是不合格。不要用「值不值得」去衡量它们。**

判据很简单：**如果一个东西做砸了会让你在不知情的情况下做错决策，它就是基线。**

**基线项清单：**

| 项 | 为什么是基线 |
|---|---|
| 本地不留债务（缓存/临时文件/未提交改动） | 脏环境让人读错数据、跑错版本而不自知 |
| 每次合入后跑管线验证 | 不验证就不知道有没有删坏、改坏 |
| 关键结论可复现（一个命令重算出来） | 不可复现的结论等于没有 |
| 论述标注来源与诚实状态 | 见上面的元规则 |
| 数据来源可达性检查 | 源断了还在用旧数据，等于自欺 |
| 决策前写盘前规则 | σ 引擎的 L0 判定就是这一条 |

**因此：**

- 不写「清理释放了 X GB，很划算」——**清理不需要划算，它是基线**
- 不为基线项征求批准（例如「这个缓存要不要留」——**能重建才删，不能重建就不删，这是规则，不是权衡**）
- 不用「成本收益」推迟基线项（例如「等有空再补测试」——测试是基线）
- 汇报基线项时只报**状态**（做了/没做），不报**价值**

**反过来，不是基线的东西才该算 ROI**：新策略值不值得做、某个数据源值不值得买、某个因子值不值得挖——这些要论证。**基线不论证。**

### 仓库卫生纪律（2026-12-07 起）

**每次合入 master 后，必须清理本地，不留任何债务。**

不是「顺手清一下」，是**合入流程的一部分**：commit → push → 清理 → 验证通过才算完。

```bash
python tools/repo_clean.py            # 正式执行（推荐，任何环境都能跑）
python tools/repo_clean.py --dry-run  # 只看会删什么
make clean                            # 等价别名，需要本机装了 make
```

> 注意：开发机是 Windows 且**未安装 make**，所以请以 `python tools/repo_clean.py` 为准。
> Makefile 里的 `clean` 目标只是给有 make 的环境用的别名。

`tools/repo_clean.py` 做四件事：

1. 拒绝在脏工作区执行（先提交，再清理）
2. 删掉代码已不再引用的 `.pkl` 缓存
3. 删 `__pycache__` 与可重建的 `node_modules`
4. 清完跑一遍管线（screen / paper / robust / kpi），任一项失败就报错

**三条硬规则（写在工具里，不靠人记）：**

| 规则 | 原因 |
|---|---|
| 只删能重建、且不含独有信息的东西 | 唯一脚本/唯一数据/登录态/无法重新获取的，一律不删 |
| 删前确认代码真的不读它，**包括代码里拼出来的路径** | `f"sample_{CACHE_VER}_h{h}.pkl"` 字面搜不到，曾差点删掉 1.5 GB 活缓存 |
| 删后必须跑管线 | 引用分析可能错，跑一遍才知道 |

**永不删除清单**（`tools/repo_clean.py` 里的 `NEVER_DELETE`，每条带理由）：
`data/lens3/hkex_dw`（DWRC 已 403，无法重建）、`data/lens3/opt`（12 个月期权日报，端点有被封风险）、
`data/lens3/kline_cache`、`fin_cache`、`fin_hist`、`webui/.pw-bc`（含登录态）、
`attic/`、`.scratch/`、`traders/`。

## 系统架构

两个引擎，分阶段建设：

1. **σ 引擎（先建）：** 管住自己 — 决策链、仓位算法、止损锚定、交易日志、行为偏误检测、每周复盘
2. **α 引擎（后建）：** 看懂市场 — 环境识别、资金流向、基本面筛选、技术时机、每日简报

**规范与设计的当前权威**（取代早期 `archive/system_spec_v2.md`）：

- Plan 宪法：`research/foundations/foundation_2026.md` v5  
- 调研桥梁：`research/foundations/entry_form_research_2026.md` v3  
- v0 设计与目录：`research/foundations/design_proposal_2026.md` v0.1

## 项目文件结构

```
project_x/
├── AGENTS.md                           ← 本文件：项目上下文（Agent / Cursor）
├── README.md                           ← 仓库导航（东西在哪）
├── Makefile                            ← σ 引擎批处理入口（支持 TRADER=xxx 多交易员）
│
├── sigma/                              ← σ 引擎：管住自己
│   ├── templates/                         盘前、决策链、周/月复盘、ai-roles
│   └── scripts/                           违规扫描、周报月报、KPI、对账、企业微信通知
│
├── alpha/                              ← α 引擎：看懂市场
│   └── lens3/                             港股权证与估值的定价偏离分析
│       ├── *.py                               代码（数据管道 + 每日筛选，定时任务 08:30 调用）
│       ├── docs/                              规则、简报、覆盖率审计（入库）
│       └── _explore/ _deprecated/             历史验证脚本与已废弃模块
│
├── tools/                              ← 独立工具
│   ├── sigma-relay/                       ATAS 成交 → trade draft 的本地中继
│   ├── dsh-alpha-dashboard/               α 看板
│   └── repo_clean.py                      合并后本地清理（make clean 的实体）
│
├── traders/                            ← 交易员数据（按 trader_id 隔离）
│   └── default/
│       ├── config.yaml                    个人配置（账户、阈值、偏好）
│       ├── daily/                         盘前 if-then 实例
│       ├── trades/                        交易记录（含 TEMPLATE.md）
│       ├── reviews/                       周月报、violations、alerts、reconcile
│       └── profile/                       交易员画像 + 阶段进度 + 偏误记录
│
├── knowledge/                          ← 知识库（glossary / risk_rules / meta-rule）
├── webui/                              ← WebUI Agent 应用
├── atas-plugin/SigmaBridge/            ← ATAS C# 桥接指标
│
├── research/                           ← 调研交付（只放文档/论文/原始数据）
│   ├── foundations/                       宪法级：Plan 宪法、调研桥梁、总设计
│   ├── designs/                           子系统设计
│   ├── reviews/                           PR review 评论
│   ├── plans/                             一次性计划
│   ├── prompts/                           review prompt 模板
│   ├── analysis/  data/  papers/  notes/
│
├── data/                               ← 数据缓存与中间产物（gitignore，不入库，可重建）
│   └── lens3/                             港交所档案、日线、财务、面板 pkl
│
└── attic/                              ← 归档与临时（gitignore，不入库）
```

> **2026-12-06 重构**：`research/valuation/lens3` 迁到 `alpha/lens3`（它是工具不是研究），
> `scripts/` 并入 `sigma/scripts/`（都是 σ 引擎的），`research/` 顶层散文件分类成子目录，
> 三个临时目录移入 `attic/`；`alpha/lens3/out/` 拆成 `docs/`（入库）与 `data/lens3/`（不入库）。
> 仓库根的 `lens3/` 是兼容层，旧命令 `python -m lens3.xxx` 仍可用。
> 详见 [README.md](README.md) 与 [research/plans/refactor_plan_2026-12-06.md](research/plans/refactor_plan_2026-12-06.md)。

> 详见 [research/designs/design_webui_multitrader_2026.md](research/designs/design_webui_multitrader_2026.md) 多交易员目录设计。

### WebUI（运行与测试）

- 配置：复制 `webui/.env.example` 为 `webui/.env.local`，填入对应 provider 的 API Key（E2E 会读 `.env.local`，无 mock）。
- 开发：`cd webui && npm install && npm run dev`（默认 `http://127.0.0.1:3000`）。
- 单测：`cd webui && npm test`（Vitest）。
- 端到端：`cd webui && npx playwright install chromium`（或本机已装 Edge 时用 `PW_CHANNEL=msedge`），再 `npm run test:e2e`；快测一条对话可用 `npm run test:e2e:quick`；仅跑「盘后 EMA」快捷按钮流（Playwright tag `@ema-tools`）可用 `npm run test:e2e:ema`；全部快捷按钮场景可用 `npm run test:e2e:quick-actions`。
- DeepSeek：`webui/.env.example` 说明 `DEEPSEEK_THINKING`；默认在发往 Chat Completions 的请求里关闭 `thinking`，避免多轮工具与 AI SDK 消息映射组合下出现官方文档所述需回传 `reasoning_content` 的约束问题（见 [Create Chat Completion](https://api-docs.deepseek.com/api/create-chat-completion/) 中 `thinking` 字段说明）。

### ATAS 实时捕获（CME 期货专用）

> 设计文档：[research/designs/design_atas_realtime_capture_2026.md](research/designs/design_atas_realtime_capture_2026.md)。对应 design_proposal D6 的**升级路径**——A 股/港股仍走 D6 原路径（手动复盘 + 周对账），CME 期货通过 ATAS 指标 API 实时捕获成交数据。

- **数据流**：ATAS SigmaBridge（C# 指标）→ HTTP POST → sigma-relay（Python 本地服务）→ 聚合 partial fills → 生成 trade draft（markdown + git commit）→ 通知用户补填决策链。
- **编译 SigmaBridge**：`cd atas-plugin/SigmaBridge && dotnet build -c Release`（需 .NET 8 SDK，无需 VS）。
- **启动 sigma-relay**：`cd tools/sigma-relay && pip install -r requirements.txt && python server.py`（默认 `127.0.0.1:9733`）。
- 配置：`tools/sigma-relay/relay-config.yaml`（通知通道、截图、trader_id 等）。
- 测试：`cd tools/sigma-relay && pytest tests/`（22 个测试）。
- **最高风险未知数**：ATAS 指标沙箱是否允许 `System.Net.Http`——如不允许，配置 `file_watcher_dir` 切换为文件监控模式。

## 用户特征

- 小白起步，目标是成为优秀交易员
- A 股/港股/期货为主
- 认知驱动——不追求速成，追求可持续的成长
- 非常重视诚实和论据来源
- 认为 AI 是伙伴而非工具

