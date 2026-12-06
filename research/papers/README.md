# 验证用论文 PDF — 引用台账

> α 分析引用的学术文献**一手 PDF**。每条标注核验状态（S = 本会话已拉 PDF/摘要逐页核，引用可升 S）。
> 方法论用途见 [knowledge/alpha/crowding_and_divergence.md](../../knowledge/alpha/crowding_and_divergence.md) §4。

| 文件 | 完整引用 | 核验到的关键事实 | 等级 |
|---|---|---|---|
| `greenwood_thesmar_2011_stock_price_fragility.pdf` | Greenwood, R. & Thesmar, D. (2011). Stock Price Fragility. *JFE* 102(3):471–490. | fragility \(G=W'\Omega W\)＝持仓集中×流动性需求方差/相关；显著预测波动率（单变量 R²≈8%） | **S** |
| `thurner_farmer_geanakoplos_2012_leverage_fat_tails.pdf` | Thurner, S., Farmer, J.D. & Geanakoplos, J. (2012). Leverage Causes Fat Tails and Clustered Volatility. *Quantitative Finance* 12(5):695–707.（核的是 arXiv:0908.1555v2 同内容预印本） | 杠杆+追保→被迫抛售，常"所有基金同时"发生→非线性反馈→肥尾/波动聚集/崩盘，**内生** | **S** |
| `tetlock_2011_stale_information.pdf` | Tetlock, P.C. (2011). All the News That's Fit to Reprint: Do Investors React to Stale Information? *RFS* 24(5):1481–1512. | 陈旧度=与前10条新闻文本相似度；陈旧新闻当日反应次周反转差 26bps；个人交易越多反转越大 | **S** |
| `da_engelberg_gao_2011_in_search_of_attention.pdf` | Da, Z., Engelberg, J. & Gao, P. (2011). In Search of Attention. *JF* 66(5):1461–1499. | Google SVI=散户注意力；ASVI↑→两周 +30bps→年内几乎完全反转（价格压力假说） | **S** |

**待补**：Stein (2009) *Presidential Address: Sophisticated Investors and Market Efficiency*, JF 64(4):1517–1548 —— 引用/摘要已逐字核（crowding + leverage fire-sale externality），全文 PDF 待下载（Harvard SPA 页 curl 取不到二进制，需浏览器下载）。
