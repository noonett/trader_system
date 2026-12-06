import { chromium } from 'playwright';
const ctx = await chromium.launchPersistentContext('.pw-bc', {
  channel: 'msedge', headless: true, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  viewport: { width: 1440, height: 900 },
});
const page = await ctx.newPage();
async function go(url) {
  for (let i = 0; i < 3; i++) {
    try {
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await page.waitForTimeout(4000);
      return true;
    } catch (e) { console.log('goto retry', i, e.message.slice(0, 80)); await page.waitForTimeout(2000); }
  }
  return false;
}
await go('https://www.barchart.com/futures/quotes/GCZ26');
const tok = (await ctx.cookies('https://www.barchart.com')).find(c => c.name === 'XSRF-TOKEN')?.value || '';
async function get(url) {
  for (let i = 0; i < 3; i++) {
    try {
      return await page.evaluate(async ([u, t]) => {
        const r = await fetch(u, { credentials: 'include', headers: { 'x-xsrf-token': t, accept: 'application/json' } });
        return { status: r.status, text: await r.text() };
      }, [url, tok]);
    } catch (e) { console.log('eval retry', i, e.message.slice(0, 60)); await page.waitForTimeout(2500); await go('https://www.barchart.com/futures/quotes/GCZ26'); }
  }
  return { status: 0, text: '' };
}
const fields = 'lastPrice,priceChange,percentChange,highPrice,lowPrice,volume,openInterest,tradeTime,tradeDate';
const r = await get(`/proxies/core-api/v1/quotes/get?symbols=GCZ26,GCG27,SIZ26,SIH27&fields=${fields}&raw=1`);
if (r.text) {
  const j = JSON.parse(r.text);
  for (const row of j.data) console.log('QUOTE', JSON.stringify(row.raw));
} else console.log('QUOTE failed');

// contract spec text
for (const sym of ['GCZ26', 'SIZ26']) {
  await go(`https://www.barchart.com/futures/quotes/${sym}`);
  const text = await page.evaluate(() => document.body.innerText);
  const lines = text.split('\n').map(s => s.trim()).filter(Boolean);
  const hits = lines.filter(l => /expir|notice|last trad|settle|delivery/i.test(l)).slice(0, 25);
  console.log('=====', sym, '|', hits.join(' || ').slice(0, 900));
}
await ctx.close();
