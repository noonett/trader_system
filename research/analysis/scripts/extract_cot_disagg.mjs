#!/usr/bin/env node
/** Node port of extract_cot_disagg.py (header-driven column indices) */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..', '..');
const DATA_DIR = path.join(ROOT, 'data', 'cftc', 'disaggregated-futures-only');

const COLS_OUT = [
  'date', 'Open_Interest_All', 'Prod_Merc_Positions_Long_All', 'Prod_Merc_Positions_Short_All',
  'Swap_Positions_Long_All', 'Swap__Positions_Short_All', 'Swap__Positions_Spread_All',
  'M_Money_Positions_Long_All', 'M_Money_Positions_Short_All', 'M_Money_Positions_Spread_All',
  'Other_Rept_Positions_Long_All', 'Other_Rept_Positions_Short_All', 'Other_Rept_Positions_Spread_All',
  'NonRept_Positions_Long_All', 'NonRept_Positions_Short_All', 'Traders_Tot_All',
];
const FIELD_NAMES = COLS_OUT.filter(c => c !== 'date');

function splitCsvLine(line) {
  const parts = [];
  let cur = '';
  let inQ = false;
  for (const ch of line) {
    if (ch === '"') { inQ = !inQ; continue; }
    if (ch === ',' && !inQ) { parts.push(cur.trim()); cur = ''; }
    else cur += ch;
  }
  if (cur) parts.push(cur.trim());
  return parts;
}

function headerIndex(headerLine) {
  const cols = splitCsvLine(headerLine);
  return Object.fromEntries(cols.map((name, i) => [name, i]));
}

function toInt(s) {
  const t = (s ?? '').replace(/\s/g, '').trim();
  if (!t || t === '.') return 0;
  return parseInt(t, 10);
}

function parseRow(parts, code, idx) {
  if (parts.length < 22 || parts[idx.CFTC_Contract_Market_Code] !== code) return null;
  const row = { date: parts[idx['Report_Date_as_YYYY-MM-DD']] };
  for (const name of FIELD_NAMES) row[name] = toInt(parts[idx[name]]);
  return row;
}

function extract(code, years = [2024, 2025, 2026]) {
  const dedup = new Map();
  for (const y of years) {
    const fp = path.join(DATA_DIR, `f_year_${y}.txt`);
    const lines = fs.readFileSync(fp, 'utf8').split(/\r?\n/);
    const idx = headerIndex(lines[0]);
    for (let i = 1; i < lines.length; i++) {
      const r = parseRow(splitCsvLine(lines[i]), code, idx);
      if (r) dedup.set(r.date, r);
    }
  }
  return [...dedup.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([, r]) => r);
}

const code = process.argv.includes('--code') ? process.argv[process.argv.indexOf('--code') + 1] : '088691';
const out = process.argv.includes('--out') ? process.argv[process.argv.indexOf('--out') + 1]
  : path.join(ROOT, 'analysis', 'gold_cot_disagg_2024_2026.csv');
const rows = extract(code);
fs.mkdirSync(path.dirname(out), { recursive: true });
const header = COLS_OUT.join(',');
const body = rows.map(r => COLS_OUT.map(c => ` ${r[c]}`).join(',')).join('\n');
fs.writeFileSync(out, `${header}\n${body}\n`, 'utf8');
console.log(`Wrote ${rows.length} weeks -> ${out}`);
if (rows.length) {
  const last = rows.at(-1);
  console.log(`Latest: ${last.date}, OI=${last.Open_Interest_All}, MM_net=${last.M_Money_Positions_Long_All - last.M_Money_Positions_Short_All}`);
}
