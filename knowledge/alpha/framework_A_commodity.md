# α 框架 §A — 商品期货综合分析方法论

> **定位**：α 引擎「看懂市场」的**稳定方法论层**。本文件只放**不随单次行情变化的内容**（理论锚、模块定义、输入/输出契约、诚实标记规则）。
> **不放**：任何具体周度数值、某次分析结论——那些属于 `research/analysis/<品种>_<日期>_comprehensive.md` 快照。
> **元规则**：本文件服从 [knowledge/meta-rule.md](../meta-rule.md)，不可覆盖其 S/M/W/U 约束。
> **最后更新**：2026-06-09（首次沉淀）

---

## 0. 设计原则

1. **方法论 ≠ 快照**：本框架定义"怎么算、怎么读、怎么标诚实标记"；具体数字永远写在带日期的 comprehensive 报告里。
2. **理论先行、数据驱动**：每个模块必须挂一个可追溯的学术锚，再用仓库内 S 级数据实证。
3. **诚实降级优先**：数据缺失时**明确降级并标 U**，禁止用代理数据冒充原数据得出确定结论。
4. **窗口诚实**：当前 COT 序列约 127 周（≈2.4 年），低于学术常用 5+ 年窗口，**所有百分位/ z-score 标 M 级统计辅助**，不是 S 级结论。

---

## 1. 六模块总览

| 模块 | 主题 | 理论锚（见 §3 诚实标记） | 主输入 | 主输出 |
|---|---|---|---|---|
| **§A.1** | 套保压力 | Bessembinder (1992) | COT：PM / SD 商业净空 | 套保压力强弱 → 投机者风险溢价方向 |
| **§A.2** | 投机者反向 | Wang (2001) | COT：MM 净多百分位 / OI / z-score | 投机情绪冷热 → 反向信号 |
| **§A.3** | Max Pain | Ni, Pearson, Poteshman (2005) | 期权全 strike OI | Pin 价位 + 偏离 |
| **§A.4** | IV Skew | Bollen & Whaley (2004) | 期权 IV 链 | 25Δ/10Δ Risk Reversal + 翼斜率 |
| **§A.5** | VRP | Bollerslev et al. (2009) | IV（GVZ/CVOL）− 实现波动 | 波动率风险溢价 |
| **§A.6** | 避险属性 | Baur & Lucey (2010) | 月度金价 / SPX / 利率 | 避险是否激活 + 历史分位 |

---

## 2. 各模块定义

### §A.1 套保压力（Hedging Pressure）

- **读法**：Producer/Merchant（PM）+ Swap Dealer（SD）的商业净空越深 → 投机者承担的风险越大 → 索取的风险溢价越高 → 中性偏多。
- **关键字段**：`Prod_Merc_Positions_Long/Short_All`、`Swap_Positions_Long/Short_All`、`Swap__Positions_Spread_All`。
- **百分位语义**：PM 净空百分位**越高 = 越"不空" = 套保压力越弱**（注意方向，易读反）。
- **降级**：国内品种无 CFTC 等价物时，用会员持仓排名替代（见 [instrument_playbook.md](instrument_playbook.md)），标 M。

### §A.2 投机者反向（Speculator Sentiment）

- **读法**：Managed Money（MM）净多处于历史**高位**→ 过热顶部反向看空；处于**低位**→ 冷淡底部反向看多。**但低位 ≠ 立即做多**，需配合 OI 放量确认。
- **关键字段**：`M_Money_Positions_Long/Short_All`、`Open_Interest_All`。
- **必看交叉**：MM 净多变化要和 **OI 变化**同看。MM 净多上升 + OI 大幅下降 = **空头回补**，不是趋势多头（高内聚判据，见品种 playbook）。

### §A.3 Max Pain

- **读法**：到期临近时做市商 Delta 对冲使标的趋向期权持仓总痛苦最小的行权价。
- **算法**：对每个候选 strike S，`Call损失=Σ max(S−K,0)·OI_call`、`Put损失=Σ max(K−S,0)·OI_put`，总损失最小者 = Max Pain。
- **经济意义量级（M，量级未逐页核）**：Ni et al. 报告的 Pin 聚类为**小幅、统计显著**效应（经验量级约 ±0.5%–1%，具体数字未逐页复核）；偏离过大时不应强行解读为 Pin。
- **失效条件**：合约到期后该链**立即失效**，必须切换到新主力月，否则标 U。

### §A.4 IV Skew

- **读法**：Put 端 IV 系统性高于 Call 端（负 Skew）= 机构对下行风险边际定价更高（net buying pressure）。
- **量化**：25Δ / 10Δ Risk Reversal = Put IV − Call IV；正值 = Put 贵 = 看跌偏向。再算上行/下行翼斜率。
- **失效条件**：同 §A.3，链过期即失效。

### §A.5 Variance Risk Premium（VRP）

- **读法**：VRP = 隐含波动² − 实现波动²，正值 = 市场为波动支付溢价。
- **当前能力（诚实降级 U）**：缺 GVZ 历史 + 缺近 2 年黄金日 K → **无法精确计算黄金 VRP**。当前仅用 **VIX 代理**做宏观波动环境的方向性陈述，**结论标 U**。
- **不可混用**：CME 黄金 CVOL（黄金期权 IV）与 VIX（SP500 IV）**不可直接比较**，只能各自看分位。

### §A.6 避险属性（Safe Haven）

- **读法**：Baur & Lucey 框架——黄金作为 safe haven **仅在股市极端下跌时激活**。平静期黄金与 SPX 相关性趋零，避险"未触发"。
- **量化**：滚动 36 月 **收益率相关**（非价格水平相关，避免共同趋势伪相关）；当前各资产历史分位。
- **降级**：非避险资产（如生猪）**不适用**本模块，直接标"不适用"。

---

## 3. 理论锚的诚实标记

> **诚实标记（M 级）**：以下文献的**作者 / 年份 / 期刊我有把握**，但**具体页码与公式细节未逐一亲手核对**。引用用于"方法论出处"，不构成对原文每一处论断的复核。

| 模块 | 文献 |
|---|---|
| §A.1 | Bessembinder, H. (1992). Systematic risk, hedging pressure, and risk premiums in futures markets. *Review of Financial Studies*. |
| §A.2 | Wang, C. (2001). Investor sentiment and return predictability in agricultural futures markets. *Journal of Futures Markets*. |
| §A.3 | Ni, S. X., Pearson, N. D., & Poteshman, A. M. (2005). Stock price clustering on option expiration dates. *Journal of Financial Economics*. |
| §A.4 | Bollen, N. P. B., & Whaley, R. E. (2004). Does net buying pressure affect the shape of implied volatility functions? *Journal of Finance*. |
| §A.5 | Bollerslev, T., Tauchen, G., & Zhou, H. (2009). Expected stock returns and variance risk premia. *Review of Financial Studies*.（VRP 概念锚） |
| §A.6 | Baur, D. G., & Lucey, B. M. (2010). Is gold a hedge or a safe haven? *Financial Review*. |

---

## 4. 报告输出契约

每份 `research/analysis/<品种>_<日期>_comprehensive.md` 应遵循固定骨架，便于跨期对比：

```
§0 数据基线（先列硬数据 + 来源等级）
§1 §A.1 + §A.2 — COT 持仓百分位 / z-score / 动量 / 套保压力 / 投机反向
§2 §A.3 — Max Pain（或标"无数据/已过期"）
§3 §A.4 — IV Skew（或标"无数据/已过期"）
§4 §A.5 — VRP（VIX 代理则标 U）
§5 §A.6 — 避险属性（非避险品种标"不适用"）
§6 跨指标共振检测（矛盾点 + 共识）
§7 综合结论 + 行动条件（四灯）+「我不知道的事」
§8 数据与代码可追溯（路径）
§9 诚实标记摘要（逐项 S/M/W/U）
```

### 四灯突破确认（M 级推演，非回测胜率）

判断"是否从横盘升级为趋势"的最小确认集（方向自适应）：

1. MM 周净变化超过阈值（黄金历史经验约 ±15k 手）
2. **OI 同向放量**（约 +20k 手）——**最关键**，区分真突破 vs 空头回补
3. 商业端（SD/Commercial）套保压力同向加深
4. 价格站稳关键结构位 + 新主力期权链 Pin/Skew 配合

> 灯数只用于**结构描述**，不输出胜率数字（样本不足，见 §0 窗口诚实）。

---

## 5. 关联文件

- 数据从哪来、怎么刷新 → [data_sources_sop.md](data_sources_sop.md)
- 各品种怎么套用 / 何时降级 → [instrument_playbook.md](instrument_playbook.md)
- α 知识总入口 → [INDEX.md](INDEX.md)
- 顶层 α 概念（L0–L3 四层过滤）→ [archive/system_design.md](../../archive/system_design.md)（已存档，概念参考）
