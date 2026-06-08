#!/usr/bin/env python3
"""§A.4 — IV Skew / Smile 分析（Bollen & Whaley 2004 JF）

理论：Put 端 IV 高于 Call 端（负 Skew）说明机构对下行风险的边际定价更高。
"""

import csv


def main():
    rows = []
    with open('/workspace/research/data/comex/gcm26-options/gcm26-volatility-greeks-ocr-2026-05-24.csv', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            try:
                rows.append({
                    'strike': float(r['Strike']),
                    'type': r['Type'],
                    'iv': float(r['IV_pct']),
                    'delta': float(r['Delta']),
                })
            except (ValueError, KeyError):
                continue
    
    print(f'载入 {len(rows)} 行')
    
    # Per-strike: Call IV vs Put IV
    by_strike = {}
    for r in rows:
        by_strike.setdefault(r['strike'], {})
        by_strike[r['strike']][r['type']] = r['iv']
    
    # ATM region
    print('\n=== ATM ±100 strike IV ===')
    print(f"{'Strike':>8} {'Call IV':>10} {'Put IV':>10} {'Diff(P-C)':>12}")
    for s in sorted(by_strike.keys()):
        if 4420 <= s <= 4620:
            d = by_strike[s]
            cv = d.get('Call', None)
            pv = d.get('Put', None)
            if cv is not None and pv is not None:
                print(f"{s:>8.0f} {cv:>10.2f}% {pv:>10.2f}% {pv-cv:>+11.2f}%")
            elif cv is not None:
                print(f"{s:>8.0f} {cv:>10.2f}%       N/A      —")
            elif pv is not None:
                print(f"{s:>8.0f}       N/A {pv:>10.2f}%      —")
    
    # Find ATM (lowest IV)
    print('\n=== IV Smile 谷底（ATM 实际位置）===')
    valid = [(s, d) for s, d in by_strike.items() if 'Call' in d and 'Put' in d and 4400 <= s <= 4700]
    valid.sort(key=lambda x: (x[1]['Call'] + x[1]['Put']) / 2)
    for s, d in valid[:5]:
        avg_iv = (d['Call'] + d['Put']) / 2
        print(f'  Strike={s:.0f}  AvgIV={avg_iv:.2f}%')
    
    # 25-delta skew
    print('\n=== 25-Delta Skew（机构常用）===')
    # 找 |delta| ≈ 0.25 的 Put 与 Call
    calls = [r for r in rows if r['type'] == 'Call']
    puts = [r for r in rows if r['type'] == 'Put']
    c25 = min(calls, key=lambda r: abs(abs(r['delta']) - 0.25))
    p25 = min(puts, key=lambda r: abs(abs(r['delta']) - 0.25))
    print(f"25Δ Call: Strike={c25['strike']:.0f}, IV={c25['iv']:.2f}%, Δ={c25['delta']:+.4f}")
    print(f"25Δ Put:  Strike={p25['strike']:.0f}, IV={p25['iv']:.2f}%, Δ={p25['delta']:+.4f}")
    skew_25d = p25['iv'] - c25['iv']
    print(f"25Δ Risk Reversal (Put IV - Call IV) = {skew_25d:+.2f}%")
    print(f"  正值 = Put 贵 = 看跌偏向；负值 = Call 贵 = 看涨偏向")
    
    # 10-delta skew
    print('\n=== 10-Delta Skew ===')
    c10 = min(calls, key=lambda r: abs(abs(r['delta']) - 0.10))
    p10 = min(puts, key=lambda r: abs(abs(r['delta']) - 0.10))
    print(f"10Δ Call: Strike={c10['strike']:.0f}, IV={c10['iv']:.2f}%, Δ={c10['delta']:+.4f}")
    print(f"10Δ Put:  Strike={p10['strike']:.0f}, IV={p10['iv']:.2f}%, Δ={p10['delta']:+.4f}")
    skew_10d = p10['iv'] - c10['iv']
    print(f"10Δ Risk Reversal = {skew_10d:+.2f}%")
    
    # 拟合 Smile 的下行/上行 wing 斜率
    print('\n=== IV Smile Wings 斜率 ===')
    atm = 4520  # 用一个 ATM 锚点
    # 下行翼：ATM-200 到 ATM
    down_calls = [(r['strike'], r['iv']) for r in calls if atm - 200 <= r['strike'] < atm]
    up_calls = [(r['strike'], r['iv']) for r in calls if atm < r['strike'] <= atm + 200]
    down_puts = [(r['strike'], r['iv']) for r in puts if atm - 200 <= r['strike'] < atm]
    up_puts = [(r['strike'], r['iv']) for r in puts if atm < r['strike'] <= atm + 200]
    
    def slope(pts):
        if len(pts) < 2:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        n = len(xs)
        mx = sum(xs)/n
        my = sum(ys)/n
        num = sum((x-mx)*(y-my) for x, y in zip(xs, ys))
        den = sum((x-mx)**2 for x in xs)
        return num/den if den else None
    
    sd_call = slope(down_calls)
    su_call = slope(up_calls)
    sd_put = slope(down_puts)
    su_put = slope(up_puts)
    
    print(f"Calls 下行翼斜率 (4320~4520): {sd_call*100:.3f} IV%/100点  (n={len(down_calls)})")
    print(f"Calls 上行翼斜率 (4520~4720): {su_call*100:.3f} IV%/100点  (n={len(up_calls)})")
    print(f"Puts  下行翼斜率 (4320~4520): {sd_put*100:.3f} IV%/100点  (n={len(down_puts)})")
    print(f"Puts  上行翼斜率 (4520~4720): {su_put*100:.3f} IV%/100点  (n={len(up_puts)})")
    
    # 综合结论
    print('\n=== 综合 ===')
    print('诚实标记（U 级）：本分析为单日截面，无历史时序对比；')
    print('Bollen & Whaley (2004) 原理论说"Skew 形态由 net buying pressure 决定"。')


if __name__ == '__main__':
    main()
