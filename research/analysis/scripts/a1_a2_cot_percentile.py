#!/usr/bin/env python3
"""§A.1 + §A.2 — COT 持仓时序、净持仓、百分位、z-score 分析

理论基础：
- A.1 Bessembinder (1992) RFS: hedging pressure
- A.2 Wang (2001) JFM: speculator overreaction (反向指标)

数据：125 周（2024-01-02 → 2026-05-19）
诚实标记（U 级）：125 周窗口对学术常用 5+ 年窗口偏小；百分位估计的置信区间会较宽。
"""

import csv
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # research/
DEFAULT_CSV = ROOT / 'analysis' / 'gold_cot_disagg_2024_2026.csv'

ROW_DATE = 'date'
COLS = {
    'OI': 'Open_Interest_All',
    'PM_L': 'Prod_Merc_Positions_Long_All',
    'PM_S': 'Prod_Merc_Positions_Short_All',
    'SD_L': 'Swap_Positions_Long_All',
    'SD_S': 'Swap__Positions_Short_All',
    'SD_SP': 'Swap__Positions_Spread_All',
    'MM_L': 'M_Money_Positions_Long_All',
    'MM_S': 'M_Money_Positions_Short_All',
    'MM_SP': 'M_Money_Positions_Spread_All',
    'OR_L': 'Other_Rept_Positions_Long_All',
    'OR_S': 'Other_Rept_Positions_Short_All',
    'OR_SP': 'Other_Rept_Positions_Spread_All',
    'NR_L': 'NonRept_Positions_Long_All',
    'NR_S': 'NonRept_Positions_Short_All',
}


def load_rows(p=None):
    p = Path(p) if p else DEFAULT_CSV
    rows = []
    with open(p, encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            parsed = {'date': r['date']}
            for k, col in COLS.items():
                parsed[k] = int(r[col])
            # Derived nets
            parsed['MM_net'] = parsed['MM_L'] - parsed['MM_S']
            parsed['SD_net'] = parsed['SD_L'] - parsed['SD_S']
            parsed['PM_net'] = parsed['PM_L'] - parsed['PM_S']
            parsed['OR_net'] = parsed['OR_L'] - parsed['OR_S']
            parsed['NR_net'] = parsed['NR_L'] - parsed['NR_S']
            # Legacy reconciliation
            parsed['NC_net'] = parsed['MM_net'] + parsed['OR_net']  # Non-commercial = Managed Money + Other Reportable
            parsed['Comm_net'] = parsed['PM_net'] + parsed['SD_net']  # Commercial = PM + Swap Dealer
            rows.append(parsed)
    return rows


def percentile_rank(series, value):
    """% of series strictly less than value, in [0,100]."""
    n = len(series)
    less = sum(1 for x in series if x < value)
    equal = sum(1 for x in series if x == value)
    # mid-rank for ties
    return (less + 0.5 * equal) / n * 100


def zscore(series, value):
    mu = statistics.mean(series)
    sigma = statistics.pstdev(series)
    return (value - mu) / sigma if sigma > 0 else float('nan')


def main():
    import argparse
    ap = argparse.ArgumentParser(description='A.1/A.2 COT 持仓百分位（默认读本仓 CSV）')
    ap.add_argument('--csv', default=str(DEFAULT_CSV), help='COT disagg CSV 路径')
    ap.add_argument('--label', default='GOLD 088691', help='输出标题')
    args = ap.parse_args()
    rows = load_rows(args.csv)
    print('[' + args.label + ']')
    print(f"载入 {len(rows)} 周（{rows[0]['date']} → {rows[-1]['date']}）\n")
    
    current = rows[-1]
    prior = rows[-2]
    last_4w_avg_mm = statistics.mean([r['MM_net'] for r in rows[-4:]])
    
    # 各类别净持仓序列
    series = {
        'MM_net': [r['MM_net'] for r in rows],
        'SD_net': [r['SD_net'] for r in rows],
        'PM_net': [r['PM_net'] for r in rows],
        'OR_net': [r['OR_net'] for r in rows],
        'NR_net': [r['NR_net'] for r in rows],
        'NC_net': [r['NC_net'] for r in rows],
        'Comm_net': [r['Comm_net'] for r in rows],
        'OI': [r['OI'] for r in rows],
    }
    
    print(f"{'类别':<12} {'当前值':>10} {'周变化':>8} {'4w均':>10} "
          f"{'最小':>10} {'中位':>10} {'最大':>10} {'当前百分位%':>12} {'z-score':>8}")
    print('-' * 110)
    
    for key in ['MM_net', 'SD_net', 'PM_net', 'OR_net', 'NR_net', 'NC_net', 'Comm_net', 'OI']:
        s = series[key]
        cur = current[key]
        chg = cur - prior[key]
        avg4w = statistics.mean([r[key] for r in rows[-4:]])
        mn = min(s)
        med = statistics.median(s)
        mx = max(s)
        pct = percentile_rank(s, cur)
        z = zscore(s, cur)
        print(f"{key:<12} {cur:>10,} {chg:>+8,} {avg4w:>10,.0f} "
              f"{mn:>10,} {med:>10,.0f} {mx:>10,} {pct:>11.1f}% {z:>+8.2f}")
    
    print()
    print('=== 极值历史时点对照（找过去 125 周里 MM 净多与当前最相似的 5 周）===')
    cur_mm = current['MM_net']
    sorted_by_close = sorted(rows[:-1], key=lambda r: abs(r['MM_net'] - cur_mm))
    print(f"当前 MM 净多 = {cur_mm:,}")
    for r in sorted_by_close[:5]:
        print(f"  {r['date']}  MM_net={r['MM_net']:>7,}  SD_net={r['SD_net']:>+7,}  OI={r['OI']:>7,}")
    
    print()
    print('=== MM 净多历史极值 ===')
    top5_high = sorted(rows, key=lambda r: -r['MM_net'])[:5]
    print('Top 5 高位：')
    for r in top5_high:
        print(f"  {r['date']}  MM_net={r['MM_net']:>7,}  SD_net={r['SD_net']:>+7,}  OI={r['OI']:>7,}")
    bot5 = sorted(rows, key=lambda r: r['MM_net'])[:5]
    print('Bottom 5 低位：')
    for r in bot5:
        print(f"  {r['date']}  MM_net={r['MM_net']:>7,}  SD_net={r['SD_net']:>+7,}  OI={r['OI']:>7,}")
    
    print()
    print('=== Swap Dealer 净空历史极值（套保压力指示）===')
    sd_top5_short = sorted(rows, key=lambda r: r['SD_net'])[:5]
    print('Top 5 最空（最强套保压力）：')
    for r in sd_top5_short:
        print(f"  {r['date']}  SD_net={r['SD_net']:>+7,}  MM_net={r['MM_net']:>7,}")
    sd_bot5_short = sorted(rows, key=lambda r: -r['SD_net'])[:5]
    print('Bottom 5 最不空（最弱套保压力）：')
    for r in sd_bot5_short:
        print(f"  {r['date']}  SD_net={r['SD_net']:>+7,}  MM_net={r['MM_net']:>7,}")
    
    # 趋势：最近 4 周持仓变化
    print()
    print('=== 最近 4 周持仓动量 ===')
    print(f"{'日期':<12} {'MM_net':>10} {'ΔMM':>8} {'SD_net':>10} {'ΔSD':>8} {'OI':>8} {'ΔOI':>8}")
    for i in range(-4, 0):
        r = rows[i]
        prv = rows[i-1] if i > -len(rows) else None
        if prv:
            print(f"{r['date']:<12} {r['MM_net']:>10,} {r['MM_net']-prv['MM_net']:>+8,} "
                  f"{r['SD_net']:>10,} {r['SD_net']-prv['SD_net']:>+8,} "
                  f"{r['OI']:>8,} {r['OI']-prv['OI']:>+8,}")


if __name__ == '__main__':
    main()
