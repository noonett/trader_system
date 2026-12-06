/**
 * 数据源：新浪财经行情（GB18030）、FRED 美债 10Y、华尔街见闻 / 金十 快讯。
 *
 * 全部为「尽力而为」：失败返回 { ok:false, error }，由上层决定降级显示。
 * 等级口径跟看板 §9 一致：官方/交易所 = S，转发/聚合 = M。新浪行情按 M 记，
 * 因为它是转发源（看板 §7 已记录该源有串位前科），不冒充 S。
 */

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36'

const SINA_CODES = {
  gold: 'hf_XAU',
  silver: 'hf_XAG',
  au: 'nf_AU0',
  ag: 'nf_AG0',
  brent: 'hf_OIL',
  wti: 'hf_CL',
  dxy: 'DINIW',
  copper: 'hf_HG',
}

const num = (v) => {
  const n = Number(String(v ?? '').replace(/,/g, ''))
  return Number.isFinite(n) ? n : null
}

const pct = (cur, prev) => (cur != null && prev ? ((cur - prev) / prev) * 100 : null)

/** 新浪行情：一次请求取全部标的，约 100ms。 */
export async function fetchSinaQuotes({ timeoutMs = 10000 } = {}) {
  const t0 = Date.now()
  try {
    const url = 'https://hq.sinajs.cn/list=' + Object.values(SINA_CODES).join(',')
    const res = await fetch(url, {
      headers: { Referer: 'https://finance.sina.com.cn/', 'User-Agent': UA },
      signal: AbortSignal.timeout(timeoutMs),
    })
    if (!res.ok) throw new Error('HTTP ' + res.status)
    const buf = Buffer.from(await res.arrayBuffer())
    const text = new TextDecoder('gb18030').decode(buf)
    const rows = new Map()
    for (const line of text.split(/\r?\n/)) {
      const m = /hq_str_([A-Za-z0-9_$]+)="([^"]*)"/.exec(line)
      if (m) rows.set(m[1], m[2])
    }
    const quotes = []
    for (const [key, code] of Object.entries(SINA_CODES)) {
      const raw = rows.get(code)
      if (!raw) continue
      const f = raw.split(',')
      let q = null
      if (code.startsWith('hf_')) {
        const price = num(f[0])
        const prev = num(f[7])
        q = {
          price, prev, high: num(f[4]), low: num(f[5]),
          time: f[6] || null, date: f[12] || null, name: f[13] || null,
        }
      } else if (code.startsWith('nf_')) {
        const price = num(f[8])
        const prev = num(f[10])
        q = {
          price, prev, open: num(f[2]), high: num(f[3]), low: num(f[4]),
          oi: num(f[13]), volume: num(f[14]), time: f[1] || null, date: f[17] || null,
          name: f[0] || null,
        }
      } else if (code === 'DINIW') {
        const price = num(f[1])
        const prev = num(f[3])
        q = { price, prev, high: num(f[6]), low: num(f[7]), time: f[0] || null, date: f[10] || null, name: f[9] || null }
      }
      if (!q || q.price == null) continue
      q.key = key
      q.chg = q.prev != null ? q.price - q.prev : null
      q.chgPct = pct(q.price, q.prev)
      q.source = '新浪财经'
      q.grade = 'M'
      quotes.push(q)
    }
    if (!quotes.length) throw new Error('empty payload')
    const byKey = Object.fromEntries(quotes.map((q) => [q.key, q]))
    if (byKey.gold && byKey.silver) {
      const ratio = byKey.gold.price / byKey.silver.price
      const prevRatio = byKey.gold.prev && byKey.silver.prev ? byKey.gold.prev / byKey.silver.prev : null
      quotes.push({
        key: 'ratio', price: ratio, prev: prevRatio,
        chg: prevRatio != null ? ratio - prevRatio : null,
        chgPct: pct(ratio, prevRatio),
        source: '自算（新浪金/银）', grade: 'M', computed: true,
      })
    }
    return { ok: true, ms: Date.now() - t0, quotes, at: Date.now() }
  } catch (err) {
    return { ok: false, ms: Date.now() - t0, error: String(err && err.message ? err.message : err), quotes: [], at: Date.now() }
  }
}

/** FRED DGS10：官方日频美债 10Y 收益率（无 key）。 */
export async function fetchFred10Y({ timeoutMs = 15000 } = {}) {
  const t0 = Date.now()
  try {
    const res = await fetch('https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10', {
      headers: { 'User-Agent': UA }, signal: AbortSignal.timeout(timeoutMs),
    })
    if (!res.ok) throw new Error('HTTP ' + res.status)
    const csv = await res.text()
    const lines = csv.trim().split(/\r?\n/).slice(1)
    for (let i = lines.length - 1; i >= 0; i--) {
      const [d, v] = lines[i].split(',')
      const n = Number(v)
      if (Number.isFinite(n) && v.trim() !== '') {
        return {
          ok: true, ms: Date.now() - t0, at: Date.now(),
          quote: {
            key: 'tenY', price: n, date: d, source: 'FRED DGS10', grade: 'S',
            staleDays: Math.round((Date.now() - new Date(d + 'T00:00:00Z').getTime()) / 86400000),
          },
        }
      }
    }
    throw new Error('no rows')
  } catch (err) {
    return { ok: false, ms: Date.now() - t0, error: String(err && err.message ? err.message : err), at: Date.now() }
  }
}

const KEYWORDS = /(黄金|金价|白银|银价|贵金属|铂金|钯金|美联储|FOMC|鲍威尔|加息|降息|通胀|CPI|PCE|非农|失业率|美债|收益率|美元|原油|布伦特|WTI|OPEC|地缘|避险|ETF|CFTC|COT|持仓|上期所|沪金|沪银|实物金|央行购金|LBMA|COMEX|伦敦金)/

export function stripHtml(html) {
  return String(html ?? '')
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\s+/g, ' ')
    .trim()
}

function tagsOf(text) {
  const tags = []
  const add = (re, tag) => { if (re.test(text)) tags.push(tag) }
  add(/黄金|金价|伦敦金|COMEX|沪金/, '黄金')
  add(/白银|银价|沪银/, '白银')
  add(/美联储|FOMC|鲍威尔|加息|降息|点阵图/, '美联储')
  add(/CPI|PCE|通胀|非农|失业|GDP/, '宏观数据')
  add(/美债|收益率|10Y|十年期/, '利率')
  add(/美元|DXY|美元指数/, '美元')
  add(/原油|布伦特|WTI|OPEC|油/, '原油')
  add(/CFTC|COT|持仓|净多|净空/, '持仓')
  add(/央行购金|实物|ETF|LBMA|上期所|仓单/, '实物/资金')
  add(/地缘|战争|制裁|避险|关税/, '地缘')
  return [...new Set(tags)]
}

/** 华尔街见闻全球快讯。 */
export async function fetchWscnNews({ limit = 40, timeoutMs = 10000 } = {}) {
  const t0 = Date.now()
  try {
    const res = await fetch(`https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&limit=${limit}`, {
      headers: { 'User-Agent': UA }, signal: AbortSignal.timeout(timeoutMs),
    })
    if (!res.ok) throw new Error('HTTP ' + res.status)
    const json = await res.json()
    const items = json?.data?.items || []
    const out = []
    for (const it of items) {
      const text = stripHtml(it.content_text || it.content || it.title || '')
      if (!text) continue
      out.push({
        key: 'wscn:' + it.id,
        source: '华尔街见闻',
        ts: (it.display_time || 0) * 1000,
        title: stripHtml(it.title || ''),
        text,
        url: it.uri || null,
        important: Number(it.score || 0) >= 3,
      })
    }
    return { ok: true, ms: Date.now() - t0, at: Date.now(), items: out }
  } catch (err) {
    return { ok: false, ms: Date.now() - t0, error: String(err && err.message ? err.message : err), items: [], at: Date.now() }
  }
}

/** 金十快讯（带 important 标记）。 */
export async function fetchJin10News({ timeoutMs = 10000 } = {}) {
  const t0 = Date.now()
  try {
    const res = await fetch('https://flash-api.jin10.com/get_flash_list?channel=-8200&vip=1', {
      headers: { 'User-Agent': UA, 'x-app-id': 'bVBF4FyRTn5NJF5n', 'x-version': '1.0.0' },
      signal: AbortSignal.timeout(timeoutMs),
    })
    if (!res.ok) throw new Error('HTTP ' + res.status)
    const json = await res.json()
    const out = []
    for (const it of json?.data || []) {
      const d = it.data || {}
      if (it.type !== 0 && it.type !== 1) continue
      const text = stripHtml(d.content || '')
      if (!text) continue
      const ts = Date.parse(String(it.time || '').replace(' ', 'T') + '+08:00')
      out.push({
        key: 'jin10:' + it.id,
        source: '金十',
        ts: Number.isFinite(ts) ? ts : Date.now(),
        title: stripHtml(d.title || ''),
        text,
        url: 'https://www.jin10.com/',
        important: Number(it.important || 0) === 1,
      })
    }
    return { ok: true, ms: Date.now() - t0, at: Date.now(), items: out }
  } catch (err) {
    return { ok: false, ms: Date.now() - t0, error: String(err && err.message ? err.message : err), items: [], at: Date.now() }
  }
}

/** 关键词打分 + 打标签。低于 2 分的不进事件流（否则会被 A 股/欧债噪声淹没）。 */
export function scoreNews(text) {
  let score = 0
  if (/(黄金|金价|白银|银价|金银|沪金|沪银|COMEX|LBMA|伦敦金|贵金属|铂金|钯金)/.test(text)) score += 3
  if (/(美联储|FOMC|鲍威尔|加息|降息|点阵图)/.test(text)) score += 2
  if (/(CPI|PCE|非农|失业率|GDP|通胀)/.test(text)) score += 2
  if (/(美债|美国10年期|10年期美债|美债收益率)/.test(text)) score += 1
  if (/(美元指数|DXY)/.test(text)) score += 1
  if (/(布伦特|WTI|OPEC|油价|原油)/.test(text)) score += 1
  if (/(CFTC|COT|净多|净空|持仓|仓单|上期所)/.test(text)) score += 1
  if (/(实物|ETF|央行购金|进口|溢价)/.test(text)) score += 1
  if (/(地缘|制裁|关税|避险|战争|霍尔木兹)/.test(text)) score += 1
  return score
}

const NOISE = /(SC原油|沪铜|螺纹|铁矿|焦炭|焦煤|棕榈|豆粕|PTA|苯乙烯|纯碱|玻璃|生猪|恒生|A股|港股|创业板|科创板|费城半导体|纳斯达克|道琼斯|标普500|个股|财报)/

export function filterNews(items) {
  return items
    .map((it) => {
      const text = (it.title + ' ' + it.text).slice(0, 500)
      const tags = tagsOf(text)
      let score = scoreNews(text) + (it.important ? 1 : 0)
      if (NOISE.test(text) && !/(黄金|白银|金价|银价|沪金|沪银)/.test(text)) score = 0
      return { ...it, tags, score }
    })
    .filter((it) => it.score >= 2)
}