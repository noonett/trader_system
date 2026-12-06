import { chromium } from 'playwright';
import fs from 'node:fs';

const syms = ['GCZ26', 'GCG27', 'SIZ26', 'SIH27'];
const ctx = await chromium.launchPersistentContext('.pw-bc', {
  channel: 'msedge', headless: true, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  viewport: { width: 1600, height: 1000 },
});
const page = await ctx.newPage();
const out = {};
for (const s of syms) {
  await page.goto(`https://www.barchart.com/futures/quotes/${s}/options`, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForTimeout(4000);
  const text = await page.evaluate(() => document.body.innerText);
  const lines = text.split('\n').map(l => l.trim()).filter(Boolean);
  const pick = lines.filter(l => /expir|open interest|total|contract|settle|last trade|as of/i.test(l)).slice(0, 40);
  // also pull totals row from options table if rendered
  const totals = lines.filter(l => /^\s*(Calls|Puts|Total)\b/i.test(l)).slice(0, 12);
  out[s] = { title: await page.title(), pick, totals, len: text.length };
  console.log('=====', s, out[s].title);
  console.log(pick.join(' | ').slice(0, 1500));
}
fs.writeFileSync('..\\research\\data\\comex\\_raw\\meta-' + new Date().toISOString().replace(/[:.]/g, '-') + '.json', JSON.stringify(out, null, 1));
await ctx.close();
