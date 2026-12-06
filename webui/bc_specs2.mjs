import { chromium } from 'playwright';
const ctx = await chromium.launchPersistentContext('.pw-bc', {
  channel: 'msedge', headless: true, locale: 'en-US',
  userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  viewport: { width: 1440, height: 1000 },
});
const page = await ctx.newPage();
for (const sym of ['GCZ26', 'SIZ26', 'GCG27']) {
  for (let i = 0; i < 3; i++) {
    try { await page.goto(`https://www.barchart.com/futures/quotes/${sym}`, { waitUntil: 'domcontentloaded', timeout: 60000 }); break; }
    catch { await page.waitForTimeout(2000); }
  }
  await page.waitForTimeout(4500);
  const rows = await page.evaluate(() => {
    const out = [];
    document.querySelectorAll('table tr').forEach(tr => {
      const t = tr.innerText.replace(/\s+/g, ' ').trim();
      if (/notice|expir|last trad|deliver|settle/i.test(t) && t.length < 220) out.push(t);
    });
    // also definition lists / divs
    document.querySelectorAll('div,li,p').forEach(el => {
      if (el.children.length > 3) return;
      const t = el.innerText ? el.innerText.replace(/\s+/g, ' ').trim() : '';
      if (/First Notice|Expiration Date|Last Trade/i.test(t) && t.length < 120) out.push('[d] ' + t);
    });
    return [...new Set(out)].slice(0, 30);
  });
  console.log('=====', sym);
  console.log(rows.join('\n'));
}
await ctx.close();
