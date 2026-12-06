/**
 * 看板服务：把「看板 markdown + 实时行情 + 快讯」合成一个可订阅的状态机。
 *
 * 宿主插件（lib/index.js）和本地 dev server 共用这一层，
 * 所以 UI 在浏览器里和在 DSH 里看到的是同一份数据。
 */
import { EventEmitter } from 'node:events'
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'
import { parseDashboard, summarizeChange } from './md.mjs'
import { fetchSinaQuotes, fetchFred10Y, fetchWscnNews, fetchJin10News, filterNews } from './sources.mjs'
import { buildLevels, detectCrossings, detectMoves, detectHealthChanges } from './triggers.mjs'

export function createService(cfg) {
  const bus = new EventEmitter()
  bus.setMaxListeners(80)
  const state = {
    model: null,
    mdHash: null,
    quotes: {},
    prevQuotes: {},
    history: [],
    events: [],
    seq: 0,
    seen: new Set(),
    dedupe: new Map(),
    levelGroups: [],
    health: {
      md: { ok: false, at: 0 },
      sina: { ok: false, at: 0 },
      fred: { ok: false, at: 0 },
      wscn: { ok: false, at: 0 },
      jin10: { ok: false, at: 0 },
    },
    timers: [],
    watcher: null,
    startedAt: Date.now(),
    lastQuoteAt: 0,
    lastNewsAt: 0,
    mdDebounce: null,
  }

  const stateFile = path.join(cfg.storageDir, 'state.json')
  const eventsFile = path.join(cfg.storageDir, 'events.jsonl')
  const maxEvents = cfg.maxEvents || 600

  // ---------- 持久化 ----------
  function loadState() {
    try {
      const j = JSON.parse(fs.readFileSync(stateFile, 'utf8'))
      if (Array.isArray(j.seen)) state.seen = new Set(j.seen.slice(-3000))
      if (Array.isArray(j.history)) state.history = j.history.slice(-500)
      if (Array.isArray(j.events)) state.events = j.events.slice(-maxEvents)
      if (typeof j.seq === 'number') state.seq = j.seq
      if (j.health) state.health = { ...state.health, ...j.health }
      if (j.dedupe && typeof j.dedupe === 'object') {
        const cutoff = Date.now() - 7 * 86400000
        state.dedupe = new Map(Object.entries(j.dedupe).filter(([, t]) => Number(t) > cutoff))
      }
    } catch {}
    // 事件文件作为权威尾部（state.json 只是兜底）
    try {
      const lines = fs.readFileSync(eventsFile, 'utf8').trim().split(/\r?\n/).filter(Boolean).slice(-maxEvents)
      const tail = lines.map((l) => { try { return JSON.parse(l) } catch { return null } }).filter(Boolean)
      if (tail.length) state.events = tail
    } catch {}
  }

  function persist() {
    try {
      fs.mkdirSync(cfg.storageDir, { recursive: true })
      const payload = {
        seen: [...state.seen].slice(-3000),
        history: state.history.slice(-500),
        events: state.events.slice(-120),
        seq: state.seq,
        health: state.health,
        dedupe: Object.fromEntries(state.dedupe),
        savedAt: Date.now(),
      }
      fs.writeFileSync(stateFile, JSON.stringify(payload), 'utf8')
    } catch {}
  }

  function appendEvent(ev) {
    try {
      fs.mkdirSync(cfg.storageDir, { recursive: true })
      fs.appendFileSync(eventsFile, JSON.stringify(ev) + '\n', 'utf8')
      const st = fs.statSync(eventsFile)
      if (st.size > 3 * 1024 * 1024) {
        const lines = fs.readFileSync(eventsFile, 'utf8').trim().split(/\r?\n/).slice(-maxEvents)
        fs.writeFileSync(eventsFile, lines.join('\n') + '\n', 'utf8')
      }
    } catch {}
  }

  function push(ev) {
    const full = {
      id: 'e' + Date.now().toString(36) + '-' + (state.seq++).toString(36),
      ts: ev.ts || Date.now(),
      kind: ev.kind || 'system',
      severity: ev.severity || 'low',
      title: String(ev.title || '').slice(0, 160),
      text: String(ev.text || '').slice(0, 600),
      meta: ev.meta || null,
    }
    state.events.push(full)
    if (state.events.length > maxEvents) state.events.splice(0, state.events.length - maxEvents)
    appendEvent(full)
    bus.emit('event', full)
    return full
  }

  // ---------- 看板 markdown ----------
  async function loadDashboard({ initial = false } = {}) {
    const t0 = Date.now()
    try {
      const text = await fs.promises.readFile(cfg.mdPath, 'utf8')
      const hash = crypto.createHash('sha1').update(text).digest('hex')
      if (hash === state.mdHash) {
        state.health.md = { ok: true, at: Date.now(), ms: Date.now() - t0, mtime: (await fs.promises.stat(cfg.mdPath)).mtimeMs }
        return
      }
      const stat = await fs.promises.stat(cfg.mdPath)
      const next = parseDashboard(text, { path: cfg.mdPath, mtime: stat.mtimeMs })
      const prev = state.model
      state.model = next
      state.mdHash = hash
      state.levelGroups = buildLevels(next)
      state.health.md = { ok: true, at: Date.now(), ms: Date.now() - t0, mtime: stat.mtimeMs }
      if (!initial) {
        for (const ev of summarizeChange(prev, next)) push({ ...ev, meta: { file: cfg.mdPath } })
      }
    } catch (err) {
      state.health.md = { ok: false, at: Date.now(), error: String(err && err.message ? err.message : err), path: cfg.mdPath }
      if (!state.model) push({ kind: 'system', severity: 'high', title: '看板文件不可读', text: String(err && err.message ? err.message : err) })
    }
  }

  // ---------- 行情 ----------
  async function refreshQuotes({ initial = false } = {}) {
    const sina = await fetchSinaQuotes({ timeoutMs: cfg.quoteTimeoutMs })
    state.health.sina = { ok: sina.ok, at: Date.now(), ms: sina.ms, error: sina.error, items: sina.quotes.length }
    if (sina.ok) {
      const next = {}
      for (const q of sina.quotes) {
        next[q.key] = q
        if (q.grade === 'M') q.unit = q.key === 'au' ? '元/克' : q.key === 'ag' ? '元/千克' : q.key === 'ratio' ? '' : '$'
      }
      const prev = state.quotes
      state.quotes = next
      state.lastQuoteAt = Date.now()
      const moves = detectMoves({ quotes: next, dedupe: state.dedupe })
      const crossings = detectCrossings({ prev: state.prevQuotes, quotes: next, levels: state.levelGroups, dedupe: state.dedupe })
      if (!initial) for (const ev of [...crossings, ...moves]) push(ev)
      state.prevQuotes = Object.fromEntries(Object.entries(next).map(([k, v]) => [k, v.price]))
      if (next.gold?.price && next.silver?.price) {
        state.history.push({
          ts: Date.now(),
          gold: next.gold.price,
          silver: next.silver.price,
          ratio: next.gold.price / next.silver.price,
          au: next.au?.price ?? null,
          ag: next.ag?.price ?? null,
        })
        if (state.history.length > 500) state.history.splice(0, state.history.length - 500)
      }
    }
    const fred = await fetchFred10Y({ timeoutMs: cfg.quoteTimeoutMs })
    state.health.fred = { ok: fred.ok, at: Date.now(), ms: fred.ms, error: fred.error }
    if (fred.ok) {
      state.quotes.tenY = { ...fred.quote, chg: null, chgPct: null }
      if (state.quotes.tenY) state.quotes.tenY.unit = '%'
    }
  }

  // ---------- 快讯 ----------
  async function refreshNews({ initial = false } = {}) {
    const [w, j] = await Promise.all([
      fetchWscnNews({ limit: 40, timeoutMs: cfg.newsTimeoutMs }),
      fetchJin10News({ timeoutMs: cfg.newsTimeoutMs }),
    ])
    state.health.wscn = { ok: w.ok, at: Date.now(), ms: w.ms, error: w.error, items: w.items.length }
    state.health.jin10 = { ok: j.ok, at: Date.now(), ms: j.ms, error: j.error, items: j.items.length }
    state.lastNewsAt = Date.now()
    const merged = filterNews([...w.items, ...j.items])
    const fresh = []
    for (const it of merged) {
      if (state.seen.has(it.key)) continue
      state.seen.add(it.key)
      if (it.ts < Date.now() - 36 * 3600 * 1000) continue // 启动时不回灌太旧的内容
      fresh.push(it)
    }
    // 首次只补最近 12 条，避免事件流一开场被历史灌满
    const take = initial ? fresh.sort((a, b) => a.ts - b.ts).slice(-12) : fresh
    for (const it of take) {
      push({
        ts: it.ts,
        kind: 'news',
        severity: it.important ? 'medium' : 'low',
        title: `${it.source}｜${it.tags.length ? it.tags.join('·') : '快讯'}`,
        text: (it.title ? it.title + ' ' : '') + it.text,
        meta: { url: it.url, source: it.source, important: it.important, tags: it.tags, score: it.score },
      })
    }
    if ([...state.seen].length > 6000) state.seen = new Set([...state.seen].slice(-4000))
  }

  // ---------- 数据源健康 ----------
  async function checkHealth() {
    const next = {}
    for (const [k, v] of Object.entries(state.health)) next[k] = v
    for (const ev of detectHealthChanges(state.healthPrev || {}, next, state.dedupe)) push(ev)
    state.healthPrev = next
  }

  // ---------- 编排 ----------
  async function refreshAll({ initial = false } = {}) {
    await loadDashboard({ initial })
    await refreshQuotes({ initial })
    await checkHealth()
    await refreshNews({ initial })
    persist()
    return getSnapshot()
  }

  function every(ms, fn) {
    const t = setInterval(() => { Promise.resolve(fn()).catch(() => {}) }, ms)
    if (t.unref) t.unref()
    state.timers.push(t)
    return t
  }

  function watchFile() {
    try {
      const dir = path.dirname(cfg.mdPath)
      const base = path.basename(cfg.mdPath)
      state.watcher = fs.watch(dir, { persistent: false }, (_evt, name) => {
        if (name && String(name) !== base) return
        clearTimeout(state.mdDebounce)
        state.mdDebounce = setTimeout(() => { loadDashboard().catch(() => {}) }, 700)
        if (state.mdDebounce.unref) state.mdDebounce.unref()
      })
      if (state.watcher.unref) state.watcher.unref()
    } catch {}
  }

  async function start() {
    fs.mkdirSync(cfg.storageDir, { recursive: true })
    loadState()
    await refreshAll({ initial: true })
    seedFromSnapshot()
    watchFile()
    every(cfg.quoteIntervalMs, () => refreshQuotes().then(persist))
    every(cfg.newsIntervalMs, () => refreshNews().then(persist))
    every(cfg.fredIntervalMs, () => refreshQuotes().then(persist))
    every(cfg.mdPollMs, () => loadDashboard())
    push({
      kind: 'system',
      severity: 'low',
      title: '看板已连接',
      text: `${path.basename(cfg.mdPath)} · 关键位 ${state.levelGroups.reduce((n, g) => n + g.levels.length, 0)} 个 · 行情源 ${state.health.sina.ok ? '正常' : '异常'}`,
    })
    persist()
  }

  /** 启动时用 §1 最新收盘当「前值」，把「隔夜已经穿过的关键位」补进事件流。 */
  function seedFromSnapshot() {
    const latest = state.model && state.model.latest
    if (!latest || !state.levelGroups.length) return
    const prev = {}
    for (const k of ['gold', 'silver', 'au', 'ag', 'ratio']) {
      const v = latest[k] && latest[k].n
      if (Number.isFinite(v)) prev[k] = v
    }
    const evs = detectCrossings({ prev, quotes: state.quotes, levels: state.levelGroups, dedupe: state.dedupe, onlyNearest: true })
    for (const ev of evs) {
      push({ ...ev, title: ev.title + '（较 §1 收盘）', meta: { ...ev.meta, seeded: true } })
    }
  }

  function stop() {
    for (const t of state.timers) clearInterval(t)
    state.timers = []
    if (state.watcher) { try { state.watcher.close() } catch {} state.watcher = null }
    clearTimeout(state.mdDebounce)
    persist()
  }

  function getSnapshot() {
    const quotes = Object.values(state.quotes)
    const lastEvent = state.events[state.events.length - 1] || null
    return {
      generatedAt: Date.now(),
      mdPath: cfg.mdPath,
      startedAt: state.startedAt,
      dashboard: state.model,
      quotes,
      history: state.history.slice(-240),
      levels: state.levelGroups,
      health: state.health,
      events: state.events.slice(-120),
      lastEvent,
      stats: {
        events: state.events.length,
        news: state.events.filter((e) => e.kind === 'news').length,
        triggers: state.events.filter((e) => e.kind === 'trigger').length,
        quotes: quotes.length,
        lastQuoteAt: state.lastQuoteAt,
        lastNewsAt: state.lastNewsAt,
      },
    }
  }

  function getEvents({ since = 0, limit = 120 } = {}) {
    const list = Number.isFinite(since) && since > 0
      ? state.events.filter((e) => e.ts > since)
      : state.events.slice(-limit)
    return list.slice(-limit)
  }

  return {
    start, stop, refreshAll, getSnapshot, getEvents, push,
    on: (fn) => { bus.on('event', fn); return () => bus.off('event', fn) },
    get mdPath() { return cfg.mdPath },
  }
}