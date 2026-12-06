# α 框架 §A — 数据源与刷新 SOP

> **定位**：α 框架的**数据工程层**——每个模块的数据从哪来、怎么 curl、怎么解析、有哪些已知陷阱。
> **与方法论解耦**：本文件不解释"怎么读数据"（那是 [framework_A_commodity.md](framework_A_commodity.md)），只解决"怎么拿到、怎么落地、怎么验真"。
> **诚实标记**：服从 [knowledge/meta-rule.md](../meta-rule.md)。
> **最后更新**：2026-07-01（§2 步骤 1 强制先同步 CFTC 镜像再解析；新增 COT 过期镜像陷阱）

---

## 1. 数据源台账

| 数据 | 模块 | 来源 | 等级 | 落地路径 |
|---|---|---|---|---|
| COT Disaggregated FutOnly | §A.1/§A.2 | CFTC 官网 ZIP / 本仓镜像 | S | `research/data/cftc/disaggregated-futures-only/f_year_*.txt` |
| COT 解析 CSV（金/银） | §A.1/§A.2 | 本仓脚本生成 | S | `research/analysis/{gold,silver}_cot_disagg_2024_2026.csv` |
| 期权 OI / IV by strike | §A.3/§A.4 | Barchart 导出（OCR，旧路径） | M | `research/data/comex/gcm26-options/` |
| 期权全链 OI/价格/Greeks | §A.3/§A.4 | **Barchart core-api（自动，见 §2.5）** | M | `research/data/comex/<合约>-options/` |
| VIX 日线 | §A.5 | datasets GitHub 镜像 | M | `research/data/datasets-mirror/vix-daily.csv` |
| 月度金价 / SPX | §A.6 | datasets GitHub 镜像 | M | `research/data/datasets-mirror/` |
| 实时点价 | 基线 | WebSearch（Yahoo/Barchart/TE） | M | 写进当期 comprehensive 报告 §0 |

> 完整 GitHub 镜像清单、各仓库可用性与黄金筛选字段：见 [research/data/github-sources/README.md](../../research/data/github-sources/README.md)（不在此重复，保持单一真相源）。

---

## 2. 标准刷新流程（SOP）

### 步骤 1 — 取 CFTC ZIP（**强制，不可跳过**）

> **规则**：`extract_cot_disagg.*` 只读本仓镜像 `f_year_*.txt`，**不会**自动联网。若跳过本步直接跑解析脚本，CSV 会静默停留在旧报告期（2026-07-01 曾出现：镜像 6/16、官网已 6/23）。**每次刷新 COT 必须先执行步骤 1，再执行步骤 2。**

```bash
# 正确 URL 模式（deacotYYYY.zip 会 404）
curl -L -o /tmp/fut_disagg_txt_2026.zip \
  https://www.cftc.gov/files/dea/history/fut_disagg_txt_2026.zip
unzip -o /tmp/fut_disagg_txt_2026.zip -d /tmp/cot_extract
# ZIP 内文件名为 f_year.txt，须覆盖写入年度镜像（勿只 unzip 到目录就以为已更新）
cp /tmp/cot_extract/f_year.txt research/data/cftc/disaggregated-futures-only/f_year_2026.txt
# 2024/2025 同理：fut_disagg_txt_2024.zip → f_year_2024.txt
```

PowerShell（Windows）等价命令：

```powershell
curl.exe -sL -o $env:TEMP\fut_disagg_txt_2026.zip https://www.cftc.gov/files/dea/history/fut_disagg_txt_2026.zip
Expand-Archive -Force $env:TEMP\fut_disagg_txt_2026.zip $env:TEMP\cot_extract
Copy-Item -Force $env:TEMP\cot_extract\f_year.txt research\data\cftc\disaggregated-futures-only\f_year_2026.txt
```

**步骤 1 验真（必做）**：解压后确认镜像含最新周二报告期，再进入步骤 2。

```bash
# 快速查看黄金 088691 最近 3 期（应含官网最新一周）
grep '088691' research/data/cftc/disaggregated-futures-only/f_year_2026.txt | tail -3
```

- 报告期 = **每周二**持仓；CFTC **每周五**发布。例：7/1（周三）运行时，官网最新通常为 **6/23（周二）**；**6/30** 期要等 **7/4（周五）** 才入库。
- 直连失败时**可**退回本仓镜像，但须在报告 §0 标注 **「S 截至 YYYY-MM-DD，未同步官网」**——不得假装已更新。
- `publicreporting.cftc.gov` Socrata API 在受限环境常返回 403/SSL，**不作为主路径**。

### 步骤 2 — 解析为 CSV

```bash
# 黄金 088691
node research/analysis/scripts/extract_cot_disagg.mjs
# 白银 084691
node research/analysis/scripts/extract_cot_disagg.mjs --code 084691 --out research/analysis/silver_cot_disagg_2024_2026.csv
# 或无 Node 时用 Python（两者等价，均读镜像）
python research/analysis/scripts/extract_cot_disagg.py
```

- 黄金 `088691`，白银 `084691`，报告类型必须是 **Disaggregated Futures Only**（非 Legacy、非 TFF）。

**步骤 2 验真（必做）**：脚本 stdout 会打印 `Latest: YYYY-MM-DD`——必须与步骤 1 中 `grep` 看到的最近日期一致；不一致则停止，回到步骤 1 检查 `f_year_2026.txt` 是否已覆盖。

### 步骤 3 — 生成分析快照 + 报告

```bash
node research/analysis/scripts/run_gold_a_report.mjs   # → a_report_snapshot_<date>.json
# §A 各模块独立脚本（按需）
python research/analysis/scripts/a1_a2_cot_percentile.py
python research/analysis/scripts/a3_max_pain.py
python research/analysis/scripts/a4_iv_skew.py
python research/analysis/scripts/a5_a6_vrp_safehaven.py
```

### 步骤 2.5 — 期权链自动取数（Barchart core-api，2026-06-12 验证可用）

CME 官方接口直连超时（Akamai），Barchart 页面表格对匿名用户不渲染，但其内部 API 可用。流程（需浏览器自动化，在 barchart.com 页面上下文内执行）：

1. 用浏览器打开任意 Barchart 期权页（如 `barchart.com/futures/quotes/GCQ26/options/jul-26`），目的是拿到会话 cookie 与 `XSRF-TOKEN`。
2. 在页面上下文 fetch（带 `x-xsrf-token` 头 + `credentials: 'include'`）：

```
/proxies/core-api/v1/quotes/get?symbol=<期权月符号>&list=futures.options
  &fields=strike,lastPrice,priceChange,bidPrice,askPrice,volume,openInterest,premium,tradeTime,optionType,symbol,impliedVolatility,delta,gamma,theta,vega
  &groupBy=optionType&orderBy=strike&orderDir=asc&raw=1
```

3. 期权月符号用**期货月份风格**：金 7 月期权 = `GCN26`（行权入 GCQ26），银 7 月 = `SIN26`。
4. 响应 `data.Call[]` / `data.Put[]` 转 CSV 落 `research/data/comex/<合约>-options/<合约>-options-monthly-exp-<到期日>-allstrikes-intraday-<交易日>.csv`。
5. **必做验证**：CSV 汇总 OI 对照页面 totals；Black-76 平价反推 F 对照期货报价（脚本自带）。
6. `impliedVolatility` 列匿名接口**不回传**（空列）→ 用 `research/analysis/scripts/a4_iv_from_prices.mjs` 从 bid/ask/last 反推（Black-76），需传入期货现价与到期日。

已知陷阱：`options/get?underlyingSymbol=...` 端点返回的是**股票指数期权**（XSP/SPX 等），不是期货期权，勿用；行情延迟 10–15 分钟，等级 M。

### 步骤 4 — 落地

- 把数值写进新的 `research/analysis/<品种>_<日期>_comprehensive.md`（骨架见 framework §4）。
- 更新 `research/analysis/README.md` 索引行。

---

## 3. 已知陷阱（踩过的坑，必读）

| 陷阱 | 现象 | 处置 |
|---|---|---|
| **COT 镜像过期** | 只跑 `extract_cot_disagg.*` 不 curl ZIP → CSV 静默旧数周 | **步骤 1 强制前置**；步骤 2 核对 `Latest:` 与 `grep` 日期 |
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
