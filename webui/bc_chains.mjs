import { chromium } from 'playwright';
import fs from 'node:fs';

const symbols = process.argv.slice(2);
const ctx = await chromium.launchPersistentContext('.pw-bc', {
  channel: 'msedge',
  headless: true,
  locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  viewport: { width: 1440, height: 900 },
});
const page = await ctx.newPage();
await page.goto('https://www.barchart.com/futures/quotes/GCZ26/options', { waitUntil: 'domcontentloaded', timeout: 60000 });
await page.waitForTimeout(3000);
const tok = (await ctx.cookies('https://www.barchart.com')).find(c => c.name === 'XSRF-TOKEN')?.value || '';

const out = {};
for (const sym of symbols) {
  const q = new URLSearchParams({
    symbol: sym,
    list: 'futures.options',
    fields: 'strike,lastPrice,priceChange,bidPrice,askPrice,volume,openInterest,premium,tradeTime,optionType,symbol,impliedVolatility,delta,gamma,theta,vega',
    groupBy: 'optionType',
    orderBy: 'strike',
    orderDir: 'asc',
    raw: '1',
  });
  const res = await page.evaluate(async ([url, token]) => {
    const r = await fetch(url, {
      credentials: 'include',
      headers: { 'x-xsrf-token': token, accept: 'application/json, text/plain, */*' },
    });
    const text = await r.text();
    return { status: r.status, text };
  }, [`/proxies/core-api/v1/quotes/get?${q.toString()}`, tok]);
  let json = null;
  try { json = JSON.parse(res.text); } catch { }
  out[sym] = { status: res.status, raw: res.text.slice(0, 400), json };
  const d = json?.data || {};
  const c = d.Call?.length || 0, p = d.Put?.length || 0;
  console.log(sym, 'status', res.status, 'calls', c, 'puts', p, 'raw0', res.text.slice(0, 120).replace(/\n/g, ' '));
}
fs.mkdirSync('..\\research\\data\\comex\\_raw', { recursive: true });
const stamp = new Date().toISOString().replace(/[:.]/g, '-');
fs.writeFileSync(`..\\research\\data\\comex\\_raw\\chains-${stamp}.json`, JSON.stringify(out, null, 1));
console.log('saved', stamp);
await ctx.close();
