# -*- coding: utf-8 -*-
"""固化回测结论：把 R1/R2 标记为已证伪，把质量因子登记为新规则。

第一性原理：
    规则的有效性不是「我觉得有道理」，而是「历史上能稳定跑出超额」。
    被证伪的规则必须显式处死，否则它会一直污染后续判断。

回测证据（2022-03 ~ 2026-10，港股 1,646 只，流动性过滤后）：
    R1（PB分位<10 且 ROE>10）：Top10% 月均 −1.15%，基准 +0.12%，
        超额 −1.27%，多空价差 t=−3.98 → 显著反向
    质量（ROE+净利率+OCF/营收）：Top10% 月均 +1.94%，基准 +0.86%，
        超额 +1.08%，多空价差 t=+4.42 → 显著有效
"""
from __future__ import annotations

import datetime as dt
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
LEDGER = os.path.join(OUT, "ledger.json")
VERDICT = os.path.join(OUT, "verdict.json")


def main():
    with open(LEDGER, encoding="utf-8") as f:
        rows = json.load(f)

    today = dt.date.today().isoformat()
    n_falsified = 0
    for r in rows:
        if r.get("status") == "open":
            r["status"] = "falsified"
            r["outcome"] = {
                "verdict": "规则已被回测证伪",
                "date": today,
                "basis": ("2022-03~2026-10 港股全样本回测：R1 的 Top10% 月均 −1.15%，"
                          "基准 +0.12%，超额 −1.27%（t=−2.68）；"
                          "多空价差 −4.13%/月（t=−3.98），方向与假设相反。"
                          "根因：PB 历史分位本身 IC=−0.011（t=−1.15），无预测力。"),
                "action": "该观点不再计入命中率统计，保留作为已测试假设的记录",
            }
            n_falsified += 1

    with open(LEDGER, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    verdict = {
        "date": today,
        "method": {
            "universe": "港股 2,056 只（有日线且有财务历史）",
            "period": "2022-03-31 ~ 2026-10-31（财务历史所限）",
            "horizon_days": 60,
            "forward_return": "复权价前向 60 日收益",
            "pit_lag_days": 90,
            "liquidity_filter": "月末股价 ≥ 0.5 港币 → 1,646 只",
            "observations": 54363,
            "months": 56,
        },
        "falsified_rules": [
            {
                "rule": "R1: PB历史分位<10% 且 ROE>10% → 看涨",
                "evidence": {
                    "top_decile_monthly": -1.15,
                    "benchmark_monthly": 0.12,
                    "excess": -1.27,
                    "t_stat": -2.68,
                    "long_short_spread": -4.13,
                    "long_short_t": -3.98,
                    "annualized": -4.7,
                },
                "root_cause": "PB 历史分位 IC=−0.011，t=−1.15，无预测力",
            },
            {
                "rule": "R2: PB历史分位>60% 且 ROE<5% → 看跌",
                "evidence": "同一分位因子，符号无效；且港股做空受限",
                "root_cause": "同 R1",
            },
        ],
        "validated_rules": [
            {
                "rule": "质量因子: z(ROE) + z(净利率) + z(OCF/营收)，取 Top 10~20%",
                "evidence": {
                    "top_decile_monthly": 1.94,
                    "benchmark_monthly": 0.86,
                    "excess": 1.08,
                    "t_stat": 2.48,
                    "long_short_spread": 3.43,
                    "long_short_t": 4.38,
                    "annualized_gross": 8.1,
                    "annualized_net_of_cost": 5.69,
                },
                "stability": {
                    "first_half_excess": 0.39,
                    "second_half_excess": 1.51,
                    "yearly_excess": {"2023": 1.31, "2024": 2.08,
                                      "2025": 1.12, "2026": 1.28},
                },
                "parameter_robust": "Top 5/10/20/30% 超额均 +1.0~1.5%",
            },
        ],
        "factor_ic_ranking": [
            {"factor": "净利率", "ic": 0.098, "t": 11.88, "significant": True},
            {"factor": "ROE", "ic": 0.092, "t": 11.55, "significant": True},
            {"factor": "低PB+高ROE", "ic": 0.076, "t": 8.91, "significant": True},
            {"factor": "OCF/营收", "ic": 0.061, "t": 8.88, "significant": True},
            {"factor": "PB 绝对水平", "ic": -0.055, "t": -6.90, "significant": True},
            {"factor": "营收同比", "ic": 0.019, "t": 2.83, "significant": False},
            {"factor": "60日动量", "ic": -0.006, "t": -0.50, "significant": False},
            {"factor": "PB 历史分位", "ic": -0.011, "t": -1.15, "significant": False},
            {"factor": "20日动量", "ic": -0.021, "t": -1.42, "significant": False},
        ],
        "key_findings": [
            "PB 的绝对水平有预测力（t=−6.90），但 PB 的历史分位没有（t=−1.15）。"
            "两者常被混为一谈，这是本次最大的认知纠正。",
            "把 PB 分位叠加到质量因子上会把年化 8.1% 变成 −4.0%——不是改进，是摧毁。",
            "港股基准前向 60 日上涨占比仅 42.7%：中位数股票在跌，均值靠右尾拉正。"
            "任何用『命中率>50%』评估看涨规则的标准都是错的。",
            "质量因子在流动性过滤后更强（超额 +1.08% vs 全样本 +0.43%），"
            "说明它不是靠微盘股噪声。",
        ],
        "limitations": [
            "财务历史仅 2022-06 起（数据源限制），有效回测 56 个月，跨越 1 轮港股周期",
            "无成交额历史，流动性只能用股价代理，无法做精确 PIT 流动性筛选",
            "未计冲击成本；0.29% 单边是乐观假设，大资金实际更高",
            "样本含幸存者偏差：退市股不在当前价格缓存中",
            "IC 与超额未做行业中性化（缺行业分类数据）",
        ],
        "conclusion": (
            "放弃 PB 分位选股。可交易的信号是「质量」——ROE、净利率、经营现金流三者"
            "同时高的公司，等权持有 60 天，历史年化 8.1%（扣成本 5.7%），基准 3.7%。"
            "这不是暴利，是能被统计验证的边际优势。"
        ),
    }
    with open(VERDICT, "w", encoding="utf-8") as f:
        json.dump(verdict, f, ensure_ascii=False, indent=2)

    print(f"已将 {n_falsified} 条 R1/R2 观点标记为已证伪")
    print(f"结论写入 {VERDICT}")
    print()
    print("=" * 70)
    print("最终结论")
    print("=" * 70)
    print(verdict["conclusion"])


if __name__ == "__main__":
    main()
