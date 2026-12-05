# _deprecated —— 已废弃模块归档

**归档日期**：2026-12-06
**原因**：代码 review 发现 78 个模块里至少 60 个已失效或被取代，
核心逻辑（BS 定价、VWAP、前向收益、ROE）重复 3–5 处。
归档而非删除，是为了保留推理过程的可追溯性。

---

## 一、根目录的 32 个（权证方法的演进淘汰）

### 腾讯行情时代（2026-12-05 19:09 ~ 22:54）

| 文件 | 原用途 | 废弃原因 |
|---|---|---|
| `warrants.py` | 全市场权证 EV 排序 | 用腾讯 78 字段，无历史，无法回测 |
| `warrant_rank.py` | 全市场 8,116 只权证的稳健性检验 | 同上；且 IV 用 BS 反解但缺标的现价校验 |
| `warrant_compare.py` | 单权证条款 | 同上 |
| `warrant_gap_v3.py` / `warrant_gap_final.py` | 均值回复调整后的价差 | 依赖腾讯快照，无法复现 |
| `warrant_horizon.py` | 期限匹配的波动率窗口 | 思路被 `dw2_time` 的期限矩阵取代 |
| `warrant_overview.py` / `_v2.py` | 120 日 RV 概览 | 被 `regime_monitor` 取代 |
| `puts.py` / `put_opps.py` | 1,111 只认沽的 ALIAS 映射 | 港交所数据直接给标的代码，不需要映射 |
| `shortlist.py` | 683→49→48→40 的漏斗 | 被 `screen.py` 取代 |

### 港交所数据的过渡版本（2026-12-05 23:11 ~ 12-06 00:56）

| 文件 | 原用途 | 废弃原因 |
|---|---|---|
| `hkex_dw.py` | 首版港交所解析 | 下载后不存盘，重建时只剩 11–12 月 |
| `dw_backtest.py` | 首个港交所回测 | 用 `shift(-20)` 按观测行数位移，非交易日 |
| `dw_clean.py` | 修正 Delta 格式混用 | 逻辑并入 `dwcore` |
| `dw_combo.py` | 波动率 + 持仓双信号 | 被 `verify_2d` 的 ROE × gap 取代 |
| `dw_cost.py` / `dw_recon.py` / `dw_tradable.py` | 成本与口径对账 | 逻辑并入 `dwcore` / `verify_stability` |
| `dw2.py` | 第二版核心（VWAP 口径） | 被 `dwcore.py` 取代 |
| `ret_fix.py` / `ret_final.py` | 前向收益重算 | 并入 `dwcore.build_forward` |
| `why_months.py` | 三个月高收益归因 | 结论：是 2026 跌市所致，已写入 README |
| `vol_model.py` | HAR 模型 v1 | 尺度错配（单日 r² 预测 20 日均值），被 v2 取代 |
| `today_screen.py` / `final_screen.py` / `month_picks.py` / `month_picks_vwap.py` | 四代筛选器 | 全部被 `screen.py` 取代 |
| `rank_all.py` / `combined.py` / `pick.py` / `screen2.py` / `daily_check.py` | 五个筛选入口 | 合并为 `screen.py` |

---

## 二、stock/ 子目录的 31 个（股票基本面路线，已整体证伪）

**这条线的结论写在 `rules_v1.md` 与被推翻清单里：**

| 假设 | 检验结果 |
|---|---|
| PB 历史分位选股 | IC t=−1.15，策略年化 −4.7% |
| ROE 单独排序 | 十分位价差 +1.52%/月（t=2.14）有效，但组合 Top10% 总收益仅 9.9%，且 69% 来自 2022-10 单月 |
| R1 规则（PB分位<10 且 ROE>10） | Top10% 月均 −1.15%，基准 +0.12%，多空 t=−3.98 |

**为什么整条线归档**：ROE 的残余价值（只在特定档与 gap 组合时有效）
已被 `verify_2d` 吸收进权证框架。单独使用它没有意义。

**保留的两个例外**：
- `core.py` 的 Metric 守卫（禁止 formula 出现「值得/建议/看好/高估/低估」）
  这条纪律已写进 `lens3/README.md`，代码本身归档。
- `data.py` 产出的 `out/l2.csv` 仍在磁盘上，但权证链路不再读取它。

---

## 三、如果要从归档里恢复某个模块

先确认它依赖的数据还在：

| 依赖 | 位置 | 状态 |
|---|---|---|
| `out/panel_v2.pkl` | 港交所全量面板 | 存在（dw2 版，字段与 panel_core 兼容） |
| `out/kline_cache/` | 2,221 只日线 | 存在 |
| `out/fin_hist/` | 2,216 只半年报 | 存在 |
| `out/universe.csv` | 标的清单 | 存在 |
| `out/vol_model_v2.csv` | 波动率可预测性 R² | 存在 |

**注意**：`dw2.py` 的 `prepare()` 与 `dwcore.prepare()` 行为一致，
但 `dw2.build_panel()` 读的是 `panel_v2.pkl`，`dwcore.build_panel()` 读 `panel_core.pkl`。
两者互不覆盖，可以并存。

---

## 四、这一轮 review 抓到的真实 bug（不是重构，是错误）

| Bug | 影响 | 修法 |
|---|---|---|
| `shift(-20)` 按观测行数位移 | 32.7% 的「20 日」实际 >25 交易日 | 改按交易日序号 + 窗口内最后价格 |
| 深度价外期权价值对波动率非单调 | 二分法静默失败，353 只权证被丢弃 | 网格扫描找跨越点再二分 |
| 港交所 Delta 格式混用（小数 vs 百分数） | 38% 的观测被错误分箱 | `\|delta\|>1.5` 时除以 100 |
| 用 `l2.csv` 当前快照做历史回测 | 前视偏差 | 改用 `fin_hist` + 90 天滞后重建 PIT ROE |
| 区制按权证数量加权 | 被华虹/中芯等权证多的标的支配 | 改按标的等权 + 5 日平滑 + 3 日确认 |
| 组合收益只在 Top20 上算 | 「双重门槛通过 0 只」是截断 bug，实为 6 只 | 全样本计算 |
| `fwd` 已是小数却又除 100 | 赔付数字差 100 倍 | 去掉多余的除法 |
