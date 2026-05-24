# COMEX GCM26 Options — Open Interest by Strike

**来源（S 级，一手导出）**：Barchart.com  
**导出页**：Gold Jun '26 (GCM26) → Monthly Options → Exp 05/26/26 → 50 Strikes +/- → Stacked → Intraday  
**导出时间（文件名）**：2026-05-24  
**数据时点**：期权链 `Last Trade` 列多为 **2026-05-22**（Barchart 标注：Volume / Open Interest 为前一交易日）

## 文件

| 文件 | 说明 |
|---|---|
| `gcm26-options-monthly-exp-2026-05-26-50strikes-stacked-intraday-2026-05-24.csv` | GCM26 月期权，到期 2026-05-26，±50 strikes，Call/Put OI 与 Volume |
| `gcm26-volatility-greeks-barchart-2026-05-24.pdf` | Barchart「Volatility & Greeks」页导出（PDF，纯图像，33 页） |
| `gcm26-volatility-greeks-ocr-2026-05-24.csv` | 上 PDF 的 OCR 提取 CSV（1540 行，918 个 strike） |
| `parse_ocr.py` | OCR 文本→CSV 解析脚本 |
| `gcm26-volatility-greeks-ocr-README.md` | OCR 流程、字段、已知缺陷说明 |

## 字段

`Strike, Open, High, Low, Latest, Change, Bid, Ask, Volume, Open Int, Premium, Last Trade, Type`

- `Type`：`Call` / `Put`
- `Strike`：如 `4,500.00C` / `4,500.00P`

## 用途

- §A.3 Max Pain / Pin Risk（Ni et al. 2005）— CSV 全 strike OI 分布
- §A.4 IV Skew（Bollen & Whaley 2004）— PDF 逐 strike IV / Greeks
- 关键 OI 集群识别（支撑/阻力磁力位，业界实践 W 级）

## PDF 说明

**来源（S 级，一手导出）**：Barchart.com → GCM26 → Volatility & Greeks  
**原始文件名**：`Barchart GCM26 Volatility & Greeks.pdf`  
**保存日期（仓库命名）**：2026-05-24  

**诚实标记（U 级）**：PDF 为页面快照/打印导出，机器解析需 OCR 或人工读表；若需可计算 IV 曲线，优先从 Barchart 下载 CSV（若可用）。

## 原始文件名

`gcm26-options-monthly-options-exp-05_26_26-50-strikes-+_--stacked-intraday-05-24-2026.csv`
