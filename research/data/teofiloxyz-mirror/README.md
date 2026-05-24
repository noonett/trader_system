# `teofiloxyz/precious-metals-price` 镜像

**来源**：https://github.com/teofiloxyz/precious-metals-price
**等级**：**M 级**（个人维护，上游为 Yahoo / FRED / DBnomics / CBOE，**已停更**）
**镜像下载时间**：2026-05-24 20:41 UTC
**仓库最后 push**：2024-10-05（数据截至 2024-05-17）

## 文件（日度 OHLC）

| 文件 | 上游 | 频率 | 范围 | 用途 |
|---|---|---|---|---|
| `AU_FUTURES.csv` | Yahoo `GC=F` | 日（OHLC） | 2000-08-30 → **2024-05-17** | §A.6 日度黄金价格、与 SPX/VIX 协动 |
| `AU.csv` | DBnomics LBMA | 日 | 1968-至 2024-05 | 长期黄金现货 |
| `AU_MINERS_ETF.csv` | Yahoo `GDX` | 日 | 2006-至 2024-05 | 黄金股 ETF 协动 |
| `DXY.csv` | Yahoo `DX-Y.NYB` | 日 | 1971-至 2024-05 | §A.6 美元强弱 |
| `VIX_2024.csv` | CBOE | 日 | 1990-至 2024-05 | 与 `datasets-mirror/vix-daily.csv` 重叠，**优先用后者**（更新到 2026-05-22）|
| `SP500_2024.csv` | Yahoo `^GSPC` | 日 | 1927-至 2024-05 | **日度 SP500**（datasets/ 只有月度） |
| `US_10Y_2024.csv` | FRED DGS10 | 日 | 1962-至 2024-05 | **日度 10Y**（datasets/ 只有月度） |

## ⚠️ 关键限制

**数据停在 2024-05-17**：

- **2024-05 至 2026-05 的 2 年缺口**：teofiloxyz 数据不覆盖
- **影响**：用于"当前在历史百分位"分析时，需把当前点（已知值如金价 4509、VIX 16.7、DXY 100）**手动外推**到长期分布上
- **缓解**：
  - VIX 缺口可用 `datasets-mirror/vix-daily.csv`（更新到 2026-05-22）完整覆盖
  - SP500 / 10Y 缺口用 `datasets-mirror/` 月度数据覆盖
  - **黄金日度 OHLC 和 DXY 日度的 2024-05 至 2026-05 缺口无法补全**

## 许可

GPL v3（见上游 repo LICENSE）。

## 复现

```bash
mkdir -p research/data/teofiloxyz-mirror && cd research/data/teofiloxyz-mirror
for f in AU_FUTURES AU AU_MINERS_ETF DXY VIX SP500 US_10Y_TREASURY_YIELD; do
  curl -O "https://raw.githubusercontent.com/teofiloxyz/precious-metals-price/main/data/${f}.csv"
done
```
