# 黄金 COT 及分析数据 — GitHub 数据源索引

**整理时间**：2026-05-28  
**用途**：为本项目 §A.1–§A.6 黄金综合分析提供可复现、可 curl 的数据入口  
**诚实标记**：凡未经本仓库校验的最新周度，标为 **M**；本环境无法直连 CFTC 官网时，以本仓库 `research/data/cftc/` 镜像为准（**S**，截至校验日）。

---

## 一、COT 持仓（核心，Disaggregated Futures Only）

| 优先级 | 来源 | GitHub / URL | 黄金 Code | 报告类型 | 本环境可用性 | 备注 |
|:---:|---|---|:---:|:---:|---|---|
| **1** | **本仓库镜像** | `research/data/cftc/disaggregated-futures-only/f_year_*.txt` | `088691` | Disagg FutOnly | ✅ raw 已在仓 | **最新周：2026-05-19**（S）；解析 CSV：`research/analysis/gold_cot_disagg_2024_2026.csv` |
| 2 | **NDelventhal/cot_reports** | https://github.com/NDelventhal/cot_reports | `088691` | 全类型 | ⚠️ pip 可装，但 `cot_year()` 需访问 cftc.gov | 推荐在用户本机运行：`cot.cot_year('disaggregated_fut', 2026)` 后筛 `088691` |
| 3 | **Mcamin/cftc-cot** | https://github.com/Mcamin/cftc-cot | 可配置 | Disagg | ⚠️ 同上 | CLI 下载器 + 测试；配合 Mcamin/cot-analysis 做清洗 |
| 4 | **Mcamin/cot-analysis** | https://github.com/Mcamin/cot-analysis | — | 分析工具链 | 代码可读 | 下载、清洗、可视化；不自带最新数据 |
| 5 | **dhruvsingh14/cftc-gold-analysis** | https://github.com/dhruvsingh14/cftc-gold-analysis | `088691` | Disagg | ❌ API 需 publicreporting.cftc.gov | Socrata API 示例；仓内 `data/cftc_gold_cache.csv` **仅至 2006**（W） |
| 6 | **Philbenzy/cftc-cot-report** | https://github.com/Philbenzy/cftc-cot-report | 黄金 | **Legacy + TFF** | ✅ JSON 可 curl | `data/gold_cot_data.json` 为 **Legacy 非商业/商业**，最新约 **2026-02-10**（M）；**不能替代** Disaggregated MM/SD |
| 7 | **christine-berlin/COT-Charts** | https://github.com/christine-berlin/COT-Charts | 多品种 | 多类型 | 未测 | 可视化；依赖 cot_reports |
| 8 | **Tradingster** | https://tradingster.com/cot（非 GitHub） | `088691` | 网页 | 浏览器可读 | 无官方 GitHub 镜像；可作交叉核对（M） |

### 黄金 COT 正确筛选字段

```
CFTC_Contract_Market_Code = 088691
Market_and_Exchange_Names = GOLD - COMMODITY EXCHANGE INC.
报告类型 = Disaggregated Futures Only（非 Legacy、非 TFF）
```

### 本仓库解析命令

```bash
python3 research/analysis/scripts/extract_cot_disagg.py --code 088691 \
  --out research/analysis/gold_cot_disagg_2024_2026.csv
```

### CFTC 发布节奏（S）

- 持仓截止：**每周二**
- 报告发布：**周五下午**（美东）；遇假日顺延
- 截至 2026-05-28：官方最新仍为 **Reports Dated May 19, 2026**；下一期（5/26 截止）预计 **5/29–5/30** 发布

---

## 二、金价 / 宏观（§A.5 VRP、§A.6 避险）

| 用途 | GitHub 仓库 | Raw 路径 | 频率 | 截至（2026-05-28 curl） | 等级 |
|---|---|---|:---:|---|:---:|
| VIX（GVZ 代理） | [datasets/finance-vix](https://github.com/datasets/finance-vix) | `data/vix-daily.csv` | 日 | **2026-05-27** | S |
| 金价（LBMA/世行） | [datasets/gold-prices](https://github.com/datasets/gold-prices) | `data/monthly.csv` | 月 | **2026-03**（$4855.54） | S |
| SP500 | [datasets/s-and-p-500](https://github.com/datasets/s-and-p-500) | `data/data.csv` | 月 | ~2026-05 | S |
| 美 10Y | [datasets/bond-yields-us-10y](https://github.com/datasets/bond-yields-us-10y) | `data/monthly.csv` | 月 | ~2026-03 | S |
| 大宗商品 | [datasets/commodity-prices](https://github.com/datasets/commodity-prices) | `data/commodity-prices_v2.csv` | 月 | **2025-09** | S（数据滞后） |
| 黄金日 K | [teofiloxyz/precious-metals-price](https://github.com/teofiloxyz/precious-metals-price) | `data/AU_FUTURES.csv` 等 | 日 | **2024-05-17**（停更） | S（陈旧） |

### 一键 curl（本环境已验证可用）

```bash
mkdir -p research/data/github-mirror/datasets
curl -sL -o research/data/github-mirror/datasets/vix-daily.csv \
  https://raw.githubusercontent.com/datasets/finance-vix/main/data/vix-daily.csv
curl -sL -o research/data/github-mirror/datasets/gold-prices-monthly.csv \
  https://raw.githubusercontent.com/datasets/gold-prices/main/data/monthly.csv
```

正式镜像副本亦在：`research/data/datasets-mirror/`（含 README 与上游元信息）。

---

## 三、COMEX 期权（§A.3 Max Pain、§A.4 IV Skew）

| 来源 | 说明 | 状态 |
|---|---|---|
| **本仓库** `research/data/comex/gcm26-options/` | GCM26 期权 OI + Barchart IV OCR（2026-05-24 快照） | **S/M**（手工导出） |
| [bug-or-feature/bc-utils](https://github.com/bug-or-feature/bc-utils) | Barchart 抓取工具 | 需 Barchart 账号；无预置数据 |
| GitHub 上 **无** 可靠的 COMEX GC/SI 期权链公开 CSV 镜像 | — | **缺口（U）** |

---

## 四、国内黄金（若分析沪金，非 COMEX COT）

| 来源 | 说明 |
|---|---|
| CFTC `088691` | **仅 COMEX 黄金**；沪金需 SHFE 持仓排名 + 仓单 |
| GitHub 上无权威 SHFE 黄金 COT 等价物 | 可用 akshare / 交易所官网（本环境 SSL 常失败） |

---

## 五、推荐工作流（按优先级）

### A. 仅 curl / GitHub（无 CFTC 直连）

1. 用本仓库 `f_year_2026.txt` + `extract_cot_disagg.py` → 黄金周序列（**最新 2026-05-19**）
2. curl `datasets/finance-vix` + `datasets/gold-prices` → VRP / 避险月度
3. 期权用本仓库 GCM26 快照；日 K 缺口需用户本机 yfinance 或 Barchart 导出

### B. 用户本机可访问 CFTC 时

```python
import cot_reports as cot
df = cot.cot_year(cot_report_type='disaggregated_fut', year=2026)
gold = df[df['CFTC_Contract_Market_Code'] == '088691']
gold.to_csv('gold_cot_2026_disagg.csv', index=False)
```

或使用 Socrata API（见 dhruvsingh14 仓库 notebook）：

```
https://publicreporting.cftc.gov/resource/kh3c-gbw2.json
?$where=cftc_contract_market_code='088691'
&$order=report_date_as_yyyy_mm_dd DESC
&$limit=52
```

### C. 更新本仓库镜像

```bash
# 本机可访问 CFTC 时（Windows PowerShell 示例）
curl.exe -L -o research/data/cftc/disaggregated-futures-only/fut_disagg_txt_2026.zip ^
  https://www.cftc.gov/files/dea/history/fut_disagg_txt_2026.zip
# 解压后重命名为 f_year_2026.txt
python3 research/analysis/scripts/extract_cot_disagg.py --code 088691 \
  --out research/analysis/gold_cot_disagg_2024_2026.csv
```

---

## 六、当前数据快照（2026-05-19 COT，S）

来源：`gold_cot_disagg_2024_2026.csv` 末行

| 指标 | 数值 | 125 周百分位 |
|---|---|:---:|
| Open Interest | 379,325 | **6.0%** |
| MM 净多（Long−Short，含 Spread 未拆） | +93,540 | **13.2%** |
| PM 净空 | 深度偏空 | **98.8%** |

结构解读：**低能量横盘**（详见 `research/analysis/gold_2026-05-24_comprehensive.md`）。

---

## 七、已知缺口（诚实 U/M）

| 缺口 | 等级 | 补救 |
|---|---|---|
| COMEX 黄金 **日 K** 至 2026-05 | U | 本机 `yfinance` GC=F 或 Stooq |
| **GVZ** 官方日序列 | U | 用 VIX 代理（已标注 U） |
| CFTC **5/26 周** 尚未发布 | — | 等 5/29–5/30 后更新 f_year_2026.txt |
| Philbenzy JSON 为 Legacy 且滞后 | W/M | 勿用于 MM/SD 分析 |
| 本环境 **无法 SSL 访问 cftc.gov** | 环境限制 | 依赖 GitHub raw + 仓内镜像 |

---

## 八、相关分析产出

| 文件 | 内容 |
|---|---|
| `research/analysis/gold_cot_disagg_2024_2026.csv` | 088691 周序列 2024–2026 |
| `research/analysis/gold_2026-05-24_comprehensive.md` | §A.1–§A.6 综合报告 |
| `research/analysis/scripts/` | 百分位、Max Pain、IV Skew、VRP 脚本 |

---

## 许可

- CFTC 数据：美国政府公开数据
- `datasets/*`：多为 ODC-PDDL
- 第三方 GitHub 仓库：见各 repo LICENSE
