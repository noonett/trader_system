# 分析报告与脚本

> **方法论沉淀**：§A.1–§A.6 框架定义、数据 SOP、品种适配 playbook 见 [knowledge/alpha/](../../knowledge/alpha/INDEX.md)。本目录只放**带日期的行情快照与脚本**（易变层）；稳定方法论不在此重复。

## 看板（每日更新）

- [`precious_metals_dashboard.md`](precious_metals_dashboard.md) — **贵金属跟踪看板（活文档，非快照）**：每日追加一行（现货金银 / 沪金沪银 / 持仓 / 布伦特 / 美10Y）+ CFTC COT 周度结构（§A.1–§A.2 百分位）+ 四灯 + 关键位 + **判断记分台账**。深度分析仍见下方 `gold_silver_*_comprehensive.md`。

## 报告

- `hk_cbbc_verified_2026-10-19.md` — **牛熊证+窝轮逐票验证（112 只华虹/中芯 CBBC 全条款，覆盖 50000–69999 全区间 + 158 只窝轮实测：实际杠杆中位 2–6×、发行人 IV 加成 15–20 vol、到期损益表；票 1 = 68265 熊证 K90、票 2 = 67283 牛证 K45）**
- `hk_screen_2026-10-19.md` — **港股科技/半导体反弹候选池筛选（22 标的：回撤/流动性/HV/ATR/2026 抄底基准率/期权可用性；结论：无更好票，只有更好表达 → 3033 / 中芯 / 舜宇 / 腾讯）**
- `etf7709_2026-10-19.md` — **7709.HK（2x SK海力士）专项（2026-10-19，日频 beta 1.78/TE 3.9%、完美2x对照 −32.7%/10.5月、打平需标的年涨36–48%、−89.8% 后恢复数学）**
- `hk_semi_rebound_2026-10-19.md` — **港股半导体/科技反弹可行性（2026-10-19，HKEX 期权全链逐价；华虹/中芯/中兴 IV·skew·期权墙·牛熊收回概率；7709 衰减实测 −11.6pp/3.7月 → 排除）**
- `gold_silver_option_walls_2026-11-19.md` — **金银期权墙快照（2026-11-19，四张链 GCZ26/GCG27/SIZ26/SIH27，OI=11/18）：金 3,700/3,680 双闸（今日盘中已触 3,694.5）、3,500 老墙被减 27%；银 45.00 仅 713 张 + RR25 −7.5 vol 恐慌定价；全链 P/C 0.34 是墓碑假象，±3% 近价 P/C 7.7 / 5.2**（**§8/§9 为盘中与 11/20 收盘更新：金 −4.62% 至 3,515.4、银 −7.41% 至 41.07；Dec IV 38%/59.6%、RR25 −8.2/−11.6；COT 至 11/17 仍未含崩盘周**）
- `gold_silver_2026-11-03_comprehensive.md` — **金银综合分析（2026-11-03，§A.1–§A.6 完整骨架；COT 至 10/27，148 周）：四灯 0.5–1/4 → 框架拒绝给方向；4 条模块矛盾；§A.3 过期 23 天 / §A.4 无数据 / §A.5+§A.6 过期 5 个月 → 仅 1/6 模块新鲜；**§10 事件流补充**（内生事件 vs 外生事件、反例/反事实、5 条可证伪清单）**
- `gold_silver_2026-10-12_comprehensive.md` — **金银增量更新（2026-10-12，COT 至 10/06：金 MM 六周连减且加速、银 MM 冷端止跌；期权结构稳定；VRP 正值扩大）**
- `gold_silver_2026-10-10_comprehensive.md` — **金银合并分析（2026-10-10，COT 至 9/29；主力切 GCZ26+SIZ26 到期 11/24；银 RR 转负；VRP 由负转正）**
- `skhynix_levetf_2026-06-26.md` — **SK 海力士（000660）杠杆 ETF / 个股杠杆综合分析（2026-06-26，§A.1–§A.6 不适用→用杠杆 ETF 机制模块；一手 ETF 台账 + 自算 σ/衰减/路径/MC；多空拥挤 28:1）**
- `gold_silver_2026-06-26_comprehensive.md` — **金银合并分析（2026-06-26，COT 至 6/16 覆盖崩盘周；切 GCQ26+SIQ26 活跃月；首次真正算 VRP；IV/偏度大幅回落）**
- `gold_silver_2026-06-12_comprehensive.md` — **金银合并分析（2026-06-12，COT 至 6/2；§A.3/§A.4 复明：GCN26+SIN26 全链，首份白银期权数据）**
- `gold_2026-06-09_comprehensive.md` — 黄金市场综合分析（2026-06-09，§A.1–§A.6；COT 至 6/2）
- `gold_2026-05-29_comprehensive.md` — 黄金市场综合分析（2026-05-29，§A.1–§A.6；COT 至 5/19）
- `gold_2026-05-24_comprehensive.md` — 黄金市场综合分析（2026-05-24）
- `silver_2026-05-24_comprehensive.md` — 白银市场综合分析（2026-05-24，COT 完整；期权/现货有缺口）
- `hogs_2026-05-24_comprehensive.md` — 生猪/瘦肉猪（CME 054642 代理；**非** DCE 主连，见报告 §0）
- `lh_domestic_2026-05-24_comprehensive.md` — **生猪主连国内四维**（持仓/基差/仓单/能繁出栏，见 `research/data/dce/lh-domestic-mirror/`）

## 中间数据

- `gold_cot_disagg_2024_2026.csv` — CFTC COT 黄金 088691 周序列（2024-01-02 → 2026-10-20，147 周），从 `research/data/cftc/disaggregated-futures-only/f_year_*.txt` 解析而来
- `silver_cot_disagg_2024_2026.csv` — CFTC COT 白银 084691 周序列（同上 147 周）
- `lean_hogs_cot_disagg_2024_2026.csv` — CFTC COT 瘦肉猪 054642 周序列（同上 125 周）

## 脚本

- `scripts/a1_a2_cot_percentile.py` — §A.1 + §A.2 COT 持仓百分位 / z-score / 极值对照
- `scripts/a3_max_pain.py` — §A.3 Max Pain 精确计算（用 GCM26 全 strike OI）
- `scripts/a4_iv_skew.py` — §A.4 IV Smile 谷底、25Δ/10Δ Risk Reversal、Wings 斜率
- `scripts/a4_iv_from_prices.mjs` — §A.4 数据源无 IV 列时，从 bid/ask/last 用 Black-76 反推 IV + RR（用法见脚本头注释）
- `scripts/a5_a6_vrp_safehaven.py` — §A.5 VRP（VIX 代理）+ §A.6 黄金避险属性
- `scripts/skhynix_levetf_analysis.py` — SK 海力士杠杆 ETF：自算已实现波动率（多窗口）+ +2x 走平衰减（Avellaneda-Zhang）+ 同 σ 路径模拟 + 蒙特卡洛分布（读 `research/data/krx/skhynix_000660_daily_2025-2026.csv`）

## 输出快照

每个脚本对应的 stdout 已保存：
- `a1_a2_output.txt`、`a3_output.txt`、`a4_output.txt`、`a5_a6_output.txt`
- `a4_gold_2026-06-11_output.txt`、`a4_silver_2026-06-11_output.txt` — GCN26/SIN26 反推 IV 快照
- `a4_gold_2026-06-26_output.txt`、`a4_silver_2026-06-26_output.txt` — GCQ26/SIQ26 反推 IV 快照（6/26）
- `a4_gold_2026-10-10_output.txt`、`a4_silver_2026-10-10_output.txt` — GCZ26/SIZ26 反推 IV 快照（10/10）
- `a1_a2_gold_2026-10-10_output.txt`、`a1_a2_silver_2026-10-10_output.txt` — COT 百分位快照（至 9/29）
- `a4_gold_2026-10-12_output.txt`、`a4_silver_2026-10-12_output.txt` — GCZ26/SIZ26 反推 IV 快照（10/12）
- `a1_a2_gold_2026-10-12_output.txt`、`a1_a2_silver_2026-10-12_output.txt` — COT 百分位快照（至 10/06）
- `skhynix_levetf_2026-06-26_output.txt` — SK 海力士杠杆 ETF 脚本 stdout（σ / 衰减 / 路径 / MC）

## 复现

```bash
cd /path/to/repo
python3 research/analysis/scripts/a1_a2_cot_percentile.py
python3 research/analysis/scripts/a3_max_pain.py
python3 research/analysis/scripts/a4_iv_skew.py
python3 research/analysis/scripts/a5_a6_vrp_safehaven.py
```

脚本只用 Python 标准库（csv / statistics / math），无外部依赖。

注意：脚本中数据路径使用绝对路径 `/workspace/...`，复现前请按本地路径调整或在 `/workspace` 下检出仓库。
