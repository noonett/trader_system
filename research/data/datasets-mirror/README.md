# DataHub `datasets/` 组织镜像

**来源**：https://github.com/datasets （DataHub.io 的 GitHub 主仓库，每日/每周 GitHub Actions 自动更新）
**等级**：**S 级**（原始上游：CBOE / Yahoo / FRED / IMF / Robert Shiller；datasets/ 仅做镜像）
**镜像下载时间**：2026-05-24 20:40 UTC

## 文件

| 文件 | 上游来源 | 频率 | 时间范围 | 用途 |
|---|---|---|---|---|
| `vix-daily.csv` | CBOE | 日 | 1990-01-02 → 2026-05-22 | §A.5 VRP（代理 GVZ）、§A.6 |
| `sp500.csv` | Robert Shiller / Yahoo | 月 | 1871-01 → 2026-05 | §A.6 黄金避险属性 |
| `us10y-monthly.csv` | FRED (DGS10) | 月 | 1953-04 → 2026-03 | §A.6 利率宏观条件 |
| `gold-prices-monthly.csv` | LBMA / World Bank | 月 | 1833-01 → 2026-03 | 黄金长期趋势 |
| `commodity-prices.csv` | IMF | 月 | 1990-01 → 2025-09 | 商品价格交叉参考 |

## 上游 repo 元信息（截至 2026-05-24）

- `datasets/finance-vix`：93★ pushed 2026-05-23
- `datasets/s-and-p-500`：pushed 2026-05-05
- `datasets/bond-yields-us-10y`：pushed 2026-05-22
- `datasets/gold-prices`：pushed 2026-05-05
- `datasets/commodity-prices`：pushed 2026-03-04（数据本身停在 2025-09）

## 许可

各 datasets/ repo 一般为 ODC-PDDL（公共领域），但具体许可见每个 repo 的 LICENSE。

## 复现

```bash
mkdir -p research/data/datasets-mirror && cd research/data/datasets-mirror
curl -O https://raw.githubusercontent.com/datasets/finance-vix/main/data/vix-daily.csv
curl -O https://raw.githubusercontent.com/datasets/s-and-p-500/main/data/data.csv
curl -O https://raw.githubusercontent.com/datasets/bond-yields-us-10y/main/data/monthly.csv
curl -O https://raw.githubusercontent.com/datasets/gold-prices/main/data/monthly.csv
curl -O https://raw.githubusercontent.com/datasets/commodity-prices/main/data/commodity-prices_v2.csv
```
