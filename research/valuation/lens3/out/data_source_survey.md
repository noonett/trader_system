# 港股权证数据源调研（完整清单）

**调研日期**：2026-12-06
**目的**：确认能否突破「12 个月历史」与「无买卖盘」两个限制
**结论**：免费渠道已穷尽，两个限制都无法突破。

---

## 一、实测可用的源（5 个）

| 源 | 端点 | 能拿到什么 | 限制 |
|---|---|---|---|
| **港交所月度包** | `hkex.com.hk/eng/dwrc/download/{MM}.zip` | 每日每权证：IV、收市价、最高最低、Delta、街货量、占总发行额%、发行商买卖量价、行使价、换股比率、到期日、上市日、除牌日 | **仅 2026 年 12 个月**；含已退市权证（8,142 只） |
| 港交所单只查询 | `dmhistory.asp` → `dnresult.asp` | 单只权证的日度记录 | 页面明示 `Max. of past 12 months` |
| **东财 push2** | `push2.eastmoney.com/api/qt/stock/get?secid=116.{code}` | 实时价、成交量、成交额、名称 | 仅当前快照 |
| **东财 push2his** | `push2his.eastmoney.com/api/qt/stock/kline/get` | 日 K（开高低收量额），可回溯至上市日 | **只服务仍在交易的权证**；已退市 8,015 只全部无数据 |
| 腾讯行情 | `qt.gtimg.cn/q=hk{code}` | 78 字段：价格、成交、行使价、比率、Delta、有效杠杆、到期日 | **无买卖盘**（[9][10][11] 是价格与 0） |

### 1.1 东财能补多少历史？

抽样发现：随机 40 只在交易权证中，**35 只 2026 年上市、2 只 2025 年**。

**原因**：港股权证寿命通常 6–12 个月。2024 年上市的到 2026 年已到期。

**唯一有长历史的是 2028 年到期的少数（约 5%）：**

| 权证 | 上市 | 东财条数 |
|---|---|---|
| 22235 | 2023-12-27 | 687 |
| 22254 | 2023-12-28 | 704 |
| 22628 | 2024-01-11 | 682 |
| 24878 | 2024-05-07 | 570 |

**所以东财的「3 年历史」只对极少数长寿权证有效，不能解决样本期问题。**

---

## 二、实测失败的源（11 个）

| 源 | 尝试方式 | 结果 |
|---|---|---|
| 港交所归档 | `2025/12.zip`、`archive/2025/12.zip`、`202512.zip`、`old/...`、`stat/dmstat/day/dw2025.zip` | **全部 403** |
| **Wayback Machine** | CDX 索引查 `01.zip` | **只有 1 个快照：2010-12-02**。之后的年份没被抓取 |
| **AkShare** | 遍历全部函数名 | **无任何港股权证函数**。`stock_hk_*` 全是股票/指数/基金 |
| AAStocks | `/tc/stocks/warrants/`、`.../quote/14444`、`/api/quote` | 三种路径都返回**同一个 34KB 页面**（SPA 外壳），无可用 API |
| 法兴权证 | `hk.warrants.com/en/warrant/14444` | **404** |
| 瑞银权证 | `ubs.com/hk/en/warrants.html` | **403** |
| 新浪港股 | `hq.sinajs.cn/list=hk14444` | **403** |
| 雪球 | `stock.xueqiu.com/v5/stock/quote.json`、`.../chart/kline.json` | **400**（需 cookie/token） |
| 同花顺 | `d.10jqka.com.cn/v6/line/hk_14444/01/all.js` | **404** |
| 经济通 ETNet | `etnet.com.hk/www/tc/warrants/warrant.php?code=14444` | **404** |
| Tushare | `api.tushare.pro` | **40101**（需 token） |
| 高盛权证页 | `gswarrants.com.hk/en/warrant/14444` | 200 但 125KB 全是页面外壳，`implied`/`history` 只出现在免责声明和 UI 里，**无嵌入数据** |

---

## 三、没测的（诚实清单）

| 源 | 为什么没测 |
|---|---|
| 富途 / 老虎 OpenAPI | 需要开户并有持仓门槛 |
| Wind / Choice / iFinD | 付费，机构产品 |
| 聚宽 / 米筐 | 需账号；主要覆盖 A 股 |
| HKEX Data Marketplace | 付费；可能有试用但需企业资质 |
| 发行人官网（汇丰/中银/国君/海通/瑞信等） | 每家一个站点，可能各自有 API；**这是最值得再挖的一块** |
| AAStocks 的 XHR 端点 | 需要 JS 逆向，未做 |
| Investing.com / Barchart | 大概率不覆盖港股权证 |
| Bloomberg / Refinitiv | 付费 |

---

## 四、判断

**两个限制的性质不同：**

- **「12 个月历史」**：是港交所的产品限制。免费渠道确实拿不到更早的数据。
  东财能补但只覆盖少数长寿权证；发行人官网可能是唯一剩余机会。

- **「无买卖盘」**：是港股权证的市场结构。发行商报价不一定进入公开行情。
  腾讯 78 字段没有，东财也没有。**这个基本无解。**

**但最关键的一点：**

> **即便两个限制都解决，结论也不会变。**
>
> **信号的多空价差是 +21.5%~+22.0%（涨市 t=7.06、跌市 t=12.22），**
> **而散户无法做空权证——对手方就是发行商。**
>
> **数据问题影响的是「结论有多可信」，不影响「能不能变现」。**

---

## 五、如果要继续，真正该换的是市场

**A 股 ETF 期权（50ETF / 300ETF / 500ETF / 创业板ETF）在 AkShare 里是全套现成的：**

| 函数 | 内容 |
|---|---|
| `option_sse_list_sina` / `option_sse_codes_sina` | 合约列表 |
| `option_sse_daily_sina` | 日线 |
| `option_sse_greeks_sina` | **希腊字母（Delta/Gamma/Vega/Theta）** |
| `option_sse_spot_price_sina` | 标的价格 |
| `option_sse_expire_day_sina` | 到期日 |
| `option_risk_indicator_sse` | 交易所风险指标 |
| `option_finance_sse_underlying` | 标的 |

**关键差别：A 股期权可以做多也可以做空（卖出开仓），
所以「买便宜、卖贵」的多空价差是可以真正收取的。**

**这才是这个信号能变现的市场。**
