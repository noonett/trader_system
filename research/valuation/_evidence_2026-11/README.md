# 证据存档 · 2026-11

这里只保留**结论所依赖的原始数据**，不保留旧代码。

旧代码（`research/valuation/alpha/` 与 `research/valuation/lens/`，共 431 个未跟踪文件）
已于 2026-12-05 删除，原因见下。

---

## 为什么删

旧代码把 **L3（方向判断）包装成 L2（领域指标）** 输出。
典型例子：`rr_rank.py` 用 L2 的情景收益，输出「高盈亏比机会」——
「机会」是判断，不是指标。

新架构 `lens3/` 已完整替代取数与计算，且强制分层。
保留旧代码只会让两套口径并存，增加误用风险。

**代码已删，结论由下列数据支撑。**

---

## 文件

| 文件 | 内容 | 支撑的结论 |
|---|---|---|
| `backtest_multi.csv` | A 股 4 期滚动回测 IC | 期望回报模型 IC 均值 −0.022、正值占比 50% |
| `factor_zoo.csv` | 5 个基础因子的 4 期 IC | 因子全部符号翻转，无一四期同号 |
| `regime.csv` | 143 个月风格价差序列 | 价差自相关近零，状态变量 t 值均 < 1.96 |
| `alpha_all.csv` | A 股全市场 3047 只的 E[R] 排序 | 回测样本来源 |
| `hk_percentile.csv` | 45 只港股 PB/PE 历史分位 | 分位数据（已并入 lens3/out/l2.csv） |
| `warrant_validation.csv` | 63 只权证 11-16/11-17 → 12-05 的实际收益 | 华虹认沽中位 −5.0%；新能源车认沽中位 +85.1% |

---

## 三条核心结论（数据可复核）

**① 方向判断没有 edge**

- 期望回报模型：IC −0.022，正值占比 50%
- 五个因子：全部符号翻转
- 风格价差：自相关近零，无法预测

**② L2 指标解释不了权证收益**

- 保本门槛 vs 实际收益：相关 **0.007**
- 有效杠杆 vs 实际收益：相关 **−0.303**

**③ 同一套选证方法，方向对赚 85%，方向错亏 5%**

差异不在选证，在方向。

---

## 相关文档（飞书）

- 多期回测：https://www.feishu.cn/docx/QLy7dUYtpojDcdxGrGscaOzRnae
- 因子动物园：https://www.feishu.cn/docx/G9f6dPDrfoXLKkxLDovctF1Pnhg
- 结项报告：https://www.feishu.cn/docx/RnFTdcYX7opzMgx5s2GcSZQ6n0c
- 港股最终版：https://www.feishu.cn/docx/MwLMdNmZlob9E8xesBRcugWTnnd
