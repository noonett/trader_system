import { chromium } from 'playwright';
import fs from 'node:fs';

const ctx = await chromium.launchPersistentContext('.pw-bc', {
  channel: 'msedge', headless: true, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  viewport: { width: 1440, height: 900 },
});
const page = await ctx.newPage();
await page.goto('https://www.barchart.com/futures/quotes/GCZ26/options', { waitUntil: 'domcontentloaded', timeout: 60000 });
await page.waitForTimeout(2500);
const tok = (await ctx.cookies('https://www.barchart.com')).find(c => c.name === 'XSRF-TOKEN')?.value || '';

async function get(url) {
  return page.evaluate(async ([u, t]) => {
    const r = await fetch(u, { credentials: 'include', headers: { 'x-xsrf-token': t, accept: 'application/json' } });
    return { status: r.status, text: (await r.text()).slice(0, 1200) };
  }, [url, tok]);
}

const fields = 'lastPrice,priceChange,percentChange,highPrice,lowPrice,volume,openInterest,tradeTime,contractExpiration,tradeDate';
console.log('--- single symbol contracts ---');
console.log(JSON.stringify(await get(`/proxies/core-api/v1/quotes/get?symbol=GCZ26&list=futures.contracts&fields=${fields}&raw=1`)).slice(0, 1200));

console.log('--- multi symbol ---');
console.log(JSON.stringify(await get(`/proxies/core-api/v1/quotes/get?symbols=GCZ26,GCG27,SIZ26,SIH27&fields=${fields}&raw=1`)).slice(0, 1600));

console.log('--- continuous ---');
console.log(JSON.stringify(await get(`/proxies/core-api/v1/quotes/get?symbols=GC*0,SI*0&fields=${fields}&raw=1`)).slice(0, 1200));
await ctx.close();
