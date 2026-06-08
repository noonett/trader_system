#!/usr/bin/env node
/** Run §A.1–§A.6 numbers for gold report (Node, no deps) */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const COT = path.join(ROOT, 'analysis', 'gold_cot_disagg_2024_2026.csv');
const OPT = path.join(ROOT, 'data', 'comex', 'gcm26-options',
  'gcm26-options-monthly-exp-2026-05-26-50strikes-stacked-intraday-2026-05-24.csv');
const VIX = path.join(ROOT, 'data', 'github-mirror', 'datasets', 'vix-daily.csv');
const GOLD_M = path.join(ROOT, 'data', 'datasets-mirror', 'gold-prices-monthly.csv');
const SPX_M = path.join(ROOT, 'data', 'datasets-mirror', 'sp500.csv');
const US10Y = path.join(ROOT, 'data', 'datasets-mirror', 'us10y-monthly.csv');

function parseCsv(text) {
  const lines = text.trim().split(/\r?\n/);
  const header = csvSplit(lines[0]).map(s => s.trim());
  return lines.slice(1).map(line => {
    const parts = csvSplit(line).map(s => s.trim());
    const o = {};
    header.forEach((h, i) => { o[h] = parts[i]; });
    return o;
  });
}

function csvSplit(line) {
  const out = [];
  let cur = '';
  let inQ = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQ && line[i + 1] === '"') { cur += '"'; i++; }
      else inQ = !inQ;
      continue;
    }
    if (ch === ',' && !inQ) { out.push(cur); cur = ''; }
    else cur += ch;
  }
  out.push(cur);
  return out;
}

function pctRank(series, v) {
  const less = series.filter(x => x < v).length;
  const eq = series.filter(x => x === v).length;
  return (less + 0.5 * eq) / series.length * 100;
}
function mean(a) { return a.reduce((s, x) => s + x, 0) / a.length; }
function pstdev(a) {
  const m = mean(a);
  return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / a.length);
}
function zscore(series, v) {
  const s = pstdev(series);
  return s ? (v - mean(series)) / s : NaN;
}
function median(a) {
  const s = [...a].sort((x, y) => x - y);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

// --- COT ---
const cotRaw = parseCsv(fs.readFileSync(COT, 'utf8'));
const rows = cotRaw.map(r => ({
  date: r.date,
  OI: +r.Open_Interest_All,
  PM_L: +r.Prod_Merc_Positions_Long_All, PM_S: +r.Prod_Merc_Positions_Short_All,
  SD_L: +r.Swap_Positions_Long_All, SD_S: +r.Swap__Positions_Short_All,
  MM_L: +r.M_Money_Positions_Long_All, MM_S: +r.M_Money_Positions_Short_All,
  OR_L: +r.Other_Rept_Positions_Long_All, OR_S: +r.Other_Rept_Positions_Short_All,
  NR_L: +r.NonRept_Positions_Long_All, NR_S: +r.NonRept_Positions_Short_All,
}));
for (const r of rows) {
  r.MM_net = r.MM_L - r.MM_S;
  r.SD_net = r.SD_L - r.SD_S;
  r.PM_net = r.PM_L - r.PM_S;
  r.OR_net = r.OR_L - r.OR_S;
  r.NR_net = r.NR_L - r.NR_S;
  r.NC_net = r.MM_net + r.OR_net;
  r.Comm_net = r.PM_net + r.SD_net;
}
const cur = rows.at(-1), prev = rows.at(-2);
const keys = ['MM_net', 'SD_net', 'PM_net', 'OR_net', 'NR_net', 'NC_net', 'Comm_net', 'OI'];
const a12 = {};
for (const k of keys) {
  const s = rows.map(r => r[k]);
  a12[k] = {
    cur: cur[k], chg: cur[k] - prev[k],
    avg4: mean(rows.slice(-4).map(r => r[k])),
    min: Math.min(...s), med: median(s), max: Math.max(...s),
    pct: pctRank(s, cur[k]), z: zscore(s, cur[k]),
  };
}
const similar = [...rows.slice(0, -1)].sort((a, b) => Math.abs(a.MM_net - cur.MM_net) - Math.abs(b.MM_net - cur.MM_net)).slice(0, 5);

// --- Max Pain ---
const optLines = fs.readFileSync(OPT, 'utf8').trim().split(/\r?\n/).slice(1);
const opts = [];
for (const line of optLines) {
  const cols = csvSplit(line);
  const strikeRaw = cols[0] ?? '';
  const m = strikeRaw.match(/^([0-9,]+\.[0-9]{2})([CP])$/);
  if (!m) continue;
  const strike = +m[1].replace(/,/g, '');
  const type = m[2];
  const oi = +(cols[9]?.replace(/,/g, '') || 0);
  const vol = +(cols[8]?.replace(/,/g, '') || 0);
  opts.push({ strike, type, oi, vol });
}
const strikes = [...new Set(opts.map(o => o.strike))].sort((a, b) => a - b);
const calls = opts.filter(o => o.type === 'C');
const puts = opts.filter(o => o.type === 'P');
let best = { strike: 0, total: Infinity, cl: 0, pl: 0 };
for (const S of strikes) {
  let cl = 0, pl = 0;
  for (const c of calls) cl += Math.max(S - c.strike, 0) * c.oi;
  for (const p of puts) pl += Math.max(p.strike - S, 0) * p.oi;
  const tot = cl + pl;
  if (tot < best.total) best = { strike: S, total: tot, cl, pl };
}
const byStrike = {};
for (const o of opts) {
  if (!byStrike[o.strike]) byStrike[o.strike] = { C: 0, P: 0 };
  byStrike[o.strike][o.type] += o.oi;
}
const topOI = Object.entries(byStrike).map(([s, d]) => ({ strike: +s, ...d, t: d.C + d.P }))
  .sort((a, b) => b.t - a.t).slice(0, 5);

// --- VIX ---
const vixRows = fs.readFileSync(VIX, 'utf8').trim().split(/\r?\n/).slice(1)
  .map(l => { const [d, , , , c] = l.split(','); return { d, c: +c }; });
const vixCur = vixRows.at(-1).c;
const vixAll = vixRows.map(r => r.c);
const vixPct = pctRank(vixAll, vixCur);

// --- Monthly safe haven ---
function loadMonthly(fp, valCol) {
  return fs.readFileSync(fp, 'utf8').trim().split(/\r?\n/).slice(1)
    .map(l => { const p = l.split(','); return { d: p[0].trim(), v: +p[valCol ?? 1] }; })
    .filter(r => !Number.isNaN(r.v));
}
const goldM = loadMonthly(GOLD_M);
const spxM = loadMonthly(SPX_M, 1); // SP500 nominal price column
const y10 = loadMonthly(US10Y);
const goldLast = goldM.at(-1);
const spxLast = spxM.at(-1);
const goldPct = pctRank(goldM.map(r => r.v), goldLast.v);
const spxPct = pctRank(spxM.map(r => r.v), spxLast.v);

// rolling 36m corr gold vs spx
const spxMap = Object.fromEntries(spxM.map(r => [r.d.slice(0, 7), r.v]));
const paired = goldM.filter(r => spxMap[r.d.slice(0, 7)] != null)
  .map(r => ({ d: r.d, g: r.v, s: spxMap[r.d.slice(0, 7)] }));
function corr(xs, ys) {
  const n = xs.length, mx = mean(xs), my = mean(ys);
  let num = 0, dx = 0, dy = 0;
  for (let i = 0; i < n; i++) {
    num += (xs[i] - mx) * (ys[i] - my);
    dx += (xs[i] - mx) ** 2;
    dy += (ys[i] - my) ** 2;
  }
  return num / Math.sqrt(dx * dy);
}
const pairedReturns = [];
for (let i = 1; i < paired.length; i++) {
  pairedReturns.push({
    d: paired[i].d,
    g: paired[i].g / paired[i - 1].g - 1,
    s: paired[i].s / paired[i - 1].s - 1,
  });
}
const roll36 = pairedReturns.length >= 36
  ? corr(pairedReturns.slice(-36).map(r => r.g), pairedReturns.slice(-36).map(r => r.s))
  : NaN;

const out = {
  cot: { weeks: rows.length, from: rows[0].date, to: cur.date, a12, similar, momentum: rows.slice(-4) },
  maxPain: {
    strike: best.strike,
    callOI: calls.reduce((s, o) => s + o.oi, 0),
    putOI: puts.reduce((s, o) => s + o.oi, 0),
    pcRatio: puts.reduce((s, o) => s + o.oi, 0) / calls.reduce((s, o) => s + o.oi, 0),
    topOI,
    snapshot: '2026-05-24',
    note: 'GCM26 expired ~2026-05-26; no newer chain in repo',
  },
  vix: { date: vixRows.at(-1).d, close: vixCur, pct36y: vixPct, mean36y: mean(vixAll), med36y: median(vixAll) },
  a6: {
    goldMonthly: goldLast, goldPct125y: goldPct,
    spxMonthly: spxLast, spxPct: spxPct,
    us10y: y10.at(-1),
    roll36mCorrGoldSpx: roll36,
  },
};
console.log(JSON.stringify(out, null, 2));
