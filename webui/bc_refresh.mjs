import { chromium } from 'playwright';
import fs from 'node:fs';

const SYMS = ['GCZ26', 'GCG27', 'SIZ26', 'SIH27'];
const ctx = await chromium.launchPersistentContext('.pw-bc', {
  channel: 'msedge', headless: true, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  viewport: { width: 1440, height: 900 },
});
const page = await ctx.newPage();
await page.goto('https://www.barchart.com/futures/quotes/GCZ26', { waitUntil: 'domcontentloaded', timeout: 60000 });
await page.waitForTimeout(3000);
const tok = (await ctx.cookies('https://www.barchart.com')).find(c => c.name === 'XSRF-TOKEN')?.value || '';

async function get(url) {
  return page.evaluate(async ([u, t]) => {
    const r = await fetch(u, { credentials: 'include', headers: { 'x-xsrf-token': t, accept: 'application/json' } });
    return { status: r.status, text: await r.text() };
  }, [url, tok]);
}

const qFields = 'lastPrice,priceChange,percentChange,highPrice,lowPrice,volume,openInterest,tradeTime,tradeDate,settlementPrice';
const q = await get(`/proxies/core-api/v1/quotes/get?symbols=${SYMS.join(',')}&fields=${qFields}&raw=1`);
const quotes = JSON.parse(q.text);
for (const row of quotes.data) console.log('QUOTE', JSON.stringify(row.raw || row));

const chains = {};
for (const sym of SYMS) {
  const p = new URLSearchParams({
    symbol: sym, list: 'futures.options',
    fields: 'strike,lastPrice,priceChange,bidPrice,askPrice,volume,openInterest,premium,tradeTime,optionType,symbol,impliedVolatility,delta,gamma,theta,vega',
    groupBy: 'optionType', orderBy: 'strike', orderDir: 'asc', raw: '1',
  });
  const r = await get(`/proxies/core-api/v1/quotes/get?${p.toString()}`);
  chains[sym] = { status: r.status, json: JSON.parse(r.text) };
  const d = chains[sym].json.data || {};
  console.log('CHAIN', sym, r.status, (d.Call || []).length, (d.Put || []).length);
}

const eod = {};
for (const sym of SYMS) {
  const r = await get(`/proxies/core-api/v1/historical/get?symbol=${sym}&type=eod&fields=tradeTime,openPrice,highPrice,lowPrice,lastPrice,volume&startDate=2026-10-01&endDate=2026-11-23&orderBy=tradeTime&orderDir=asc&raw=1`);
  const j = JSON.parse(r.text);
  eod[sym] = (j.data || []).map(x => ({ d: x.raw.tradeTime, o: x.raw.openPrice, h: x.raw.highPrice, l: x.raw.lowPrice, c: x.raw.lastPrice, v: x.raw.volume }));
  console.log('EOD', sym, r.status, eod[sym].length, JSON.stringify(eod[sym].slice(-2)));
}

const stamp = new Date().toISOString().replace(/[:.]/g, '-');
fs.mkdirSync('..\\research\\data\\comex\\_raw', { recursive: true });
fs.writeFileSync(`..\\research\\data\\comex\\_raw\\refresh-${stamp}.json`, JSON.stringify({ quotes, chains, eod }, null, 0));
console.log('saved refresh-' + stamp);
await ctx.close();
