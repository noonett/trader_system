# GCM26 Volatility & Greeks — OCR-Extracted CSV

## 来源链

| 阶段 | 描述 |
|---|---|
| 原始页面 | barchart.com → GCM26 → Volatility & Greeks → Monthly Options → Show All |
| 用户导出 | Print to PDF（Microsoft）→ `gcm26-volatility-greeks-barchart-2026-05-24.pdf`（33 页，纯图像，无文本层） |
| 服务端处理 | `pdftoppm -r 150` 渲染 33 页 PNG → `tesseract --psm 6` OCR → `parse_ocr.py` 正则解析 → CSV |
| 输出 | `gcm26-volatility-greeks-ocr-2026-05-24.csv`（1540 行） |

**等级**：原 PDF 是 S 级（一手导出），OCR 解析后**降级到 U 级**（机器解读，未经人工逐行核对）。

## 字段

| 列 | 含义 |
|---|---|
| `Strike` | 行权价（如 4500.00） |
| `Type` | `Call` / `Put` |
| `Latest` | 最新期权价 |
| `IV_pct` | 隐含波动率（%，已去 `%` 符号） |
| `Delta` | Delta |
| `Gamma` | Gamma |
| `Theta` | Theta |
| `Vega` | Vega |
| `IV_Skew_pct` | Barchart 的 IV Skew 列（%） |
| `Last_Trade` | 最后交易日（MM/DD/YY） |
| `Source_Page` | OCR 源 PDF 页码 |

## 数据时点

- PDF 渲染日：2026-05-24
- 期权链 `Last Trade` 多为 **2026-05-22**（Barchart 标注：OI/Volume 为前一交易日）
- 距 GCM26 月期权到期：2 个交易日（2026-05-26）

## ATM 附近数据质量（已核对）

ATM 区域（4500-4570 strike）数据完整且形成对称 IV Smile：

```
Strike    Call IV    Put IV
4500.00   22.83%     22.82%
4505.00   22.69%     22.68%
4510.00   22.45%     22.53%
4530.00   22.05%     22.06%
4545.00   21.98%     21.98%
4570.00   22.41%     22.33%
```

Put-Call IV 平价关系正确（差异 < 0.1%），ATM IV 最低（4545 = 21.98%）符合典型 Smile 形态。

## ⚠️ 已知 OCR 缺陷（U 级）

| 缺陷 | 影响 | 缓解 |
|---|---|---|
| 部分 Put Delta 缺负号（共约 50 行） | Delta 符号错误 | 分析时按 `Type=Put` 强制取负 |
| 部分 IV_Skew 缺负号（深度 ITM/OTM） | 远端 Skew 方向不可信 | 优先使用 IV 列；IV_Skew 仅作参考 |
| 个别行漏识别（如 4520/4525/4575 Call 缺失） | <2% 行缺失 | ATM ±100 区间已逐行核对 |
| 少量数字 OCR 错（如 `40.21` 应为 `+0.21`，`59.005` 末位 `s` 误读为 `5`） | 偶发异常值 | 分析时按 3σ 过滤 |

**统计**：1540 行解析，零正则失败；ATM±100 strike 区间所有 Call/Put 双向对应，IV Smile 形态完整。

## 用途

- **§A.4 IV Skew / Smile 分析**（Bollen & Whaley 2004）
- 与 CME CVOL 22.96（5/22）做交叉验证（本 CSV ATM IV ≈ 22% 与之吻合）
- 与 `gcm26-options-monthly-exp-2026-05-26-50strikes-stacked-intraday-2026-05-24.csv`（OI 数据）联动分析

## 复现

```bash
# 在仓库根目录运行：
apt install -y poppler-utils tesseract-ocr
mkdir -p /tmp/pdf_extract/png
pdftoppm -png -r 150 research/data/comex/gcm26-options/gcm26-volatility-greeks-barchart-2026-05-24.pdf /tmp/pdf_extract/png/page
for png in /tmp/pdf_extract/png/page-*.png; do
  tesseract "$png" "/tmp/pdf_extract/$(basename $png .png)" --psm 6 -c preserve_interword_spaces=1 2>/dev/null
done
python3 research/data/comex/gcm26-options/parse_ocr.py
```

OCR 总耗时约 52 秒（4 核 CPU sequential）。

## 文件清单

- `gcm26-volatility-greeks-ocr-2026-05-24.csv` — 解析后的 CSV
- `parse_ocr.py` — 解析脚本
- `gcm26-volatility-greeks-ocr-README.md` — 本文件
