# 分析报告与脚本

> **方法论沉淀**：§A.1–§A.6 框架定义、数据 SOP、品种适配 playbook 见 [knowledge/alpha/](../../knowledge/alpha/INDEX.md)。本目录只放**带日期的行情快照与脚本**（易变层）；稳定方法论不在此重复。

## 报告

- `gold_2026-06-09_comprehensive.md` — 黄金市场综合分析（2026-06-09，§A.1–§A.6；COT 至 6/2）
- `gold_2026-05-29_comprehensive.md` — 黄金市场综合分析（2026-05-29，§A.1–§A.6；COT 至 5/19）
- `gold_2026-05-24_comprehensive.md` — 黄金市场综合分析（2026-05-24）
- `silver_2026-05-24_comprehensive.md` — 白银市场综合分析（2026-05-24，COT 完整；期权/现货有缺口）
- `hogs_2026-05-24_comprehensive.md` — 生猪/瘦肉猪（CME 054642 代理；**非** DCE 主连，见报告 §0）
- `lh_domestic_2026-05-24_comprehensive.md` — **生猪主连国内四维**（持仓/基差/仓单/能繁出栏，见 `research/data/dce/lh-domestic-mirror/`）

## 中间数据

- `gold_cot_disagg_2024_2026.csv` — CFTC COT 黄金 088691 周序列（2024-01-02 → 2026-06-02，127 周），从 `research/data/cftc/disaggregated-futures-only/f_year_*.txt` 解析而来
- `silver_cot_disagg_2024_2026.csv` — CFTC COT 白银 084691 周序列（同上 127 周）
- `lean_hogs_cot_disagg_2024_2026.csv` — CFTC COT 瘦肉猪 054642 周序列（同上 125 周）

## 脚本

- `scripts/a1_a2_cot_percentile.py` — §A.1 + §A.2 COT 持仓百分位 / z-score / 极值对照
- `scripts/a3_max_pain.py` — §A.3 Max Pain 精确计算（用 GCM26 全 strike OI）
- `scripts/a4_iv_skew.py` — §A.4 IV Smile 谷底、25Δ/10Δ Risk Reversal、Wings 斜率
- `scripts/a5_a6_vrp_safehaven.py` — §A.5 VRP（VIX 代理）+ §A.6 黄金避险属性

## 输出快照

每个脚本对应的 stdout 已保存：
- `a1_a2_output.txt`、`a3_output.txt`、`a4_output.txt`、`a5_a6_output.txt`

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
