#!/usr/bin/env python3
"""§A.3 — Max Pain 精确计算（Ni, Pearson, Poteshman 2005 JFE）

理论：到期日临近时，做市商 Delta 对冲会让标的价向"最大痛苦点"收敛。

**支持两种 Barchart 导出格式**（v2）：
  A) 旧（stacked）：`Strike` 列形如 "4,500.00C"，配套 `Open Int` / `Volume`
  B) 新（core-api）：`strike` / `optionType` / `openInterest` / `volume`

用法：
  python a3_max_pain.py <csv> --spot 3946.16 --band 0.18 --multiplier 100
  白银乘数为 5000（1 手 = 5000 盎司），黄金为 100。

提示：**P/C OI 比强依赖 --band**。金 10/12 全链 0.394、band 0.18 后 1.590；
银 全链 0.374、band 0.25 后 10.109。**跨期比较必须固定 band，否则不可比。**
"""

import argparse
import csv


def load_options(path):
    """按表头自动识别新旧格式。"""
    rows = []
    with open(path, encoding='utf-8') as f:
        reader = csv.DictReader(f)
        fields = [(x or '').strip() for x in (reader.fieldnames or [])]
        new_fmt = ('strike' in fields) and ('optionType' in fields)

        for r in reader:
            if new_fmt:
                try:
                    strike = float((r.get('strike') or '').strip())
                except ValueError:
                    continue
                typ = 'C' if (r.get('optionType') or '').strip().lower().startswith('c') else 'P'

                def num(key):
                    v = (r.get(key) or '').strip()
                    try:
                        return int(float(v)) if v else 0
                    except ValueError:
                        return 0

                oi, vol = num('openInterest'), num('volume')
            else:
                raw = r.get('Strike') or ''
                typ = 'C' if raw.endswith('C') else 'P'
                s = raw[:-1].replace(',', '').replace('"', '').strip()
                try:
                    strike = float(s)
                except ValueError:
                    continue
                try:
                    oi = int((r.get('Open Int') or '0').replace(',', '').strip() or 0)
                except ValueError:
                    oi = 0
                try:
                    vol = int((r.get('Volume') or '0').replace(',', '').strip() or 0)
                except ValueError:
                    vol = 0
            rows.append({'strike': strike, 'type': typ, 'oi': oi, 'volume': vol})
    return rows


def calc_max_pain(rows):
    """For each candidate strike S, total cash payout to option holders.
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
    ap = argparse.ArgumentParser(description='§A.3 Max Pain（双格式 CSV）')
    ap.add_argument('csv', help='期权链 CSV 路径')
    ap.add_argument('--spot', type=float, default=None, help='标的现价（用于算偏离与 banding）')
    ap.add_argument('--band', type=float, default=None,
                    help='只保留 spot*(1±band) 内的行权价，如 0.18。不给则全链（易被深度 ITM 主导）')
    ap.add_argument('--multiplier', type=int, default=100, help='合约乘数：黄金 100，白银 5000')
    args = ap.parse_args()

    rows = load_options(args.csv)
    if args.band and args.spot:
        lo, hi = args.spot * (1 - args.band), args.spot * (1 + args.band)
        rows = [r for r in rows if lo <= r['strike'] <= hi]
        print(f'[band] 保留行权价 {lo:,.0f} – {hi:,.0f}')

    calls = [r for r in rows if r['type'] == 'C']
    puts = [r for r in rows if r['type'] == 'P']
    total_call_oi = sum(r['oi'] for r in calls)
    total_put_oi = sum(r['oi'] for r in puts)

    print('=== 期权链汇总 ===')
    print(f'Call 行数: {len(calls)}, 总 OI: {total_call_oi:,}')
    print(f'Put  行数: {len(puts)}, 总 OI: {total_put_oi:,}')
    if total_call_oi:
        print(f'P/C OI 比: {total_put_oi / total_call_oi:.3f}')
    print(f'Strike 范围: {min(r["strike"] for r in rows):.0f} - {max(r["strike"] for r in rows):.0f}')
    span = (max(r['strike'] for r in rows) / min(r['strike'] for r in rows) - 1)
    if span > 0.40 and not args.band:
        print(f'[WARN] 行权价跨度 {span:.0%} > 40%，未 banding 的 Max Pain 可能被深度 ITM 主导')
    print()

    print('=== Call OI Top 10 ===')
    for r in sorted(calls, key=lambda x: -x['oi'])[:10]:
        print(f'  {r["strike"]:>8.0f} C  OI={r["oi"]:>6,}  Vol={r["volume"]:>5,}')
    print()
    print('=== Put OI Top 10 ===')
    for r in sorted(puts, key=lambda x: -x['oi'])[:10]:
        print(f'  {r["strike"]:>8.0f} P  OI={r["oi"]:>6,}  Vol={r["volume"]:>5,}')

    print()
    print('=== Call+Put Combined OI Top 10 ===')
    by_strike = {}
    for r in rows:
        by_strike.setdefault(r['strike'], {'C': 0, 'P': 0})
        by_strike[r['strike']][r['type']] += r['oi']
    combined = [(s, d['C'], d['P'], d['C'] + d['P']) for s, d in by_strike.items()]
    for s, c, p, t in sorted(combined, key=lambda x: -x[3])[:10]:
        print(f'  {s:>8.0f}  C_OI={c:>6,}  P_OI={p:>6,}  Total={t:>6,}')

    print()
    print(f'=== Max Pain 计算 (乘数 {args.multiplier}) ===')
    pain = calc_max_pain(rows)
    print('Top 10 最低 Pain（即 Max Pain 候选）：')
    print(f"{'Strike':>10} {'Call Loss':>14} {'Put Loss':>14} {'Total Loss':>14}")
    for S, cl, pl, tot in pain[:10]:
        print(f'  {S:>8.0f}  {cl*args.multiplier/1e6:>13.2f}M {pl*args.multiplier/1e6:>13.2f}M {tot*args.multiplier/1e6:>13.2f}M')

    max_pain_strike = pain[0][0]
    print()
    print('=== Pin Risk 摘要 ===')
    print(f'Max Pain Strike: {max_pain_strike:,.2f}')
    if args.spot:
        dev = args.spot - max_pain_strike
        pct = dev / max_pain_strike * 100
        print(f'现价: {args.spot:,.2f}')
        print(f'偏离: {dev:+,.2f} ({pct:+.2f}%)')
        print()
        print('诚实标记 (M级)：Ni 2005 JFE 经济意义量级 ±0.5%-1%')
        if abs(pct) > 3:
            print(f'[WARN] 偏离 {abs(pct):.2f}% 远超 ±0.5–1% 量级 → 按 framework §A.3「偏离过大不应强行解读为 Pin」，此 Max Pain 无效')
        else:
            print(f'偏离 {abs(pct):.2f}%，若 Pin Risk 起作用，倾向向 {max_pain_strike:.0f} 收敛。')


if __name__ == '__main__':
    main()