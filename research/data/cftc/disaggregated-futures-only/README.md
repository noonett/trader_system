# CFTC Disaggregated Futures Only — Historical Compressed

**来源（S 级）**：U.S. Commodity Futures Trading Commission (CFTC)  
**下载页**：https://www.cftc.gov/MarketReports/CommitmentsofTraders/HistoricalCompressed/index.htm  
**报告类型**：Disaggregated Futures Only Reports  
**格式**：CSV（解压自 CFTC 年度 zip 中的 `f_year.txt`）

### 直接下载 URL（2026-05-29 验证，S）

```text
https://www.cftc.gov/files/dea/history/fut_disagg_txt_2026.zip
```

> 旧路径 `deacot2026.zip` 已 404；`cot_reports` 库使用 `fut_disagg_txt_YYYY.zip` 格式。

## 文件

| 文件 | 覆盖年份 | 说明 |
|---|---|---|
| `f_year_2024.txt` | 2024 | 全品种周度 COT，含黄金 Code `088691` |
| `f_year_2025.txt` | 2025 | 同上 |
| `f_year_2026.txt` | 2026（至最新发布周） | 同上 |

## 黄金筛选

在文件中搜索：

- `CFTC_Contract_Market_Code` = `088691`
- 或 `GOLD - COMMODITY EXCHANGE INC.`

## 用途

供 α 引擎 / COT 分析使用（Managed Money、Swap Dealer、Producer/Merchant 等 Disaggregated 字段）。

## 许可

CFTC 公开数据。再分发请遵循 CFTC 使用条款。
