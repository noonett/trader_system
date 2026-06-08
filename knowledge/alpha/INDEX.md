# α 引擎知识子库 — 索引

> **定位**：α 引擎（"看懂市场"）的方法论沉淀入口。与 σ 引擎（"管住手"，见 [research/foundation_2026.md](../../research/foundation_2026.md)）解耦。
> **设计**：稳定方法论沉淀在本目录；**易变的单次行情快照**留在 `research/analysis/<品种>_<日期>_comprehensive.md`，两者不混。
> **元规则**：本子库服从 [../meta-rule.md](../meta-rule.md)（S/M/W/U 不可覆盖）。
> **最后更新**：2026-06-09

---

## 三层结构（高内聚低耦合）

| 层 | 文件 | 职责（单一） | 不负责 |
|---|---|---|---|
| **理论/方法论** | [framework_A_commodity.md](framework_A_commodity.md) | §A.1–§A.6 模块定义、理论锚、报告骨架、四灯确认 | 不放数值、不讲取数 |
| **数据工程** | [data_sources_sop.md](data_sources_sop.md) | 数据台账、刷新 SOP、解析脚本、已知陷阱 | 不解释"怎么读" |
| **应用适配** | [instrument_playbook.md](instrument_playbook.md) | 各品种取舍、降级、国内四维框架 | 不重述模块定义 |

> 三个文件互相只用**链接**引用，不内联大段内容——改一处不牵动其余。

---

## §A 六模块速查

| 模块 | 主题 | 理论锚 |
|---|---|---|
| §A.1 | 套保压力 | Bessembinder (1992) |
| §A.2 | 投机者反向 | Wang (2001) |
| §A.3 | Max Pain | Ni, Pearson & Poteshman (2005) |
| §A.4 | IV Skew | Bollen & Whaley (2004) |
| §A.5 | VRP | Bollerslev et al. (2009) |
| §A.6 | 避险属性 | Baur & Lucey (2010) |

详见 [framework_A_commodity.md](framework_A_commodity.md)。理论锚诚实标记（M 级，页码未逐一核对）见该文件 §3。

---

## 关联

- α 顶层概念（L0–L3 四层过滤）→ [archive/system_design.md](../../archive/system_design.md)（已存档，概念参考）
- 分析快照与脚本 → [research/analysis/README.md](../../research/analysis/README.md)
- GitHub 数据镜像清单 → [research/data/github-sources/README.md](../../research/data/github-sources/README.md)
- 知识库总索引 → [../INDEX.md](../INDEX.md)
