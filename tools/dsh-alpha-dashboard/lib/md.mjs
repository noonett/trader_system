/**
 * 解析 research/analysis/precious_metals_dashboard.md（α 贵金属看板）。
 *
 * 设计原则：
 * - 只读，绝不改写原文件（§0 更新协议规定只有人/AI 通过 git 提交才能改）。
 * - 解析失败降级为「缺项」，不抛错拖垮插件。
 * - 每个数字同时保留 raw 文本，因为这套看板的元规则要求标来源（S/M/W/U）。
 */

const SUP = /[\u00b9\u00b2\u00b3\u2074-\u2079\u2070]/g

/** 去掉 markdown 强调、行内代码、脚注上标与多余空白。 */
export function clean(cell) {
  return String(cell ?? '')
    .replace(/\*\*/g, '')
    .replace(/`/g, '')
    .replace(SUP, '')
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(/[\u2212\u2013]/g, '-')
    .replace(/\s+/g, ' ')
    .trim()
}

/**
 * 解析一个数字单元；null 表示无数据（—/空）。
 * 保留 approx 标记（~ ≈ 前缀）——原看板用它区分「估」与「确」。
 */
export function parseNum(cell) {
  const raw = String(cell ?? '').trim()
  if (!raw) return null
  let s = clean(raw)
  if (!s || s === '-' || s === '\u2014' || s === 'N/A') return null
  const approx = /[~\u2248]/.test(s)
  s = s.replace(/[~\u2248]/g, '').replace(/[$\uff05%]/g, '')
  s = s.replace(/\u5143\s*\/.*$/, '').replace(/\u7f8e\u5143\s*\/.*$/, '')
  // 千分位逗号：1,234,567 -> 1234567（不能简单换成空格，否则 4,017.14 会被截成 4）
  while (/(\d),(\d{3})/.test(s)) s = s.replace(/(\d),(\d{3})/g, '$1$2')
  const m = /[-+]?\d+(?:\.\d+)?/.exec(s)
  if (!m) return null
  const n = Number(m[0])
  return Number.isFinite(n) ? { n, raw, approx } : null
}

const numOf = (cell) => {
  const p = parseNum(cell)
  return p ? p.n : null
}

/** 按 `## §N` 与 `### N.M` 切片。 */
export function splitSections(lines) {
  const out = new Map()
  let key = null
  let buf = []
  const flush = () => { if (key != null) out.set(key, buf) }
  for (const line of lines) {
    let m = /^##\s+(\u00a7\d+)/.exec(line)
    if (m) { flush(); key = m[1]; buf = [line]; continue }
    m = /^###\s+(\d+\.\d+)/.exec(line)
    if (m) { flush(); key = m[1]; buf = [line]; continue }
    if (key != null) buf.push(line)
  }
  flush()
  return out
}

const isSep = (cells) => cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c.replace(/\s/g, '')))

/** 提取所有 markdown 表格，返回 {header, rows}。 */
export function tables(lines) {
  const blocks = []
  let cur = null
  for (const line of lines) {
    if (/^\s*\|/.test(line)) { if (!cur) cur = []; cur.push(line); continue }
    if (cur && cur.length) { blocks.push(cur); cur = null }
  }
  if (cur && cur.length) blocks.push(cur)
  return blocks.map((block) => {
    const rows = block.map((line) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim()))
    if (rows.length < 2) return null
    const header = rows[0].map(clean)
    const body = rows.slice(1).filter((r) => r.length && !isSep(r))
    return { header, rows: body }
  }).filter(Boolean)
}

function headerInfo(lines) {
  const text = lines.join('\n')
  const last = /\u6700\u540e\u66f4\u65b0\**\s*\uff1a\s*([0-9]{4}-[0-9]{2}-[0-9]{2}[^\uff5c|]*)/.exec(text)
  const asOf = /\u6570\u636e\u622a\u81f3\**\s*\uff1a\s*([^\uff5c|\n]+)/.exec(text)
  return {
    lastUpdated: last ? last[1].trim() : null,
    dataAsOf: asOf ? asOf[1].trim() : null,
  }
}

function parseSnapshot(lines) {
  const t = tables(lines)[0]
  if (!t) return { columns: [], rows: [] }
  const idx = (re) => t.header.findIndex((h) => re.test(h))
  const col = {
    date: idx(/\u65e5\u671f/), gold: idx(/\u73b0\u8d27\u91d1/), silver: idx(/\u73b0\u8d27\u94f6/), ratio: idx(/\u91d1\u94f6\u6bd4/),
    au: idx(/\u6caa\u91d1/), ag: idx(/\u6caa\u94f6/), auOi: idx(/\u6caa\u91d1\u6301\u4ed3/), agOi: idx(/\u6caa\u94f6\u6301\u4ed3/),
    brent: idx(/\u5e03\u4f26\u7279/), tenY: idx(/10Y|10y/), grade: idx(/\u7b49\u7ea7/),
  }
  const rows = t.rows.map((cells) => {
    const pick = (i) => (i >= 0 ? parseNum(cells[i]) : null)
    const date = clean(cells[col.date] ?? '')
    if (!/^\d{4}-\d{2}-\d{2}/.test(date)) return null
    return {
      date, gold: pick(col.gold), silver: pick(col.silver), ratio: pick(col.ratio),
      au: pick(col.au), ag: pick(col.ag), auOi: pick(col.auOi), agOi: pick(col.agOi),
      brent: pick(col.brent), tenY: pick(col.tenY),
      grade: col.grade >= 0 ? clean(cells[col.grade] ?? '') : '',
    }
  }).filter(Boolean)
  return { columns: t.header, rows }
}

function parseState(sec) {
  const out = { price: [], cot: null, commercial: null, warrants: [], macro: [] }
  const s21 = sec.get('2.1')
  if (s21) {
    const t = tables(s21)[0]
    if (t) out.price = t.rows.map((r) => ({ name: clean(r[0]), value: parseNum(r[1]), high: parseNum(r[2]), drawdown: parseNum(r[3]) })).filter((r) => r.name)
  }
  const s22 = sec.get('2.2')
  if (s22) {
    const [t1, t2] = tables(s22)
    const cot = {}
    if (t1) for (const r of t1.rows) {
      const name = clean(r[0])
      const k = /\u9ec4\u91d1/.test(name) ? 'gold' : /\u767d\u94f6/.test(name) ? 'silver' : null
      if (!k) continue
      cot[k] = { mm: numOf(r[1]), mmChg: numOf(r[2]), pct: numOf(r[3]), z: numOf(r[4]), oi: numOf(r[5]), oiChg: numOf(r[6]), oiPct: numOf(r[7]) }
    }
    out.cot = Object.keys(cot).length ? cot : null
    if (t2) {
      const comm = {}
      for (const r of t2.rows) comm[clean(r[0])] = { goldNet: numOf(r[1]), goldChg: numOf(r[2]), goldPct: numOf(r[3]), silverNet: numOf(r[4]), silverChg: numOf(r[5]), silverPct: numOf(r[6]) }
      out.commercial = Object.keys(comm).length ? comm : null
    }
  }
  const s23 = sec.get('2.3')
  if (s23) {
    const t = tables(s23)[0]
    if (t) out.warrants = t.rows.map((r) => ({ item: clean(r[0]), value: parseNum(r[1]), change: parseNum(r[2]), grade: clean(r[3] ?? '') })).filter((r) => r.item)
  }
  const s24 = sec.get('2.4')
  if (s24) {
    const t = tables(s24)[0]
    if (t) out.macro = t.rows.map((r) => ({ variable: clean(r[0]), value: clean(r[1]), time: clean(r[2] ?? ''), grade: clean(r[3] ?? '') })).filter((r) => r.variable)
  }
  return out
}

function parseLights(sec) {
  const lines = sec.get('\u00a73') || []
  const text = lines.join('\n')
  const dir = /\u5f53\u524d\u65b9\u5411\u5224\u5b9a\**\s*\uff1a\s*\**\s*([^\n*]+)/.exec(text)
  const t = tables(lines)[0]
  const rows = t ? t.rows.map((r) => ({
    no: clean(r[0]),
    name: clean(r[0]).replace(/^[\u2460-\u2464]\s*/, ''),
    threshold: clean(r[1]),
    value: clean(r[2]),
    result: clean(r[3]),
  })) : []
  const ok = rows.filter((r) => /\u2705/.test(r.result)).length
  const warn = rows.filter((r) => /\u26a0/.test(r.result)).length
  const score = /([0-9.]+)\s*\/\s*4/.exec(text)
  return { direction: dir ? dir[1].trim() : null, rows, ok, warn, score: score ? Number(score[1]) : ok + warn * 0.5 }
}

function listNums(cell) {
  return String(cell ?? '').split(/[\/\u3001\uff0c]/).map((s) => parseNum(s)).filter(Boolean)
}

function parseLevels(sec) {
  const lines = sec.get('\u00a74') || []
  const t = tables(lines)[0]
  const rows = t ? t.rows.map((r) => ({
    name: clean(r[0]),
    support: listNums(r[1]),
    pivot: parseNum(r[2]),
    resistance: listNums(r[3]),
    target: parseNum(r[4]),
  })) : []
  const triggers = lines.filter((l) => /^\s*[-*]\s+/.test(l)).map((l) => clean(l.replace(/^\s*[-*]\s+/, ''))).filter(Boolean)
  return { rows, triggers }
}

function parseLedger(sec) {
  const s51 = sec.get('5.1')
  const s52 = sec.get('5.2')
  const t1 = s51 ? tables(s51)[0] : null
  const ledger = t1 ? t1.rows.map((r) => ({
    date: clean(r[0]), call: clean(r[1]), basis: clean(r[2]), window: clean(r[3]),
    actual: clean(r[4]), verdict: clean(r[5]), reflection: clean(r[6]),
  })) : []
  const t2 = s52 ? tables(s52)[0] : null
  const questions = t2 ? t2.rows.map((r) => ({
    no: clean(r[0]), question: clean(r[1]), bet: clean(r[2]), due: clean(r[3]),
    answer: clean(r[4]), verdict: clean(r[5]),
  })) : []
  return { ledger, questions }
}

function parseMeta(sec) {
  const src = sec.get('\u00a76')
  const sources = src ? (tables(src)[0]?.rows || []).map((r) => ({
    data: clean(r[0]), source: clean(r[1]), timing: clean(r[2]), grade: clean(r[3]), method: clean(r[4]),
  })) : []
  const gapLines = sec.get('7.1')
  const gaps = gapLines ? (tables(gapLines)[0]?.rows || []).map((r) => ({ gap: clean(r[0]), impact: clean(r[1]), fix: clean(r[2]) })) : []
  const honesty = (sec.get('\u00a79') || []).filter((l) => /^\s*[-*]\s+/.test(l)).map((l) => clean(l.replace(/^\s*[-*]\s+/, '')))
  const t8 = sec.get('\u00a78') ? tables(sec.get('\u00a78'))[0] : null
  const changelog = t8 ? t8.rows.map((r) => ({ date: clean(r[0]), change: clean(r[1]) })) : []
  return { sources, gaps, honesty, changelog }
}

/**
 * 主入口：markdown -> 结构化看板模型。
 * @param {string} text
 * @param {{path?: string, mtime?: number}} [meta]
 */
export function parseDashboard(text, meta = {}) {
  const lines = String(text ?? '').split(/\r?\n/)
  const sec = splitSections(lines)
  const head = headerInfo(lines.slice(0, 40))
  const snapshot = parseSnapshot(sec.get('\u00a71') || [])
  const state = parseState(sec)
  const lights = parseLights(sec)
  const levels = parseLevels(sec)
  const { ledger, questions } = parseLedger(sec)
  const { sources, gaps, honesty, changelog } = parseMeta(sec)
  return {
    path: meta.path ?? null,
    mtime: meta.mtime ?? null,
    ...head, snapshot, state, lights, levels, ledger, questions,
    sources, gaps, honesty, changelog,
    latest: snapshot.rows[snapshot.rows.length - 1] || null,
  }
}

/** 看板文件变化 -> 可读事件（供事件流）。 */
export function summarizeChange(prev, next) {
  if (!prev) return [{ kind: 'doc', severity: 'low', title: '\u770b\u677f\u5df2\u8f7d\u5165', text: `${next.snapshot.rows.length} \u884c\u5feb\u7167\u3001${next.questions.length} \u4e2a\u5f85\u9a8c\u8bc1\u95ee\u9898` }]
  const out = []
  const nRows = next.snapshot.rows.length - prev.snapshot.rows.length
  if (nRows > 0) {
    const added = next.snapshot.rows.slice(-nRows).map((r) => r.date).join('\u3001')
    out.push({ kind: 'doc', severity: 'medium', title: `\u5feb\u7167\u8ffd\u52a0 ${nRows} \u884c`, text: added })
  }
  const lightsChanged = JSON.stringify(prev.lights.rows.map((r) => r.result)) !== JSON.stringify(next.lights.rows.map((r) => r.result))
  if (lightsChanged) {
    out.push({ kind: 'doc', severity: 'high', title: '\u56db\u706f\u7ed3\u679c\u53d8\u5316', text: `${prev.lights.ok}/${prev.lights.rows.length} \u2192 ${next.lights.ok}/${next.lights.rows.length}\uff08\u65b9\u5411\uff1a${next.lights.direction ?? '\u2014'}\uff09` })
  }
  const qAnswered = next.questions.filter((q, i) => q.answer && q.answer !== '\u2014' && (!prev.questions[i] || !prev.questions[i].answer || prev.questions[i].answer === '\u2014'))
  if (qAnswered.length) {
    out.push({ kind: 'doc', severity: 'medium', title: `\u5f85\u9a8c\u8bc1\u95ee\u9898\u51fa\u7ed3\u679c ${qAnswered.length} \u4e2a`, text: qAnswered.map((q) => `${q.no}\uff1a${q.answer}\uff08${q.verdict || '\u2014'}\uff09`).join('\uff1b') })
  }
  if (next.changelog.length > prev.changelog.length) {
    const c = next.changelog[next.changelog.length - 1]
    out.push({ kind: 'doc', severity: 'low', title: '\u53d8\u66f4\u65e5\u5fd7 +1', text: `${c.date}\uff1a${c.change.slice(0, 90)}` })
  }
  return out
}