#!/usr/bin/env node
/**
 * §A.4 — 从期权价格用 Black-76 反推 IV（当数据源不给 IV 列时的替代路径）
 *
 * 用法:
 *   node a4_iv_from_prices.mjs <chain.csv> <futuresPrice> <expiry YYYY-MM-DD> [snapshotDate YYYY-MM-DD] [r]
 *
 * 输入 CSV 需含列: strike,optionType,lastPrice,bidPrice,askPrice,openInterest,delta
 * 价格选择: bid/ask 都 >0 用 mid；否则用 lastPrice；OI 为空/0 的行跳过（剔除陈旧报价）。
 * 输出: 平价反推 F 校验、IV smile（OTM 侧）、谷底、25Δ/10Δ Risk Reversal。
 */
import fs from 'node:fs';

const [, , csvPath, fArg, expArg, snapArg, rArg] = process.argv;
if (!csvPath || !fArg || !expArg) {
  console.error('usage: node a4_iv_from_prices.mjs <chain.csv> <F> <expiry> [snapshot] [r]');
  process.exit(1);
}
const F = +fArg;
const r = rArg ? +rArg : 0.04;
const snap = snapArg ? new Date(snapArg + 'T18:00:00Z') : new Date();
const T = Math.max((new Date(expArg + 'T17:30:00Z') - snap) / 86400000, 0.5) / 365;

// --- Black-76 ---
function normCdf(x) {
  // Abramowitz-Stegun 7.1.26 via erf
  const t = 1 / (1 + 0.3275911 * Math.abs(x) / Math.SQRT2);
  const erf = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x / 2);
  return x >= 0 ? 0.5 * (1 + erf) : 0.5 * (1 - erf);
}
function black76(F, K, T, sigma, r, isCall) {
  const d1 = (Math.log(F / K) + 0.5 * sigma * sigma * T) / (sigma * Math.sqrt(T));
  const d2 = d1 - sigma * Math.sqrt(T);
  const df = Math.exp(-r * T);
  return isCall
    ? df * (F * normCdf(d1) - K * normCdf(d2))
    : df * (K * normCdf(-d2) - F * normCdf(-d1));
}
function impliedVol(price, F, K, T, r, isCall) {
  let lo = 0.001, hi = 5;
  const intrinsic = Math.exp(-r * T) * Math.max(isCall ? F - K : K - F, 0);
  if (price <= intrinsic + 1e-9) return NaN;
  for (let i = 0; i < 100; i++) {
    const mid = (lo + hi) / 2;
    if (black76(F, K, T, mid, r, isCall) > price) hi = mid; else lo = mid;
  }
  return (lo + hi) / 2;
}

// --- load chain ---
const lines = fs.readFileSync(csvPath, 'utf8').trim().split(/\r?\n/);
const h = lines[0].split(',');
const ix = n => h.indexOf(n);
const rows = lines.slice(1).map(l => l.split(',')).map(p => ({
  strike: +p[ix('strike')],
  isCall: p[ix('optionType')] === 'Call',
  last: +p[ix('lastPrice')] || 0,
  bid: +p[ix('bidPrice')] || 0,
  ask: +p[ix('askPrice')] || 0,
  oi: p[ix('openInterest')] === '' ? 0 : +p[ix('openInterest')],
})).filter(o => o.oi > 0);

function px(o) {
  if (o.bid > 0 && o.ask > 0 && o.ask >= o.bid) return (o.bid + o.ask) / 2;
  return o.last > 0 ? o.last : NaN;
}

// --- put-call parity check: F_implied = K + C - P at strike nearest F ---
const byStrike = {};
for (const o of rows) {
  byStrike[o.strike] = byStrike[o.strike] || {};
  byStrike[o.strike][o.isCall ? 'C' : 'P'] = px(o);
}
const parity = Object.entries(byStrike)
  .map(([k, v]) => ({ K: +k, C: v.C, P: v.P }))
  .filter(x => x.C > 0 && x.P > 0)
  .map(x => ({ ...x, Fimp: x.K + (x.C - x.P) * Math.exp(r * T) }))
  .sort((a, b) => Math.abs(a.K - F) - Math.abs(b.K - F))
  .slice(0, 5);

// --- IV per OTM option ---
const otm = rows
  .filter(o => (o.isCall ? o.strike >= F : o.strike <= F))
  .map(o => ({ ...o, mid: px(o) }))
  .filter(o => o.mid > 0)
  .map(o => ({ ...o, iv: impliedVol(o.mid, F, o.strike, T, r, o.isCall) }))
  .filter(o => !Number.isNaN(o.iv) && o.iv < 3);

otm.sort((a, b) => a.strike - b.strike);

// smile valley = min IV among strikes within ±15% of F with OI>=10
const near = otm.filter(o => Math.abs(o.strike - F) / F < 0.15 && o.oi >= 10);
const valley = near.length ? near.reduce((m, o) => (o.iv < m.iv ? o : m)) : null;

// delta from Black-76 (recomputed, not the vendor column)
function b76Delta(F, K, T, sigma, r, isCall) {
  const d1 = (Math.log(F / K) + 0.5 * sigma * sigma * T) / (sigma * Math.sqrt(T));
  return Math.exp(-r * T) * (isCall ? normCdf(d1) : normCdf(d1) - 1);
}
for (const o of otm) o.bsDelta = b76Delta(F, o.strike, T, o.iv, r, o.isCall);

function ivAtDelta(target, isCall) {
  const side = otm.filter(o => o.isCall === isCall && o.oi >= 5)
    .map(o => ({ d: Math.abs(o.bsDelta), iv: o.iv, K: o.strike }))
    .sort((a, b) => a.d - b.d);
  if (!side.length) return null;
  let best = side[0];
  for (const s of side) if (Math.abs(s.d - target) < Math.abs(best.d - target)) best = s;
  return best;
}

const rr = {};
for (const dl of [0.25, 0.10]) {
  const c = ivAtDelta(dl, true), p = ivAtDelta(dl, false);
  rr[dl] = c && p ? { put: p, call: c, rrPct: (p.iv - c.iv) * 100 } : null;
}

// --- output ---
console.log(`# §A.4 IV from prices (Black-76)  csv=${csvPath}`);
console.log(`F=${F}  T=${(T * 365).toFixed(1)}d  r=${r}`);
console.log('\n## Put-Call parity F check (nearest strikes)');
for (const p of parity) console.log(`  K=${p.K}  C=${p.C.toFixed(3)}  P=${p.P.toFixed(3)}  F_implied=${p.Fimp.toFixed(2)}`);
console.log('\n## Smile valley (|K-F|<15%, OI>=10)');
if (valley) console.log(`  K=${valley.strike}  IV=${(valley.iv * 100).toFixed(2)}%  OI=${valley.oi}`);
console.log('\n## Risk Reversal (Put IV - Call IV)');
for (const dl of [0.25, 0.10]) {
  const x = rr[dl];
  if (x) console.log(`  ${dl * 100}Δ: Put K=${x.put.K} IV=${(x.put.iv * 100).toFixed(2)}% (d=${x.put.d.toFixed(3)})  Call K=${x.call.K} IV=${(x.call.iv * 100).toFixed(2)}% (d=${x.call.d.toFixed(3)})  RR=${x.rrPct.toFixed(2)}%`);
  else console.log(`  ${dl * 100}Δ: insufficient data`);
}
console.log('\n## OTM smile sample (OI>=20)');
for (const o of otm.filter(o => o.oi >= 20)) {
  console.log(`  ${o.isCall ? 'C' : 'P'} K=${o.strike}  mid=${o.mid.toFixed(3)}  IV=${(o.iv * 100).toFixed(2)}%  OI=${o.oi}  Δ=${o.bsDelta.toFixed(3)}`);
}
