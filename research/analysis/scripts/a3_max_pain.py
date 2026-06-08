#!/usr/bin/env python3
"""§A.3 — Max Pain 精确计算（Ni, Pearson, Poteshman 2005 JFE）

理论：到期日临近时，做市商 Delta 对冲会让标的价向"最大痛苦点"收敛。

数据：GCM26 月期权全 strike OI（Barchart 导出 CSV，到期 2026-05-26）
"""

import csv
from pathlib import Path


def load_options(path):
    rows = []
    with open(path, encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            strike_raw = r['Strike']
            # "4,500.00C" 或 "4,500.00P"
            typ = 'C' if strike_raw.endswith('C') else 'P'
            num = strike_raw[:-1].replace(',', '').replace('"', '').strip()
            try:
                strike = float(num)
            except ValueError:
                continue
            try:
                oi = int(r['Open Int'].replace(',', '').strip() or '0')
            except (ValueError, AttributeError):
                oi = 0
            try:
                vol = int(r['Volume'].replace(',', '').strip() or '0')
            except (ValueError, AttributeError):
                vol = 0
            rows.append({'strike': strike, 'type': typ, 'oi': oi, 'volume': vol})
    return rows


def calc_max_pain(rows):
    """For each candidate strike S, compute total cash payout to option holders.
    Calls pay max(S - K, 0) * OI; Puts pay max(K - S, 0) * OI."""
    strikes = sorted(set(r['strike'] for r in rows))
    calls = [r for r in rows if r['type'] == 'C']
    puts = [r for r in rows if r['type'] == 'P']
    
    pain_by_strike = []
    for S in strikes:
        call_loss = sum(max(S - r['strike'], 0) * r['oi'] for r in calls)
        put_loss = sum(max(r['strike'] - S, 0) * r['oi'] for r in puts)
        total = call_loss + put_loss
        pain_by_strike.append((S, call_loss, put_loss, total))
    
    pain_by_strike.sort(key=lambda x: x[3])
    return pain_by_strike


def main():
    rows = load_options('/workspace/research/data/comex/gcm26-options/gcm26-options-monthly-exp-2026-05-26-50strikes-stacked-intraday-2026-05-24.csv')
    
    calls = [r for r in rows if r['type'] == 'C']
    puts = [r for r in rows if r['type'] == 'P']
    
    total_call_oi = sum(r['oi'] for r in calls)
    total_put_oi = sum(r['oi'] for r in puts)
    
    print(f'=== 期权链汇总 ===')
    print(f'Call 行数: {len(calls)}, 总 OI: {total_call_oi:,}')
    print(f'Put  行数: {len(puts)}, 总 OI: {total_put_oi:,}')
    print(f'P/C OI 比: {total_put_oi / total_call_oi:.3f}')
    print(f'Strike 范围: {min(r["strike"] for r in rows):.0f} - {max(r["strike"] for r in rows):.0f}')
    print()
    
    print(f'=== Call OI Top 10 ===')
    for r in sorted(calls, key=lambda x: -x['oi'])[:10]:
        print(f'  {r["strike"]:>8.0f} C  OI={r["oi"]:>6,}  Vol={r["volume"]:>5,}')
    print()
    print(f'=== Put OI Top 10 ===')
    for r in sorted(puts, key=lambda x: -x['oi'])[:10]:
        print(f'  {r["strike"]:>8.0f} P  OI={r["oi"]:>6,}  Vol={r["volume"]:>5,}')
    
    # Combined OI by strike
    print()
    print(f'=== Call+Put Combined OI Top 10 ===')
    by_strike = {}
    for r in rows:
        by_strike.setdefault(r['strike'], {'C': 0, 'P': 0})
        by_strike[r['strike']][r['type']] = r['oi']
    combined = [(s, d['C'], d['P'], d['C']+d['P']) for s, d in by_strike.items()]
    for s, c, p, t in sorted(combined, key=lambda x: -x[3])[:10]:
        print(f'  {s:>8.0f}  C_OI={c:>6,}  P_OI={p:>6,}  Total={t:>6,}')
    
    # Max Pain
    print()
    print(f'=== Max Pain 计算 (1 点 = $100) ===')
    pain = calc_max_pain(rows)
    print(f'Top 10 最低 Pain（即 Max Pain 候选）：')
    print(f"{'Strike':>10} {'Call Loss($M)':>15} {'Put Loss($M)':>15} {'Total Loss($M)':>15}")
    for S, cl, pl, tot in pain[:10]:
        print(f"  {S:>8.0f}  {cl*100/1e6:>13.2f}  {pl*100/1e6:>13.2f}  {tot*100/1e6:>13.2f}")
    
    max_pain_strike = pain[0][0]
    current_price = 4523.2  # GCM26 settlement 2026-05-22
    pin_distance = current_price - max_pain_strike
    pin_pct = pin_distance / max_pain_strike * 100
    
    print()
    print(f'=== Pin Risk 摘要 ===')
    print(f'Max Pain Strike: ${max_pain_strike:,.2f}')
    print(f'当前 GCM26 (5/22 收): ${current_price:,.2f}')
    print(f'偏离: ${pin_distance:+,.2f} ({pin_pct:+.2f}%)')
    print(f'到期日: 2026-05-26 (2 个交易日)')
    
    # Pin Risk: Ni 2005 报告聚类效应通常 ±0.5%-1% 量级
    print()
    print(f'诚实标记 (M级)：Ni 2005 JFE 经济意义量级 ±0.5%-1%')
    print(f'当前偏离 {abs(pin_pct):.2f}%，若 Pin Risk 起作用，未来 2 天倾向向 ${max_pain_strike:.0f} 收敛。')


if __name__ == '__main__':
    main()
