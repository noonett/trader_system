import { chromium } from 'playwright';
import fs from 'node:fs';
const ctx = await chromium.launchPersistentContext('.pw-bc', { channel:'msedge', headless:true, locale:'en-US', userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36', viewport:{width:1440,height:900} });
const page = await ctx.newPage();
await page.goto('https://www.barchart.com/futures/quotes/GCZ26', { waitUntil:'domcontentloaded', timeout:60000 });
await page.waitForTimeout(2500);
const tok = (await ctx.cookies('https://www.barchart.com')).find(c=>c.name==='XSRF-TOKEN')?.value || '';
async function get(u){ return page.evaluate(async ([url,t])=>{ const r=await fetch(url,{credentials:'include',headers:{'x-xsrf-token':t,accept:'application/json'}}); return {status:r.status, text:await r.text()}; },[u,tok]); }
const out = {};
for (const sym of ['GCZ26','GCG27','SIZ26','SIH27']){
  const u = `/proxies/core-api/v1/historical/get?symbol=${sym}&type=eod&fields=tradeTime,openPrice,highPrice,lowPrice,lastPrice,volume&startDate=2026-08-25&endDate=2026-11-19&orderBy=tradeTime&orderDir=asc&raw=1`;
  const r = await get(u);
  const j = JSON.parse(r.text);
  out[sym] = (j.data||[]).map(d=>({d:d.raw.tradeTime,o:d.raw.openPrice,h:d.raw.highPrice,l:d.raw.lowPrice,c:d.raw.lastPrice,v:d.raw.volume}));
  console.log(sym, r.status, out[sym].length, 'bars; last:', JSON.stringify(out[sym].slice(-1)[0]));
}
fs.mkdirSync('..\\research\\data\\comex\\_raw', { recursive: true });
fs.writeFileSync('..\\research\\data\\comex\\_raw\\eod-2026-11-19.json', JSON.stringify(out, null, 0));
await ctx.close();
