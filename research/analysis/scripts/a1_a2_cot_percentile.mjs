#!/usr/bin/env node
/**
 * §A.1 + §A.2 — COT 持仓时序/净持仓/百分位/z-score（Node 端口，对照 a1_a2_cot_percentile.py）
 *
 * 端口动因：本仓 Windows/Node-only 环境无 Python，沿用 extract_cot_disagg.{py,mjs} 双份惯例。
 * 算法与 .py 一致：中点百分位（mid-rank for ties）、总体标准差 z-score。
 *
 * 用法: node a1_a2_cot_percentile.mjs [csvPath]
 *   默认 csv = research/analysis/gold_cot_disagg_2024_2026.csv
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..', '..');
const csvPath = process.argv[2] || path.join(ROOT, 'analysis', 'gold_cot_disagg_2024_2026.csv');

const COLS = {
  OI: 'Open_Interest_All',
  PM_L: 'Prod_Merc_Positions_Long_All', PM_S: 'Prod_Merc_Positions_Short_All',
  SD_L: 'Swap_Positions_Long_All', SD_S: 'Swap__Positions_Short_All', SD_SP: 'Swap__Positions_Spread_All',
  MM_L: 'M_Money_Positions_Long_All', MM_S: 'M_Money_Positions_Short_All', MM_SP: 'M_Money_Positions_Spread_All',
  OR_L: 'Other_Rept_Positions_Long_All', OR_S: 'Other_Rept_Positions_Short_All',
  NR_L: 'NonRept_Positions_Long_All', NR_S: 'NonRept_Positions_Short_All',
};

function loadRows(p) {
  const lines = fs.readFileSync(p, 'utf8').trim().split(/\r?\n/);
  const header = lines[0].split(',').map(s => s.trim());
  const idx = Object.fromEntries(header.map((h, i) => [h, i]));
  return lines.slice(1).map(line => {
    const f = line.split(',').map(s => s.trim());
    const g = k => parseInt(f[idx[COLS[k]]], 10);
    const r = { date: f[idx.date] };
    for (const k of Object.keys(COLS)) r[k] = g(k);
    r.MM_net = r.MM_L - r.MM_S;
    r.SD_net = r.SD_L - r.SD_S;
    r.PM_net = r.PM_L - r.PM_S;
    r.OR_net = r.OR_L - r.OR_S;
    r.NR_net = r.NR_L - r.NR_S;
    r.NC_net = r.MM_net + r.OR_net;
    r.Comm_net = r.PM_net + r.SD_net;
    return r;
  });
}

const mean = a => a.reduce((s, x) => s + x, 0) / a.length;
const pstdev = a => { const m = mean(a); return Math.sqrt(mean(a.map(x => (x - m) ** 2))); };
const median = a => { const s = [...a].sort((x, y) => x - y); const n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };
function pctRank(series, v) {
  const n = series.length;
  const less = series.filter(x => x < v).length;
  const eq = series.filter(x => x === v).length;
  return (less + 0.5 * eq) / n * 100;
}
const z = (series, v) => { const s = pstdev(series); return s > 0 ? (v - mean(series)) / s : NaN; };
const nf = (x, d = 0) => x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const pad = (s, w) => String(s).padStart(w);

const rows = loadRows(csvPath);
console.log(`载入 ${rows.length} 周（${rows[0].date} → ${rows.at(-1).date}）  csv=${path.relative(ROOT, csvPath)}\n`);

const cur = rows.at(-1), prior = rows.at(-2);
const keys = ['MM_net', 'SD_net', 'PM_net', 'OR_net', 'NR_net', 'NC_net', 'Comm_net', 'OI'];
const series = Object.fromEntries(keys.map(k => [k, rows.map(r => r[k])]));

console.log(`${'类别'.padEnd(10)} ${pad('当前值', 11)} ${pad('周变化', 9)} ${pad('4w均', 10)} ${pad('最小', 10)} ${pad('中位', 10)} ${pad('最大', 10)} ${pad('百分位%', 9)} ${pad('z', 7)}`);
console.log('-'.repeat(96));
for (const k of keys) {
  const s = series[k];
  const c = cur[k];
  const chg = c - prior[k];
  const avg4 = mean(rows.slice(-4).map(r => r[k]));
  console.log(`${k.padEnd(10)} ${pad(nf(c), 11)} ${pad((chg >= 0 ? '+' : '') + nf(chg), 9)} ${pad(nf(avg4), 10)} ${pad(nf(Math.min(...s)), 10)} ${pad(nf(median(s)), 10)} ${pad(nf(Math.max(...s)), 10)} ${pad(pctRank(s, c).toFixed(1), 8)}% ${pad((z(s, c) >= 0 ? '+' : '') + z(s, c).toFixed(2), 7)}`);
}

console.log('\n=== 最近 6 周持仓动量 ===');
console.log(`${'日期'.padEnd(12)} ${pad('MM_net', 10)} ${pad('ΔMM', 8)} ${pad('SD_net', 10)} ${pad('ΔSD', 8)} ${pad('OI', 8)} ${pad('ΔOI', 8)}`);
for (let i = -6; i < 0; i++) {
  const r = rows.at(i), p = rows.at(i - 1);
  console.log(`${r.date.padEnd(12)} ${pad(nf(r.MM_net), 10)} ${pad((r.MM_net - p.MM_net >= 0 ? '+' : '') + nf(r.MM_net - p.MM_net), 8)} ${pad(nf(r.SD_net), 10)} ${pad((r.SD_net - p.SD_net >= 0 ? '+' : '') + nf(r.SD_net - p.SD_net), 8)} ${pad(nf(r.OI), 8)} ${pad((r.OI - p.OI >= 0 ? '+' : '') + nf(r.OI - p.OI), 8)}`);
}

console.log('\n=== MM 净多历史极值 ===');
console.log('Top 5 高位：');
for (const r of [...rows].sort((a, b) => b.MM_net - a.MM_net).slice(0, 5)) console.log(`  ${r.date}  MM_net=${pad(nf(r.MM_net), 8)}  OI=${pad(nf(r.OI), 8)}`);
console.log('Bottom 5 低位：');
for (const r of [...rows].sort((a, b) => a.MM_net - b.MM_net).slice(0, 5)) console.log(`  ${r.date}  MM_net=${pad(nf(r.MM_net), 8)}  OI=${pad(nf(r.OI), 8)}`);
