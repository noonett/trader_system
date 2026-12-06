# _explore —— 历史探索脚本归档

**归档日期**：2026-12-06
**原因**：51 个模块里 33 个是一次性分析脚本，不属于当前规则链路。
保留全部内容以便追溯每个结论是怎么来的。

---

## 当前规则链路（在上一级目录）

| 模块 | 作用 |
|---|---|
| `dwcore.py` | 唯一数据层：VWAP、BS、IV 反解、BS delta、PIT 财务、IV 偏斜 |
| `screen.py` | 唯一应用层：全量排序 / 单标的 / 每日检查 |
| `sweep_full.py` | 64 变量全量扫描（32 变量 × 2 品种） |
| `verify_v5.py` | v5 六项验证 + 前视偏差修正 |
| `crowding.py` | 拥挤度四指标 |
| `skew.py` | 三层叠加与正交性 |
| `call_test.py` | 认购侧对称检验 |
| `add_layers.py` | 加层与过拟合检查 |
| `control_delta.py` | delta 与 gap 正交性 |
| `verify_delta.py` | delta 规则六项验证 |
| `check_delta_field.py` | 港交所 delta 字段质量 |
| `verify_bsdelta.py` | BS delta 复核 |
| `regime_monitor.py` | 波动率区制监控 |
| `universe.py` `klines.py` `fin_history.py` `fin_cache.py` | 数据生成 |

---

## 归档内容（按时期）

### v2 时期：ROE 分位路线（2026-12-06 早期）

| 文件 | 结论 |
|---|---|
| `verify_2d.py` | ROE × gap 二维交叉，得 R=1.95 |
| `verify_dir_confound.py` | 方向混淆检验：ROE 各档方向极差 1.55pp |
| `verify_stability.py` | 分月/分段/集中度 |
| `verify_expected.py` | 方向准确率 → 期望收益 |
| `audit_2d.py` | 审计：发现权重与前向方向两个问题 |
| `verify_2d_strict.py` | 标的等权 + 日历对齐重算 |
| `verify_strict_final.py` | 严格版稳定性 |
| `verify_env.py` | 环境依赖检验 |
| `roe_dir.py` `roe_side.py` `dir_value.py` | ROE 预测方向还是幅度 |

**废弃原因**：ROE 是半年频，与日频 gap 不同频；且 ROE 分位不可执行。

### v3 时期：快慢数据框架（2026-12-06 中期）

| 文件 | 结论 |
|---|---|
| `roe_what.py` | ROE 五分位的财务画像 |
| `roe_abs.py` | 绝对 ROE 阈值 |
| `roe_vs_vol.py` | ROE 不是波动率的代理（相关 −0.03） |
| `roe_freq.py` | ROE 一年只变 1~2 次 |
| `pe_test.py` | PE/PB 分档 |
| `pb_rule.py` | PB≥2.5 规则，R=1.48 |
| `fast_slow.py` | 快慢数据对比，E/P 优于 PE |
| `verify_v3.py` | PB+盈利规则六项验证，R=1.69 |
| `check_freq.py` | 财年识别：349 家（15.8%）财年不在 12 月 |
| `rebuild_check.py` | 修复财年后重算 |
| `who12.py` | 还原出规则只涉及 12 家公司、腾讯占 30% |

**废弃原因**：PB/ROE 是较弱的分层；delta 是更强的维度。

### 收益结构分析

| 文件 | 结论 |
|---|---|
| `payoff.py` | 按盈亏比 R 重排，发现独立下注仅 36-45 |
| `payoff_h.py` | 持有期 × 盈亏比 × 独立样本 |
| `payoff_cost.py` | 扣成本后的净 R |
| `payoff_wealth.py` | 财富路径自举（发现 (1+均值)^n 年化是错的） |

**保留价值**：这四份确立了「R 与保守门槛」的评估口径。

### 扫描方法演进

| 文件 | 结论 |
|---|---|
| `sweep2.py` | 第一版扫描：零假设设错，48 次检验全部「显著」 |
| `sweep3.py` | 修正后：零假设改为「高==低」，用 IC + Δ |
| `sweep_combo.py` | 逐层叠加 |

**保留价值**：记录了那个方法论错误及其修正。

### 早期（已证伪）

| 文件 | 结论 |
|---|---|
| `test_vol_persistence.py` | 波动率持续性 t=107 |
| `vol_model_v2.py` | HAR 模型样本外 R² 中位 0.049 |
| `dw2_time.py` | 持有期 × 回看窗口矩阵 |
| `regime_ic.py` | 区制下的信号强度 |

---

## 怎么用这些归档

每个脚本都是独立可运行的，依赖的数据缓存在 `../out/`：

```bash
cd research/valuation
python -m lens3._explore.who12     # 需 __init__.py（已加）
```

**注意**：这些脚本用的是各自时期的数据口径，与当前 `dwcore` 不一定一致。
读它们的结论，别直接复用它们的中间变量。

---

## 归档时的一条纪律

**归档不是删除。** 每个被推翻的结论都留有对应的验证脚本，
这样「为什么当年认为是这样、后来为什么变了」可以查。
