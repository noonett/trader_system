#!/usr/bin/env python3
"""§A.5 VRP（VIX 代理 GVZ）+ §A.6 黄金避险属性（Baur & Lucey 2010）"""

import csv
import statistics
import math
from datetime import datetime


def load_vix():
    rows = []
    with open('/workspace/research/data/datasets-mirror/vix-daily.csv', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    'date': r['DATE'],
                    'close': float(r['CLOSE']),
                })
            except (ValueError, KeyError):
                continue
    return rows


def load_au_futures():
    rows = []
    with open('/workspace/research/data/teofiloxyz-mirror/AU_FUTURES.csv', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    'date': r['date'],
                    'close': float(r['close']),
                })
            except (ValueError, KeyError):
                continue
    return rows


def load_sp500_monthly():
    rows = []
    with open('/workspace/research/data/datasets-mirror/sp500.csv', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    'date': r['Date'],
                    'close': float(r['SP500']),
                })
            except (ValueError, KeyError):
                continue
    return rows


def load_gold_monthly():
    rows = []
    with open('/workspace/research/data/datasets-mirror/gold-prices-monthly.csv', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    'date': r['Date'],
                    'price': float(r['Price']),
                })
            except (ValueError, KeyError):
                continue
    return rows


def load_us10y_monthly():
    rows = []
    with open('/workspace/research/data/datasets-mirror/us10y-monthly.csv', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    'date': r['Date'],
                    'rate': float(r['Rate']),
                })
            except (ValueError, KeyError):
                continue
    return rows


def percentile_rank(series, value):
    n = len(series)
    less = sum(1 for x in series if x < value)
    equal = sum(1 for x in series if x == value)
    return (less + 0.5 * equal) / n * 100


def realized_vol_30d(closes):
    """30-day annualized realized vol from a list of daily closes (last N+1 days)."""
    if len(closes) < 31:
        return None
    rets = []
    for i in range(1, 31):
        rets.append(math.log(closes[i] / closes[i-1]))
    sd = statistics.pstdev(rets)
    return sd * math.sqrt(252) * 100  # %


def pearson(xs, ys):
    n = len(xs)
    mx = sum(xs)/n
    my = sum(ys)/n
    num = sum((x-mx)*(y-my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x-mx)**2 for x in xs))
    dy = math.sqrt(sum((y-my)**2 for y in ys))
    return num/(dx*dy) if dx*dy else float('nan')


# ===== §A.5 VRP =====
print('=' * 80)
print('§A.5  Variance Risk Premium 分析（VIX 代理 GVZ，U 级降级）')
print('=' * 80)

vix = load_vix()
print(f'VIX 日度: {len(vix)} 行，{vix[0]["date"]} → {vix[-1]["date"]}')

vix_closes = [r['close'] for r in vix]
cur_vix = vix[-1]['close']
print(f'\n当前 VIX 收盘 (2026-05-22): {cur_vix:.2f}')
print(f'历史中位: {statistics.median(vix_closes):.2f}')
print(f'历史均值: {statistics.mean(vix_closes):.2f}')
print(f'历史最低: {min(vix_closes):.2f}')
print(f'历史最高: {max(vix_closes):.2f}')
print(f'当前 VIX 在 {len(vix_closes)} 个日度收盘中第 {percentile_rank(vix_closes, cur_vix):.1f} 百分位')

# 30天 RV
au = load_au_futures()
au_closes_recent = [r['close'] for r in au[-31:]]
rv_30d_2024 = realized_vol_30d(au_closes_recent)
print(f'\n黄金期货 30 日年化已实现波动率（数据截至 {au[-1]["date"]}）: {rv_30d_2024:.2f}%')
print('诚实标记 (U 级)：用 2024-05 数据的 RV 不能代表当前；缺 2024-05~2026-05 日度黄金期货数据')

# CME CVOL 5/22 = 22.96（用户截图）
cme_cvol = 22.96
print(f'\nCME 黄金 CVOL (5/22 实测，用户截图 S 级): {cme_cvol:.2f}')
print(f'CME CVOL 是黄金期权 IV，与 VIX (SP500 IV) 不可直接比较。')
print(f'VRP（黄金）需要 GVZ - 黄金 RV，由于 GVZ 数据缺失，本节仅能给方向性陈述。')

# ===== §A.6 黄金避险属性 =====
print()
print('=' * 80)
print('§A.6  黄金避险属性条件验证（Baur & Lucey 2010）')
print('=' * 80)

# 黄金月度
gold_m = load_gold_monthly()
sp500_m = load_sp500_monthly()
us10y_m = load_us10y_monthly()

# Normalize all date keys to YYYY-MM
def ym(s):
    return s[:7]

gold_m = [r for r in gold_m if ym(r['date']) >= '2000-01']
sp500_m = [r for r in sp500_m if ym(r['date']) >= '2000-01']
us10y_m = [r for r in us10y_m if ym(r['date']) >= '2000-01']

gold_idx = {ym(r['date']): r['price'] for r in gold_m}
sp500_idx = {ym(r['date']): r['close'] for r in sp500_m}
us10y_idx = {ym(r['date']): r['rate'] for r in us10y_m}

# 公共日期
common = sorted(set(gold_idx) & set(sp500_idx) & set(us10y_idx))
print(f'\n公共月份: {len(common)} 个（{common[0]} → {common[-1]}）')

# 月度收益
def returns(closes):
    return [(closes[i] - closes[i-1])/closes[i-1] for i in range(1, len(closes))]

gold_series = [gold_idx[d] for d in common]
sp500_series = [sp500_idx[d] for d in common]
us10y_series = [us10y_idx[d] for d in common]  # 收益率是水平不是收益

gold_ret = returns(gold_series)
sp500_ret = returns(sp500_series)
us10y_diff = [us10y_series[i] - us10y_series[i-1] for i in range(1, len(us10y_series))]  # 利率水平变化

print('\n=== 长期月度相关系数 (2000-2026) ===')
print(f"  Gold 收益 vs S&P500 收益: {pearson(gold_ret, sp500_ret):+.3f}")
print(f"  Gold 收益 vs US10Y 利率变化: {pearson(gold_ret, us10y_diff):+.3f}")

# 滚动相关：最近 36 个月
print('\n=== 滚动 36 月相关系数（最近 5 年）===')
print(f"{'终止月':>10} {'corr(Gold,SPX)':>17} {'corr(Gold,10Y)':>17}")
window = 36
for i in range(len(gold_ret) - 1, len(gold_ret) - 60, -12):
    if i - window < 0:
        break
    win_gold = gold_ret[i-window+1:i+1]
    win_spx = sp500_ret[i-window+1:i+1]
    win_10y = us10y_diff[i-window+1:i+1]
    print(f"{common[i+1]:>10}  {pearson(win_gold, win_spx):>+15.3f}    {pearson(win_gold, win_10y):>+15.3f}")

# 当前金价位置
print('\n=== 当前金价历史位置（2000-2026 月度）===')
print(f'最近 3 个月: {common[-3:]} = {gold_series[-3:]}')
print(f'当前金价（2026-03 月度）: ${gold_series[-1]:.2f}')
print(f'历史中位: ${statistics.median(gold_series):.2f}')
print(f'历史最高: ${max(gold_series):.2f}')
print(f'当前在 {len(gold_series)} 个月度数据中第 {percentile_rank(gold_series, gold_series[-1]):.1f} 百分位')

print('\n=== 当前 SPX 历史位置 ===')
print(f'当前 SPX（2026-05）: {sp500_series[-1]:.2f}')
print(f'历史最高: {max(sp500_series):.2f}')
print(f'当前在第 {percentile_rank(sp500_series, sp500_series[-1]):.1f} 百分位')

print('\n=== 当前 US 10Y 历史位置 ===')
print(f'当前 US10Y（2026-03）: {us10y_series[-1]:.2f}%')
print(f'历史中位: {statistics.median(us10y_series):.2f}%')
print(f'当前在第 {percentile_rank(us10y_series, us10y_series[-1]):.1f} 百分位')
