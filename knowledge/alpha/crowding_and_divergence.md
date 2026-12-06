# α 方法论 — 拥挤、脆弱性与「媒体口径 vs 复核」背离

> **定位**：α 引擎「看懂市场」的**稳定方法论层**，与 [framework_A_commodity.md](framework_A_commodity.md)（商品 §A 模块）并列。本文件沉淀**跨品种通用**的三件事：①数据/证据硬约束 ②拥挤的可量化定义（S 级）③媒体口径与复核数据的背离扫描。
> **不放**：单次行情数值（属 `research/analysis/<品种>_<日期>` 快照）。
> **元规则**：服从 [../meta-rule.md](../meta-rule.md)，S/M/W/U 不可覆盖。
> **最后更新**：2026-06-29（首次沉淀；触发自 SK 海力士杠杆 ETF 分析）

---

## §0 硬约束（α 分析的准入条件）

> 用户 2026-06-29 立的硬约束，适用于**所有** α 分析，优先级等同 meta-rule。

1. **数据 S 级**：所有数字必须**亲自复核到一手源**（含 `as-of` 日期 + 渲染状态：live / JS / 延迟 / 缓存）。**禁止**直接采用媒体转述、搜索引擎摘要、未注明时点的二手口径作为结论依据。
2. **观点 S 级**：所有判断必须挂**可追溯的 S 级证据**；无 S 级支撑的判断标 **U** 或不输出。前瞻/推演标 **W**，不冒充事实。
3. **背离即研究对象**：把「高热/媒体口径」与「我复核的 S 级数据」逐项做差，**差额本身**进入分析（见 §3）。
4. **误导即机会**：当高热口径**缺 S 级证据**且呈系统性**误导倾向**时，由此产生的错觉→错价是 alpha 候选（理论依据见 §2、§4）。

> **失败案例（自我警示）**：SK 海力士「多空 28:1」曾被当硬事实输出，实为**两产品 AUM 代理 + 媒体口径**，复核时两次一手读数还相差 32 倍（见 `research/analysis/skhynix_levetf_2026-06-26.md`）。**违反第 1、2 条**。教训：拥挤这类结论必须先有可量化定义 + S 级数据，否则只能给方向 + 标 U。

---

## §1 拥挤的可量化定义（S 级）

「拥挤」不是形容词。本框架采用**可计算的脆弱性定义**为主锚，辅以方向性与机制性定义。

### 1.1 主定义 — Greenwood-Thesmar 脆弱性（S，已逐页核 PDF）

**Greenwood, R. & Thesmar, D. (2011), *Stock Price Fragility*, JFE 102(3):471–490.**（PDF 存 `research/papers/`，正文已核）

\[
G_{it} = W_{it}^{\top}\,\Omega_t\,W_{it}
\]

- \(W_{it}\)：资产 i 各持有者的**持仓权重向量**；\(\Omega_t\)：持有者**资金流的条件方差-协方差矩阵**。
- 原文定义：**"fragility measures the effective concentration of ownership, weighted by the volatility and correlation of the trading needs of its investors."**
- 关键性质（原文）：把收益波动率对 fragility 回归，**回归系数回收（平方的）流动性价格冲击 λ**；实证中 fragility **显著预测未来波动率**（单变量 R² ≈ 8%）。
- 直觉（原文 Eq.9）：持有者**少且集中**（低 \(K_C\)）、或其流动性冲击**高度相关**（\(\rho\to1\)）→ 脆弱性高；持有者**多且不相关**（\(\rho=0\)）→ 脆弱性趋零。
- **判据**：拥挤 = 高脆弱性 = **持仓集中 × 流动性需求相关/波动**。这是"为什么拥挤是问题"的可测答案——它制造**非基本面波动**。

### 1.2 方向性定义 — Stein 拥挤（S 引用/摘要，正文待补）

**Stein, J. (2009), *Presidential Address: Sophisticated Investors and Market Efficiency*, JF 64(4):1517–1548.**

- 摘要逐字：套利者**"cannot know how many of his peers are simultaneously entering the same trade"**（unanchored 策略的拥挤）；私人最优杠杆制造**fire-sale externality**，抬高崩盘概率。
- **判据**：同向头寸越多、彼此越不可见 → 同步平仓风险越大。

### 1.3 机制性定义 — LETF 强制再平衡（S，已核）

**Cheng & Madhavan (2009)**：杠杆/反向 ETF 每日再平衡量 \(\Delta=A(x^2-x)r\)，所有 LETF **同向、同时**交易 = 机械式拥挤流（短伽马）。

### 1.4 内生崩盘 — 杠杆→肥尾（S，已核 PDF）

**Thurner, Farmer & Geanakoplos (2012), *Leverage Causes Fat Tails and Clustered Volatility*, Quantitative Finance 12(5):695–707.**（arXiv:0908.1555 正文已核）：杠杆 + 追保 → 被迫向下抛售，**"sometimes happens to all the funds simultaneously"** → 非线性反馈 → 肥尾/波动聚集/崩盘，**内生**（信息本身 IID 正态）。

---

## §2 holdings 数据缺失时的可观测代理（降级路径）

§1.1 的 GT 脆弱性需**投资者持仓 + 资金流协方差**。对**外国个股 / 散户杠杆 ETP**（如 KRX/HK 产品）通常**拿不到**这些 → **真 fragility 数 = U**。此时用以下**可观测代理**，每个挂锚 + 标级：

| 代理 | 理论锚 | 怎么算 | 默认等级 |
|---|---|---|---|
| **方向性持仓偏斜** | Stein (2009) | 多/空 AUM 或 OI 之比 | 方向 M，幅度常 U（数据脆） |
| **注意力 / 换手** | Da-Engelberg-Gao (2011)；Barber-Odean (2008) | 成交额、换手率(成交/AUM 或 成交/份额)、搜索量；相对自身均值的倍数 | 一手成交量 = S；"=拥挤"的解读 = M |
| **价格压力溢价** | DEG (2011) 价格压力 | ETP 市价 vs NAV 的溢/折价 | 单点 M；需时序才看趋势 |
| **脆弱性症状 = 已实现波动** | Greenwood-Thesmar (2011) | 滚动已实现 σ（fragility 预测 vol） | σ 计算 = S；"σ↑=拥挤↑"=M（多因） |

> **铁律**：以上代理**≠** GT 脆弱性本身。可给**方向 + 趋势**，但**精确拥挤度无 holdings 数据时标 U**，不得包装成 S。

---

## §3 「媒体口径 vs 复核 S 级」背离扫描（可复用工作流）

1. **采两套数**：①高热口径（媒体/搜索摘要/散户热议的数字与叙事）②我复核的 S 级一手数（带 as-of + 渲染状态）。
2. **算背离**：逐项 `Δ = 高热口径 − 复核值`，并标注每个高热观点**有无 S 级证据**。
3. **定信号**：
   - 背离大 + 高热侧**无 S 级证据** + 有**过度反应/注意力/陈旧再炒**特征 → **候选反转/淡化**（fade 拥挤侧）。证据：Tetlock (2011)、DEG (2011)。
   - 背离来自**真新料**（有 S 级证据）→ 可能**延续**，不是反转。
   - 输出永远附**效应量诚实标注**（毛错价 ≠ 净利润）+ 外推等级。

> **效应量边界（必标）**：Tetlock 陈旧新闻次周反转差 **26bps**；DEG 注意力两周 **+30bps** 后年内反转。**统计稳健但经济上微薄**，扣成本后净 alpha 薄；这些证明"错价存在且反转"，**不证明稳定获利**。多用作**定位/风险过滤**（别在陈旧高热处当接盘的散户），而非高 Sharpe 独立策略。

---

## §4 已核文献台账（S = 本会话逐页核 PDF / 摘要逐字核）

| 文献 | 用途 | 等级 | 核验状态 | PDF |
|---|---|---|---|---|
| Greenwood & Thesmar (2011), *Stock Price Fragility*, JFE 102(3):471–490 | 拥挤=脆弱性 可量化定义 | **S** | 正文逐页核（公式 G=W'ΩW、R²≈8%） | `research/papers/greenwood_thesmar_2011_stock_price_fragility.pdf` |
| Thurner, Farmer & Geanakoplos (2012), QF 12(5):695–707 | 杠杆→肥尾/内生崩盘 | **S** | arXiv:0908.1555 正文逐页核 | `research/papers/thurner_farmer_geanakoplos_2012_leverage_fat_tails.pdf` |
| Tetlock (2011), *All the News That's Fit to Reprint*, RFS 24(5):1481–1512 | 陈旧信息→过度反应→反转 | **S** | 正文核（26bps 反转差、个人交易越多反转越大） | `research/papers/tetlock_2011_stale_information.pdf` |
| Da, Engelberg & Gao (2011), *In Search of Attention*, JF 66(5):1461–1499 | 注意力→价格压力→反转 | **S** | 正文核（+30bps/2wk、年内反转） | `research/papers/da_engelberg_gao_2011_in_search_of_attention.pdf` |
| Cheng & Madhavan (2009), JOIM 7(4):43–62 | LETF 再平衡=机械拥挤 | **S** | 公式 Δ=A(x²−x)r 已核（早前会话） | （SSRN 1393995） |
| Stein (2009), JF 64(4):1517–1548 | 拥挤(方向)+杠杆 fire-sale | **S 引用/摘要；正文待补** | 摘要逐字核；全文 PDF 待下 | 待存 |

**M 级（命名但本轮未拉 PDF，待核可升 S）**：Grossman & Stiglitz (1980, AER) 信息获取成本→补偿（背离扫描的理论根基）；Shleifer & Vishny (1997, JF) 套利有限→错价持续；Barber & Odean (2008, RFS) 注意力买盘；Coval & Stafford (2007, JFE) / Lou (2012, RFS) 资金流价格压力；Baker & Wurgler (2006, JF) 投资者情绪横截面。

---

## §5 关联

- 商品 §A 模块 → [framework_A_commodity.md](framework_A_commodity.md)
- 数据取数 SOP → [data_sources_sop.md](data_sources_sop.md)
- 品种适配 → [instrument_playbook.md](instrument_playbook.md)
- α 知识入口 → [INDEX.md](INDEX.md)
- 应用快照（SK 海力士杠杆 ETF）→ [research/analysis/skhynix_levetf_2026-06-26.md](../../research/analysis/skhynix_levetf_2026-06-26.md)
- 验证用论文 PDF → [research/papers/](../../research/papers/)
