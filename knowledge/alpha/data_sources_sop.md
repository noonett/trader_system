# α 框架 §A — 数据源与刷新 SOP

> **定位**：α 框架的**数据工程层**——每个模块的数据从哪来、怎么 curl、怎么解析、有哪些已知陷阱。
> **与方法论解耦**：本文件不解释"怎么读数据"（那是 [framework_A_commodity.md](framework_A_commodity.md)），只解决"怎么拿到、怎么落地、怎么验真"。
> **诚实标记**：服从 [knowledge/meta-rule.md](../meta-rule.md)。
> **最后更新**：2026-06-09（首次沉淀，状态截至 2026-06-02 周度 COT）

---

## 1. 数据源台账

| 数据 | 模块 | 来源 | 等级 | 落地路径 |
|---|---|---|---|---|
| COT Disaggregated FutOnly | §A.1/§A.2 | CFTC 官网 ZIP / 本仓镜像 | S | `research/data/cftc/disaggregated-futures-only/f_year_*.txt` |
| COT 解析 CSV（金/银） | §A.1/§A.2 | 本仓脚本生成 | S | `research/analysis/{gold,silver}_cot_disagg_2024_2026.csv` |
| 期权 OI / IV by strike | §A.3/§A.4 | Barchart 导出（OCR） | M | `research/data/comex/gcm26-options/` |
| VIX 日线 | §A.5 | datasets GitHub 镜像 | M | `research/data/datasets-mirror/vix-daily.csv` |
| 月度金价 / SPX | §A.6 | datasets GitHub 镜像 | M | `research/data/datasets-mirror/` |
| 实时点价 | 基线 | WebSearch（Yahoo/Barchart/TE） | M | 写进当期 comprehensive 报告 §0 |

> 完整 GitHub 镜像清单、各仓库可用性与黄金筛选字段：见 [research/data/github-sources/README.md](../../research/data/github-sources/README.md)（不在此重复，保持单一真相源）。

---

## 2. 标准刷新流程（SOP）

### 步骤 1 — 取 CFTC ZIP

```bash
# 正确 URL 模式（deacotYYYY.zip 会 404）
curl -L -o fut_disagg_txt_2026.zip \
  https://www.cftc.gov/files/dea/history/fut_disagg_txt_2026.zip
unzip -o fut_disagg_txt_2026.zip -d research/data/cftc/disaggregated-futures-only/
```

- 直连失败时退回本仓镜像（已有数据，标 S 截至校验日）。
- `publicreporting.cftc.gov` Socrata API 在受限环境常返回 403/SSL，**不作为主路径**。

### 步骤 2 — 解析为 CSV

```bash
# Python（优先）
python research/analysis/scripts/extract_cot_disagg.py
# 或无 Python 环境时用 Node
node research/analysis/scripts/extract_cot_disagg.mjs
```

- 黄金 `088691`，白银 `084691`，报告类型必须是 **Disaggregated Futures Only**（非 Legacy、非 TFF）。

### 步骤 3 — 生成分析快照 + 报告

```bash
node research/analysis/scripts/run_gold_a_report.mjs   # → a_report_snapshot_<date>.json
# §A 各模块独立脚本（按需）
python research/analysis/scripts/a1_a2_cot_percentile.py
python research/analysis/scripts/a3_max_pain.py
python research/analysis/scripts/a4_iv_skew.py
python research/analysis/scripts/a5_a6_vrp_safehaven.py
```

### 步骤 4 — 落地

- 把数值写进新的 `research/analysis/<品种>_<日期>_comprehensive.md`（骨架见 framework §4）。
- 更新 `research/analysis/README.md` 索引行。

---

## 3. 已知陷阱（踩过的坑，必读）

| 陷阱 | 现象 | 处置 |
|---|---|---|
| **CFTC 列变动** | 新增 `Tot_Rept_*` 列致硬编码列号错位 | 解析脚本已改为**按表头名映射列**，勿回退到列号硬编码 |
| **ZIP URL 失效** | `deacot2026.zip` → 404 | 用 `fut_disagg_txt_YYYY.zip` |
| **Stooq curl 被挡** | 返回 JS 挑战页而非报价 | 改用 WebSearch 取 M 级现价，注明来源 |
| **CSV 引号内逗号** | `"4,500.00C"` 被错误切分 | `run_gold_a_report.mjs` 的 `csvSplit` 已支持引号字段，勿改坏 |
| **SPX 列号** | datasets s-and-p-500 名义价在第 1 列 | `loadMonthly` 的 `valCol` 已校正 |
| **相关性算法** | 用价格水平算相关 → 共同趋势伪相关 | §A.6 必须用**月度收益率**算滚动相关 |
| **期权链过期** | 旧主力月链失效仍套用 | §A.3/§A.4 到期即切新主力月，否则标 U |

---

## 4. 关联文件

- 数据怎么"读" → [framework_A_commodity.md](framework_A_commodity.md)
- 各品种数据差异 → [instrument_playbook.md](instrument_playbook.md)
- GitHub 镜像清单（单一真相源）→ [research/data/github-sources/README.md](../../research/data/github-sources/README.md)
- α 知识总入口 → [INDEX.md](INDEX.md)
