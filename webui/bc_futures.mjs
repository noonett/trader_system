import { chromium } from 'playwright';
import fs from 'node:fs';

const syms = process.argv.slice(2);
const ctx = await chromium.launchPersistentContext('.pw-bc', {
  channel: 'msedge', headless: true, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  viewport: { width: 1440, height: 900 },
});
const page = await ctx.newPage();
await page.goto('https://www.barchart.com/futures/quotes/GCZ26', { waitUntil: 'domcontentloaded', timeout: 60000 });
await page.waitForTimeout(2500);
const tok = (await ctx.cookies('https://www.barchart.com')).find(c => c.name === 'XSRF-TOKEN')?.value || '';
const fields = 'lastPrice,priceChange,percentChange,highPrice,lowPrice,volume,openInterest,tradeTime,tradeDate';
const u = `/proxies/core-api/v1/quotes/get?symbols=${syms.join(',')}&fields=${fields}&raw=1`;
const r = await page.evaluate(async ([url, t]) => {
  const res = await fetch(url, { credentials: 'include', headers: { 'x-xsrf-token': t, accept: 'application/json' } });
  return { status: res.status, text: await res.text() };
}, [u, tok]);
const j = JSON.parse(r.text);
for (const row of j.data) {
  console.log(row.raw ? JSON.stringify(row.raw) : JSON.stringify(row));
}
fs.writeFileSync('..\\research\\data\\comex\\_raw\\quotes-' + new Date().toISOString().replace(/[:.]/g, '-') + '.json', r.text);
await ctx.close();
