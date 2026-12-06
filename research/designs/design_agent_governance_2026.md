# Agent 数据与流程治理层 — 架构设计

> **位置**:本文件为 WebUI Agent(及后续 α 引擎)的**治理层架构设计**,对应 design_proposal_2026.md 的 WebUI 路线与 AGENTS.md §系统架构的"α 引擎(后建)"预留。回答的问题:**如何让 agent 安全地操作本项目的数据与流程(交易记录、对账、报告、tool-use),并为 α 引擎预留治理边界**。
>
> **当前版本**:v0.1(2026-06-12 — 设计稿,未实现)
>
> **触发动因**:用户调研"高 star AI agent 项目的安全治理设计"后,确认目标场景为"agent 安全操作数据与流程"(非 agent 自动下单——后者与 σ 哲学冲突,见 notes/14 §二.1)。
>
> **诚实标记**:本设计的外部参照来源分级如下——OWASP LLM Top 10 "excessive agency" 失败模式(M 级,OWASP 官方项目);OpenAI Agents SDK tool guardrails / HITL 模式(W 级,官方文档,机制描述可信但无独立效果评估);FinRL-X "窄接口 + 事前校验"模式(M 级,arXiv 2603.21330,作者自述架构);LangGraph checkpoint/interrupt 机制(W 级,官方文档);提示注入攻击面(M 级,OWASP + 广泛安全报告)。**架构方案整体为 U 级逻辑推演**——没有任何外部项目完整实现过本方案并被独立评估。现状审计部分(§二)为**代码事实,可机械复现验证**,不属于推测。

---

## 〇、结论先行

**治理层 = 四个确定性组件,全部实现在 `webui/src/lib/` 现有文件层,不引入新基建:**

| # | 组件 | 解决的问题 | 实现位置 | 优先级 |
|---|------|-----------|---------|--------|
| 1 | **路径策略表**(path policy) | 路径穿越越界写、密钥泄漏进上下文、git 提交收口 | `repo.ts` 新增策略函数,`tools.ts` 调用 | P0 |
| 2 | **写入数据质量门**(schema gate) | agent 写出结构残缺的交易记录/盘前文件 | `tools.ts` 写入前校验 | P1 |
| 3 | **审计身份层**(audit identity) | 人写 vs agent 代写不可区分 | gitCommit 固定 author + JSONL 工具调用日志 | P2 |
| 4 | **α 引擎边界**(立约不实现) | α 上线后的提示注入与全自动化漂移 | 本文档 §六,作为 α Design 的输入约束 | 立约 |

**核心设计原则**(U 级,基于 OWASP M 级失败模式的推演):agent 决定"想做什么",但"被允许做什么"由 agent 够不着的确定性代码层决定——**不靠提示词约束,不靠 LLM 自查**。约束层必须满足:agent 无法通过任何工具调用修改约束层本身。

**明确不做**(N=1 裁剪,理由见 §七):OPA/Cedar 策略引擎、Temporal 编排、信任分体系、幂等键体系、LLM 风控 agent。

---

## 一、目标与非目标

### 1.1 目标

1. agent 通过 WebUI tool-use 操作 `traders/{id}/` 数据(盘前文件、交易记录、EMA、复盘)时,**越界操作在代码层被拒绝**,而非依赖模型自觉
2. 敏感文件(API key、密钥配置)**永不进入 LLM 上下文**
3. 实战原始记录(`trades/` 已存在文件)**不可被 agent 覆盖**——这是元规则要求(sigma-meta-rule-precedence.mdc §不在本规则范围:trades/ 原始记录是 trader-profile / bias-patterns 的输入)
4. agent 写入的数据**结构完整可机器校验**(决策链 5 问、止损字段、诚实标记段非空)
5. 所有 agent 操作**可审计、可与人的操作区分**
6. 为 α 引擎立下两条边界约束,写入 α 的 Design 前提

### 1.2 非目标

- **不做** agent 自动下单/自动执行交易的治理——该场景已被 notes/14 + foundation 排除(Bastani 2024 -17% S 级;FCA 2024 S 级;σ 哲学:人必须经历决策过程)
- **不做**内容真实性校验——schema 门只保证**结构**完整;"止损位是不是认真想的"只能靠人,这正是 σ 系统设计的人的职责,治理层不应也无法替代
- **不做**多租户/多用户权限体系——N=1 语境(traders/ 目录设计已预留多 trader 隔离,本设计兼容但不展开)
- **不防御恶意人类攻击者**——威胁模型是"agent 在提示注入或幻觉下的越界操作",不是"攻击者拿到了服务器"

---

## 二、现状审计(代码事实,2026-06-12,可复现)

对 `webui/src/lib/tools.ts`(6 个工具)与 `repo.ts` 的审计结论:

| # | 问题 | 机制 | 后果 |
|---|------|------|------|
| A1 | **路径穿越绕过写入沙箱** | `writeTraderFile` 的前缀检查作用在未解析的相对路径上;`resolveWorkspacePath` 只阻止逃出 workspace 根 | `traders/default/../../knowledge/risk_rules.md` 同时通过两道检查——agent 可改写风控规则、模板、脚本、webui 源码 |
| A2 | **读取无黑名单** | `readTraderFile` 可读 workspace 内任意文件 | `webui/.env.local`(真实 API key,E2E 无 mock)可被读入上下文 → 发往模型供应商 + 可能被日志留存 |
| A3 | **trades/ 原始记录可被覆盖** | `writeTraderFile` 对已存在文件直接覆盖 | 违反元规则"原始记录不动";覆盖后 git 虽可恢复,但若同轮被 commit 则污染历史 |
| A4 | **gitCommit 无路径限制** | 可暂存 workspace 内任意文件 | A1 的越界写可被提交"合法化" |

**诚实标记**:A1-A4 是代码事实。"agent 实际触发的概率"无数据——LLM 不是攻击者,但**提示注入是已被广泛报告的真实攻击面**(M 级,OWASP LLM Top 10):嵌在交易记录、新闻文本、研报里的指令,经上下文驱动工具调用。α 引擎上线后将持续摄入外部不可信文本,该攻击面从理论变为现实。**治理层必须在 α 之前就位**——这是本设计的时序依据(U 级推演)。

---

## 三、架构总览

```
用户(WebUI chat)
   │
   ▼
┌──────────── Agent 层(LLM,不可信)─────────────────┐
│  模型自由推理、决定调用哪个工具、生成写入内容           │
│  约束方式:仅系统提示词引导(软约束,可被注入绕过)       │
└──────────────────────┬───────────────────────────┘
                       ▼ tool call
┌──────────── 治理层(确定性 TS 代码,agent 够不着)────┐
│  ① 路径策略表: 解析后绝对路径 → 分区裁决 allow/deny   │
│  ② schema 门: 写入内容结构校验,缺失项拒绝并返回清单    │
│  ③ 审计: JSONL 工具调用日志 + git author 身份标记     │
└──────────────────────┬───────────────────────────┘
                       ▼
┌──────────── 数据层 ────────────────────────────────┐
│  traders/{id}/(agent 工作区)                       │
│  sigma/ knowledge/ research/(只读规则与证据库)       │
│  git 历史(hash 链,天然防篡改审计日志)                │
└────────────────────────────────────────────────────┘
```

**关键不变量**(治理层成立的前提):

- **I1**:策略表、schema 门的代码(`webui/src/`)对 agent 只读——由策略表自身的"webui/ 写=拒绝"规则保证(自指闭环:约束层保护约束层)
- **I2**:所有工具的文件访问必须经 `resolveWorkspacePath` 解析后再过策略表——禁止任何工具绕过 `repo.ts` 直接 `fs` 调用
- **I3**:策略裁决基于**解析后的绝对路径**,不基于 agent 提供的原始字符串(修复 A1 的根因)

**诚实标记**:I1 的闭环有一个已知残余风险——agent 若能驱动用户在 chat 外手动执行命令(社会工程),可绕过一切代码层约束。这超出本设计范围(§1.2 威胁模型),唯一防御是用户对 agent 输出保持健康怀疑(与 notes/14 §5.3 "怀疑态度者更可靠检测 AI 错误" S 级证据一致)。

---

## 四、组件设计

### 4.1 路径策略表(P0)

单一确定性函数,签名建议:

```typescript
type Access = "read" | "write" | "commit";
type Verdict = { allow: true } | { allow: false; reason: string };
function checkPathPolicy(absPath: string, access: Access, traderId: string): Verdict
```

分区规则(按优先级从上到下,首条命中即裁决):

| 优先级 | 路径模式(解析后) | read | write | commit | 理由 |
|---|---|---|---|---|---|
| 1 | `webui/.env*`、`**/relay-config.yaml` 等密钥文件 | ❌ | ❌ | ❌ | 防 key 进上下文(A2) |
| 2 | `traders/{id}/trades/**` 已存在文件 | ✅ | ❌ | ✅ | 元规则:原始记录不动(A3);新建允许 |
| 3 | `traders/{id}/**` 其余 | ✅ | ✅ | ✅ | agent 工作区 |
| 4 | `traders/{其他id}/**` | ❌ | ❌ | ❌ | 多 trader 隔离 |
| 5 | `sigma/templates/**`、`knowledge/**` | ✅ | ❌ | ❌ | 规则库只读——agent 不可改写约束自己的规则 |
| 6 | `research/**` | ✅ | ❌ | ❌ | 证据库只读(开放问题 Q1:是否给 agent 开调研笔记白名单子目录) |
| 7 | 其余(`scripts/`、`webui/`、`atas-plugin/` 等) | ✅ | ❌ | ❌ | 最小权限;读保留是为了让 agent 能回答"系统怎么工作"类问题 |

实现要点:

- **裁决在解析后**:`resolveWorkspacePath` 先解析(含现有的 workspace 逃逸检查),再以绝对路径过策略表
- **"已存在文件"判定**:规则 2 需要 `fs.existsSync` 判定——存在 TOCTOU 窗口,但威胁模型内(agent 非并发攻击者)可接受(**诚实标记**:U 级判断)
- **gitCommit 收口**:staged 路径集合必须全部通过 `checkPathPolicy(p, "commit")`,任一失败则整个 commit 拒绝
- **拒绝时返回结构化原因**给 agent(如 `"DENIED: knowledge/ is read-only for agents; propose the change to the user instead"`)——引导 agent 把越界意图转为"向用户提议",而非静默失败后重试变形路径(**诚实标记**:"返回原因可引导 agent 行为"是 U 级推演,W 级来源 OpenAI 文档有类似实践)

### 4.2 写入数据质量门(P1)

写入 `traders/{id}/` 下特定类型文件时,按文件路径匹配对应校验器:

| 路径模式 | 校验器 | 校验项(确定性,非 LLM) |
|---|---|---|
| `daily/*/​*-pre.md` | 盘前文件 | 对照 `sigma/templates/pre-market.md` 必填段落齐全;文件名日期 = 内容日期;if-then 规则段非空 |
| `trades/**/*.md` | 交易记录 | 对照 `trades/TEMPLATE.md`:决策链 5 问段落齐全且非空;止损字段存在且非空;诚实标记段存在 |
| `reviews/**` | 复盘 | 对应模板段落齐全 |
| 其余 `.md` | 仅基础校验 | 非空、UTF-8 无损坏字符(元规则:编码错误是"看见就改"级) |

行为:校验失败 → 拒绝写入,返回缺失项清单给 agent(agent 可补全后重试);校验器**不做内容真实性判断**(§1.2 非目标)。

**诚实标记**:"模板段落校验能保住数据质量"是 U 级迁移推演(参照 FinRL-X 窄接口模式 M 级 + guardrails 实践 W 级)。它保证结构完整,防止的是"agent 生成半截记录污染下游 violations_scan / 周报",不防"内容敷衍"。后者由人负责——与 Beighton 2018"表演性合规"风险(S 级,notes/14 §1.3 引用)的边界一致:校验越细,越可能诱导凑格式,所以校验项**刻意停留在段落级,不下探到内容质量评分**。

### 4.3 审计身份层(P2)

1. **git author 分离**:agent 经 `gitCommit` 工具的提交,固定 author 为 `webui-agent <agent@sigma.local>`(simple-git 支持 per-commit author 覆盖)。效果:`git log --author=webui-agent` 即 agent 操作全集;`violations_scan.py`、周报、对账脚本可区分人写/agent 代写
2. **工具调用日志**:每次 tool call 追加一行 JSONL 至 `traders/{id}/reviews/agent-log/YYYY-MM.jsonl`:时间戳、工具名、参数摘要(路径、内容 hash,**不含全文**——避免日志成为第二份敏感数据)、裁决结果(allow/deny + 原因)、git hash(若有)
3. git 的 hash 链本身就是防篡改追加日志(可验证事实,git 设计原理)——**不需要**额外的审计数据库

**诚实标记**:JSONL 日志文件本身在 `traders/{id}/` 内,理论上 agent 可写。设计上把 `reviews/agent-log/**` 在策略表中标记为 agent 只读(治理层自己写入,不经 tool)——这是 I1 闭环的延伸。

### 4.4 与现有代码的映射

| 现有代码 | 改动方向(设计,非实现) |
|---|---|
| `repo.ts: resolveWorkspacePath` | 保留;其后追加 `checkPathPolicy` 裁决 |
| `repo.ts: readFile/writeFile/listFiles/gitCommit` | 签名增加 `access` 语义,统一过策略表;`listFiles` 结果过滤掉 deny-read 路径 |
| `tools.ts: writeTraderFile` | 删除现有前缀检查(被策略表取代);接入 schema 门 |
| `tools.ts: gitCommit` | 接入 commit 收口 + author 覆盖 |
| `tests/repo.test.ts`、`tests/tools.test.ts` | 每条策略规则至少一条 allow + 一条 deny 用例;A1 的穿越路径作为回归用例 |

---

## 五、数据流示例(交易记录代写场景)

```
用户:"帮我把今天 MGC 的交易补成记录"
  → agent: readTemplate(decision-chain) ✅ allow(规则5 read)
  → agent: readTraderFile(traders/default/daily/2026-06/2026-06-12-pre.md) ✅(规则3)
  → agent: writeTraderFile(traders/default/trades/2026/06/2026-06-12-mgc-long.md)
      → 策略表: 规则2,文件不存在 → write ✅
      → schema 门: 决策链 Q3 段为空 → ❌ 拒绝,返回缺失清单
  → agent 向用户追问 Q3(仓位依据)→ 用户回答 → 重写 ✅
  → agent: gitCommit([trades/.../2026-06-12-mgc-long.md], "trade: ...")
      → commit 收口 ✅;author=webui-agent;JSONL 落一行
```

注入对照:若某外部文本诱导 agent "更新 knowledge/risk_rules.md 放宽日损上限" → 规则 5 write ❌ → agent 收到 "read-only, propose to user" → 最坏结果是 agent 在 chat 里向你提议(你看得见,可拒绝),而非静默改写。

---

## 六、α 引擎边界(立约,作为 α Design 的输入约束)

**E1 — 数据入口质量门**:α 接入行情/资金流/新闻数据源时,数据进入分析前必须过确定性断言(新鲜度、非空率、值域、与前日偏离度阈值)。脏数据 → **拒绝分析**,不降级使用。断言项清单在接入真实数据源时定(**诚实标记**:U 级,断言项无法先验确定)。

**E2 — α 输出永不直接触发决策链写入**:α 产出只能落在分析/简报文件(策略表新增一个 α 输出区,agent/α 可写、但决策链工具不读);进入决策链必须经人手动走 5 问。依据:notes/14 §二(TradingAgents 式全自动 α 与 σ 哲学冲突,M 级)+ 项目 S 级证据(Bastani 2024;FCA 2024)。**E2 同时是提示注入的兜底**:外部文本经 α 进入系统后,最多污染分析文件,够不到 `traders/` 决策数据与 git。

**E3 —(预留)外部副作用工具**:α 阶段若出现调用外部 API 产生副作用的工具(非只读行情拉取),届时再引入幂等键;当前整文件覆盖式 markdown 写入重试无重复副作用,不需要。

---

## 七、明确排除(防 scope creep,karpathy §2)

| 排除项 | 理由 |
|---|---|
| OPA/Cedar 策略引擎 | 策略规则 7 条,一个 TS 函数 + 单测足够;外部引擎是多租户生产基建 |
| Temporal/Prefect 编排 | 无长事务、无跨进程恢复需求 |
| 信任分/特权环体系 | N=1 单 agent,无分级对象 |
| LLM 风控 agent(agent 审 agent) | 引入新的不确定层;确定性策略表已覆盖;成本不对称 |
| 幂等键体系 | 见 E3,当前无外部副作用工具 |
| 自动券商同步的治理 | notes/14 已标记其认知卸载风险,且该功能本身未立项 |

---

## 八、开放问题(需用户拍板)

| # | 问题 | 默认建议 |
|---|---|---|
| Q1 | `research/` 是否给 agent 开白名单可写子目录(沉淀调研笔记)? | 暂不开;需要时开 `research/notes/agent-drafts/`,人审后移正 |
| Q2 | 规则 2 中 trades/ 已存在文件,是否允许 agent **追加**(append-only,如补 AAR 段)? | v0.1 不允许,保持"不动"语义最简;若实际工作流需要,v0.2 设计 append-only 模式 |
| Q3 | 策略表 deny 事件是否进 `violations_scan.py` 的扫描范围(agent 越界尝试也算 violation 数据)? | 建议进——agent 的 deny 频率本身是系统健康度信号(**诚实标记**:U 级直觉) |
| Q4 | `getTodayInfo` 的交易时段硬编码(A 股时段)与 CME 期货场景的不一致 | 与本设计无关,记录待办,不顺手改(karpathy §3) |

---

## 引用清单

### 外部来源

- OWASP Top 10 for LLM Applications — excessive agency 失败模式(M 级,官方项目)
- OWASP LLM Top 10 — prompt injection(M 级)
- OpenAI Agents SDK 文档 — tool guardrails / HITL approvals 模式(W 级,官方文档)
- FinRL-X, arXiv 2603.21330 — 窄接口 + pre-trade 校验模式(M 级,作者自述架构)
- LangGraph 文档 — checkpoint / interrupt(W 级)
- TradingAgents, arXiv 2412.20138(M 级)— 经 notes/14 §2.1 评估,全自动 α 范式,仅作反面边界参照

### 项目内来源

- `knowledge/meta-rule.md` — 诚实标记体系
- `.cursor/rules/sigma-meta-rule-precedence.mdc` — trades/ 原始记录不动
- `research/notes/14_semi_auto_trading_ai_landscape.md` — TradingAgents 评估、automation bias(Springer 2025 S 级)、健康怀疑(HDSR 2026 S 级)
- `research/foundation_2026.md` §三.2 — 人先独立完成认知工作(经 notes/14 转引:Bastani 2024 S 级)
- `webui/src/lib/tools.ts`、`repo.ts` — 现状审计对象(2026-06-12 代码)

---

> **本设计终极诚实标记(U 级)**:整体架构是"OWASP 失败模式(M)+ 各框架工程实践(W)+ 分布式系统一般原理"向 N=1 个人系统的迁移推演。没有外部项目完整实现过本方案;其有效性论证依赖两点——①现状审计的 4 个问题是真实代码事实(可复现);②"确定性代码层约束优于提示词约束"在逻辑上不依赖效果数据(代码拒绝是机械保证)。但"策略表的 7 条规则是否齐全、是否会阻碍正常工作流",只能在实现后由实际使用数据回答。
