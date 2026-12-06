/* α 贵金属看板 — 前端（无框架，直接吃 /alpha-dash/api/*） */
/* 支持两种宿主：独立页面（document）与注入面板（window.__ALPHA_ROOT__ = ShadowRoot）。 */
const ROOT = (typeof window !== 'undefined' && window.__ALPHA_ROOT__) || document
const $ = (s) => ROOT.querySelector(s)
const API = '/alpha-dash/api'
const state = { snap: null, events: [], filter: 'all', atBottom: true, unseen: 0, es: null, conn: 'connecting', lastKey: null }

const num = (v) => (typeof v === 'object' && v ? v.n : v)
const fmt = (n, d = 2) => (n == null || !Number.isFinite(Number(n)) ? '—'
  : Number(n).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }))
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const cls = (n) => (n > 0 ? 'up' : n < 0 ? 'down' : 'flat')
const sgn = (n, d = 2, suffix = '%') => (n == null || !Number.isFinite(Number(n)) ? '—'
  : (n > 0 ? '+' : '') + Number(n).toFixed(d) + suffix)
const hhmmss = (ts) => new Date(ts).toLocaleTimeString('zh-CN', { hour12: false })
const rel = (ts) => {
  if (!ts) return '—'
  const s = Math.max(0, Math.round((Date.now() - ts) / 1000))
  if (s < 60) return s + 's 前'
  if (s < 3600) return Math.round(s / 60) + 'm 前'
  return Math.round(s / 3600) + 'h 前'
}
const GRADE = (g) => `<span class="grade ${esc(g)}">${esc(g || '—')}</span>`

function sparkline(values, color, w = 130, h = 30) {
  const vs = values.map(Number).filter((v) => Number.isFinite(v))
  if (vs.length < 2) return '<div class="spark"></div>'
  const min = Math.min(...vs), max = Math.max(...vs), span = max - min || 1
  const step = w / (vs.length - 1)
  const pts = vs.map((v, i) => [i * step, h - 2 - ((v - min) / span) * (h - 4)])
  const d = pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ')
  const id = 'g' + Math.random().toString(36).slice(2, 8)
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="${color}" stop-opacity=".15"/><stop offset="100%" stop-color="${color}" stop-opacity="0"/>
    </linearGradient></defs>
    <path d="${d} L ${w} ${h} L 0 ${h} Z" fill="url(#${id})"/>
    <path d="${d}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>
  </svg>`
}

const Q = () => Object.fromEntries(((state.snap && state.snap.quotes) || []).map((q) => [q.key, q]))
const series = (key) => {
  const snap = state.snap || {}
  const hist = (snap.history || []).filter((h) => Date.now() - h.ts < 36 * 3600 * 1000).map((h) => h[key]).filter((v) => Number.isFinite(v))
  if (hist.length >= 3) return hist.slice(-90)
  const rows = ((snap.dashboard && snap.dashboard.snapshot && snap.dashboard.snapshot.rows) || []).map((r) => num(r[key]))
  const q = Q()[key]
  if (q && q.price != null) rows.push(q.price)
  return rows.filter((v) => Number.isFinite(v))
}

function tile({ key, label, unit, digits, accent, note }) {
  const q = Q()[key]
  if (!q) return ''
  const chg = q.chgPct
  const color = chg == null ? '#8b95a3' : chg >= 0 ? '#f6465d' : '#2ebd85'
  return `<div class="tile" style="--accent:${accent}">
    <div class="k"><b>${label}</b><span>${unit || ''}</span></div>
    <div class="v"><span class="price num">${fmt(q.price, digits)}</span>
      <span class="chg ${chg == null ? 'flat' : chg >= 0 ? 'up' : 'down'} ${chg == null ? '' : chg >= 0 ? 'bg-up' : 'bg-down'}">${sgn(chg, 2)}</span></div>
    ${sparkline(series(key), color)}
    <div class="meta"><span>前收 ${fmt(q.prev, digits)}</span><span>${note || (q.time ? q.time : '')}</span></div>
  </div>`
}

function renderHero() {
  const q = Q()
  const html = [
    tile({ key: 'gold', label: '现货金', unit: 'USD/oz', digits: 2, accent: '#e8b93e', note: '伦敦金' }),
    tile({ key: 'silver', label: '现货银', unit: 'USD/oz', digits: 2, accent: '#c3ccd8', note: '伦敦银' }),
    tile({ key: 'ratio', label: '金银比', unit: 'gold/silver', digits: 1, accent: '#8b95a3', note: q.ratio ? '' : '' }),
    tile({ key: 'au', label: '沪金主连', unit: '元/克', digits: 1, accent: '#e8b93e', note: q.au && q.au.oi ? '持仓 ' + fmt(q.au.oi, 0) : '' }),
    tile({ key: 'ag', label: '沪银主连', unit: '元/千克', digits: 0, accent: '#c3ccd8', note: q.ag && q.ag.oi ? '持仓 ' + fmt(q.ag.oi, 0) : '' }),
    tile({ key: 'brent', label: '布伦特', unit: 'USD/bbl', digits: 2, accent: '#4f8ff7', note: 'ICE' }),
  ].join('')
  $('#hero').innerHTML = html || '<div class="empty">行情源暂不可用，稍后自动重试</div>'
}

function renderStrip() {
  const q = Q()
  const item = (k, label, digits, unit) => {
    const x = q[k]
    if (!x) return `<div class="chip-stat"><div class="k">${label}</div><div class="v">—</div></div>`
    return `<div class="chip-stat"><div class="k">${label}</div>
      <div class="v num">${fmt(x.price, digits)}<small>${unit || ''}</small>
      <span class="${cls(x.chgPct)}" style="font-size:10.5px;margin-left:5px">${sgn(x.chgPct, 2)}</span></div></div>`
  }
  $('#strip').innerHTML = [
    item('wti', 'WTI 原油', 2, '$'),
    item('dxy', '美元指数', 2, ''),
    item('tenY', '美 10Y', 2, '%'),
    item('copper', 'COMEX 铜', 2, '¢/lb'),
    q.au && q.au.oi ? `<div class="chip-stat"><div class="k">沪金持仓</div><div class="v num">${fmt(q.au.oi, 0)}<small>手</small></div></div>` : '',
    q.ag && q.ag.oi ? `<div class="chip-stat"><div class="k">沪银持仓</div><div class="v num">${fmt(q.ag.oi, 0)}<small>手</small></div></div>` : '',
  ].join('')
}

function renderLights() {
  const L = (state.snap && state.snap.dashboard && state.snap.dashboard.lights) || { rows: [] }
  const total = L.rows.length || 4
  $('#lights-score').innerHTML = `方向 <b>${esc(L.direction || '—')}</b>`
  const segs = L.rows.map((r) => /✅/.test(r.result) ? 'on' : /⚠/.test(r.result) ? 'warn' : '').join(' ')
  const bar = Array.from({ length: total }, (_, i) => {
    const r = L.rows[i]
    const c = r ? (/✅/.test(r.result) ? 'on' : /⚠/.test(r.result) ? 'warn' : '') : ''
    return `<i class="${c}"></i>`
  }).join('')
  $('#lights').innerHTML = `
    <div class="lights-top">
      <div class="score">${L.score != null ? L.score : '—'}<small> / 4</small></div>
      <div class="bar">${bar}</div>
      <span class="dir">只提示 · 不自动改判</span>
    </div>
    ${L.rows.map((r) => `<div class="light">
      <span class="lamp ${/✅/.test(r.result) ? 'on' : /⚠/.test(r.result) ? 'warn' : 'off'}"></span>
      <div><div class="n">${esc(r.name)}</div><div class="t">阈值 ${esc(r.threshold)}</div></div>
      <div><div class="val">${esc(r.value)}</div><div class="res">${esc(r.result)}</div></div>
    </div>`).join('')}
    ${(function () {
      const trg = (state.snap && state.snap.dashboard && state.snap.dashboard.levels && state.snap.dashboard.levels.triggers) || []
      if (!trg.length) return ''
      return `<div class="triggers"><div class="triggers-h">阈值触发即改判</div>
        ${trg.map((t) => `<div class="trigger-line">· ${esc(t)}</div>`).join('')}</div>`
    })()}`
}

const LBL = { gold: '现货金', silver: '现货银', au: '沪金', ag: '沪银', ratio: '金银比' }
const DIGITS = { gold: 2, silver: 2, au: 1, ag: 0, ratio: 1 }

function renderLevels() {
  const q = Q()
  const groups = (state.snap && state.snap.levels) || []
  if (!groups.length) { $('#levels').innerHTML = '<div class="empty">§4 关键位解析为空</div>'; return }
  $('#levels').innerHTML = groups.map((g) => {
    const price = q[g.key] && q[g.key].price
    const d = DIGITS[g.key] ?? 2
    const lvDigits = (v) => (v >= 1000 ? 0 : Number.isInteger(v) ? 0 : v >= 100 ? 1 : 2)
    const chips = (g.levels || []).map((lv) => {
      const dist = price ? ((lv.value - price) / price) * 100 : null
      const near = dist != null && Math.abs(dist) <= 0.5
      const side = dist == null ? '' : dist > 0 ? 'above' : 'below'
      return `<span class="lv ${near ? 'near' : ''} ${side}" title="${esc(lv.role)} ${fmt(lv.value, lvDigits(lv.value))}">
        ${esc(lv.role)} <b>${fmt(lv.value, lvDigits(lv.value))}</b><small>${dist == null ? '' : sgn(dist, 1, '%')}</small></span>`
    }).join('')
    return `<div class="lv-group">
      <div class="lv-head"><span class="nm">${esc(LBL[g.key] || g.name)}</span>
        <span class="px num ${cls(q[g.key] && q[g.key].chgPct)}">${fmt(price, d)}</span></div>
      <div class="lv-rows">${chips || '<span class="hint">无关键位</span>'}</div>
    </div>`
  }).join('')
}

const SNAP_COLS = ['日期', '金', '银', '金银比', '沪金', '沪银', '沪金OI', '沪银OI', '布伦特', '10Y', '等级']

function renderSnapshot() {
  const rows = ((state.snap && state.snap.dashboard && state.snap.dashboard.snapshot && state.snap.dashboard.snapshot.rows) || []).slice().reverse()
  if (!rows.length) { $('#snapshot').innerHTML = ''; return }
  const cell = (v, d) => `<td class="num">${fmt(num(v), d)}</td>`
  $('#snapshot').innerHTML = `<thead><tr>${SNAP_COLS.map((c) => `<th>${c}</th>`).join('')}</tr></thead>
    <tbody>${rows.map((r, i) => `<tr class="${i === 0 ? 'latest' : ''}">
      <td class="num">${esc(r.date)}</td>${cell(r.gold, 2)}${cell(r.silver, 2)}${cell(r.ratio, 1)}
      ${cell(r.au, 1)}${cell(r.ag, 0)}${cell(r.auOi, 0)}${cell(r.agOi, 0)}
      ${cell(r.brent, 2)}${cell(r.tenY, 2)}<td>${GRADE(r.grade)}</td></tr>`).join('')}</tbody>`
}

function renderCot() {
  const st = (state.snap && state.snap.dashboard && state.snap.dashboard.state) || {}
  const cot = st.cot
  $('#cot-week').textContent = st.cotWeek || '§2.2 · CFTC'
  if (!cot) { $('#cot').innerHTML = '<div class="empty">暂无 COT 数据</div>'; return }
  const row = (name, sub, x) => {
    if (!x) return ''
    return `<div class="cot-row">
      <div class="cot-name">${name}<small>${sub}</small></div>
      <div class="cot-body">
        <div class="cot-cell"><div class="k">MM 净多</div><div class="v num">${fmt(x.mm, 0)}</div></div>
        <div class="cot-cell"><div class="k">周变化</div><div class="v num ${cls(x.mmChg)}">${sgn(x.mmChg, 0, '')}</div></div>
        <div class="cot-cell"><div class="k">147周分位</div><div class="v num">${fmt(x.pct, 1)}%</div></div>
        <div class="cot-cell"><div class="k">z</div><div class="v num">${fmt(x.z, 2)}</div></div>
        <div class="cot-cell" style="grid-column:1/2"><div class="k">OI</div><div class="v num">${fmt(x.oi, 0)}</div></div>
        <div class="cot-cell" style="grid-column:2/3"><div class="k">ΔOI</div><div class="v num ${cls(x.oiChg)}">${sgn(x.oiChg, 0, '')}</div></div>
        <div class="cot-cell" style="grid-column:3/5"><div class="k">OI 分位</div><div class="v num">${fmt(x.oiPct, 1)}%</div></div>
        <div class="pctbar" title="MM 净多历史分位 ${fmt(x.pct, 1)}%"><i style="left:${Math.max(0, Math.min(100, x.pct || 0))}%"></i></div>
      </div></div>`
  }
  const comm = st.commercial || {}
  const cRow = (name, x) => x ? `<div class="cot-row">
      <div class="cot-name">${name}<small>商业端</small></div>
      <div class="cot-body">
        <div class="cot-cell"><div class="k">金 净持仓</div><div class="v num">${fmt(x.goldNet, 0)}</div></div>
        <div class="cot-cell"><div class="k">金分位</div><div class="v num">${fmt(x.goldPct, 1)}%</div></div>
        <div class="cot-cell"><div class="k">银 净持仓</div><div class="v num">${fmt(x.silverNet, 0)}</div></div>
        <div class="cot-cell"><div class="k">银分位</div><div class="v num">${fmt(x.silverPct, 1)}%</div></div>
      </div></div>` : ''
  $('#cot').innerHTML = row('黄金', '088691', cot.gold) + row('白银', '084691', cot.silver)
    + cRow('Producer/Merchant', comm['Producer/Merchant']) + cRow('Swap Dealer', comm['Swap Dealer'])
}

function renderMacro() {
  const list = ((state.snap && state.snap.dashboard && state.snap.dashboard.state && state.snap.dashboard.state.macro) || [])
  const seen = new Set()
  const items = list.filter((m) => {
    const k = m.variable + '|' + m.value
    if (seen.has(k)) return false
    seen.add(k); return true
  }).slice(0, 12)
  $('#macro').innerHTML = items.length ? items.map((m) => `<div class="macro-item">
      <div class="k">${esc(m.variable)}</div><div class="v">${esc(m.value)}</div>
      <div class="t">${esc(m.time)} ${GRADE(m.grade)}</div></div>`).join('')
    : '<div class="empty">暂无</div>'
}

function renderQuestions() {
  const qs = ((state.snap && state.snap.dashboard && state.snap.dashboard.questions) || [])
  $('#q-count').textContent = qs.length ? `${qs.filter((q) => !q.answer || q.answer === '—').length} 待验证` : ''
  if (!qs.length) { $('#questions').innerHTML = '<div class="empty">暂无待验证问题</div>'; return }
  $('#questions').innerHTML = qs.map((q) => {
    const days = /^\d{4}-\d{2}-\d{2}$/.test(q.due || '')
      ? Math.round((new Date(q.due + 'T00:00:00') - new Date(new Date().toDateString())) / 86400000)
      : null
    const answered = q.answer && q.answer !== '—'
    return `<div class="q ${days != null && days <= 1 && !answered ? 'urgent' : ''}">
      <div class="no">${esc(q.no)}</div>
      <div class="txt">${esc(q.question)}<small>下注：${esc(q.bet || '—')}${answered ? ' · 答案：' + esc(q.answer) : ''}</small></div>
      <div class="due">${answered ? '<b class="up">' + esc(q.verdict || '已答') + '</b>' : days != null ? '<b>' + (days >= 0 ? '剩 ' + days + ' 天' : '已到期') + '</b>' : ''}
        <span>${esc(q.due || '')}</span></div>
    </div>`
  }).join('')
}

const FILTERS = [['all', '全部'], ['quote', '行情'], ['news', '新闻'], ['trigger', '阈值'], ['doc', '看板'], ['system', '系统']]

function evMatches(ev) {
  if (state.filter === 'all') return true
  return ev.kind === state.filter
}

function evHtml(ev, isNew) {
  const url = ev.meta && ev.meta.url
  const tags = (ev.meta && ev.meta.tags) || []
  const chips = tags.slice(0, 3).map((t) => `<span class="lv" style="font-size:9.5px;padding:1px 5px">${esc(t)}</span>`).join('')
  const inner = `<div class="eh"><span class="time">${hhmmss(ev.ts)}</span><span class="etitle">${esc(ev.title)}</span></div>
    <div class="etext">${esc(ev.text)}</div>${chips ? '<div class="lv-rows" style="margin-top:4px">' + chips + '</div>' : ''}`
  return `<div class="ev ${ev.severity || 'low'} ${isNew ? 'new' : ''}" data-id="${ev.id}">
    ${url ? `<a href="${esc(url)}" target="_blank" rel="noreferrer">${inner}</a>` : inner}</div>`
}

function renderLedger() {
  const rows = (((state.snap && state.snap.dashboard && state.snap.dashboard.ledger) || [])
    .slice()
    .sort((a, b) => String(b.date).localeCompare(String(a.date)))
    .slice(0, 2))
  if (!rows.length) { $('#ledger').innerHTML = '<div class="empty">暂无判断记录</div>'; return }
  $('#ledger').innerHTML = rows.map((r) => `<div class="lg">
    <div class="lg-h"><span class="lg-date num">${esc(r.date)}</span>
      <span class="lg-verdict ${/对/.test(r.verdict) ? 'up' : /错/.test(r.verdict) ? 'down' : ''}">${esc(r.verdict && r.verdict !== '—' ? r.verdict : '待验证')}</span></div>
    <div class="lg-call">${esc(r.call)}</div>
    <div class="lg-meta">验证窗口 ${esc(r.window || '—')}${r.reflection ? ' · ' + esc(r.reflection.slice(0, 60)) : ''}</div>
  </div>`).join('')
}

function renderStream({ keepScroll = true } = {}) {
  const list = $('#stream')
  const atBottom = list.scrollTop + list.clientHeight >= list.scrollHeight - 24
  $('#filters').innerHTML = FILTERS.map(([k, label]) => `<button class="fchip ${state.filter === k ? 'on' : ''}" data-f="${k}">${label}</button>`).join('')
  const evs = state.events.filter(evMatches).slice(-300)
  list.innerHTML = evs.length ? evs.map((e) => evHtml(e, false)).join('') : '<div class="empty">还没有事件。行情刷新与快讯到达后会出现在这里。</div>'
  state.unseen = 0
  $('#newpill').hidden = true
  if (!keepScroll || atBottom) list.scrollTop = list.scrollHeight
  $('#stream-count').textContent = `${state.events.filter(evMatches).length} 条`
  $('#newpill').textContent = '↓ 有新事件'
}

function renderHealth() {
  const h = (state.snap && state.snap.health) || {}
  const names = { md: '看板', sina: '新浪行情', fred: 'FRED 10Y', wscn: '华尔街见闻', jin10: '金十' }
  $('#health').innerHTML = Object.entries(names).map(([k, label]) => {
    const x = h[k] || {}
    const bad = !x.ok
    return `<span class="hchip ${bad ? 'bad' : ''}" title="${esc(x.error || (x.ms ? x.ms + 'ms' : ''))}">
      <i></i>${label}${bad ? ' 断' : ''}</span>`
  }).join('') + `<span class="hchip" title="S 官方 / M 转发 / W 自算 / U 不确定"><i></i>等级 S·M·W·U</span>`
}

function renderAsOf() {
  const d = (state.snap && state.snap.dashboard) || {}
  $('#asof').innerHTML = `数据截至 <b>${esc(d.dataAsOf || '—')}</b> · 看板更新 ${esc(d.lastUpdated || '—')} · 行情 ${rel(state.snap && state.snap.stats && state.snap.stats.lastQuoteAt)}`
}

function renderAll() {
  renderAsOf(); renderHero(); renderStrip(); renderLights(); renderLevels(); renderSnapshot(); renderCot(); renderMacro(); renderQuestions(); renderLedger(); renderStream({ keepScroll: false }); renderHealth()
}

function toast(msg) {
  const el = $('#toast')
  el.textContent = msg
  el.hidden = false
  clearTimeout(toast._t)
  toast._t = setTimeout(() => { el.hidden = true }, 2600)
}

function setConn(ok, label) {
  state.conn = ok ? 'ok' : 'bad'
  const el = $('#conn')
  el.className = 'conn ' + (ok ? 'ok' : 'bad')
  el.querySelector('span').textContent = label || (ok ? '实时' : '断开')
}

async function loadSnapshot() {
  const res = await fetch(API + '/snapshot', { cache: 'no-store' })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  const snap = await res.json()
  const merged = new Map(state.events.map((e) => [e.id, e]))
  for (const e of snap.events || []) merged.set(e.id, e)
  state.events = [...merged.values()].sort((a, b) => a.ts - b.ts).slice(-400)
  const first = !state.snap
  state.snap = snap
  renderAsOf()
  if (first) renderAll()
  else { renderHero(); renderStrip(); renderLights(); renderLevels(); renderSnapshot(); renderCot(); renderMacro(); renderQuestions(); renderLedger(); renderHealth() }
  return snap
}

function connect() {
  if (state.es) state.es.close()
  const es = new EventSource(API + '/stream')
  state.es = es
  es.addEventListener('hello', () => setConn(true, '实时'))
  es.onmessage = (m) => {
    try {
      const ev = JSON.parse(m.data)
      if (!ev || !ev.id) return
      if (state.events.some((e) => e.id === ev.id)) return
      state.events.push(ev)
      if (state.events.length > 400) state.events.splice(0, state.events.length - 400)
      setConn(true, '实时')
      const list = $('#stream')
      const atBottom = list.scrollTop + list.clientHeight >= list.scrollHeight - 24
      if (evMatches(ev)) {
        if (atBottom) {
          list.insertAdjacentHTML('beforeend', evHtml(ev, true))
          list.scrollTop = list.scrollHeight
        } else {
          state.unseen++
          const pill = $('#newpill')
          pill.textContent = `↓ ${state.unseen} 条新事件`
          pill.hidden = false
        }
        $('#stream-count').textContent = `${state.events.filter(evMatches).length} 条`
      }
      // 行情/阈值类事件触发一次快照刷新，保证卡片与事件流一致
      if (ev.kind === 'trigger' || ev.kind === 'quote') loadSnapshot().catch(() => {})
    } catch {}
  }
  es.onerror = () => { setConn(false, '重连中') }
}

function bind() {
  $('#refresh').addEventListener('click', async () => {
    const b = $('#refresh')
    b.disabled = true; b.textContent = '抓取中…'
    try {
      const res = await fetch(API + '/refresh', { method: 'POST' })
      const snap = await res.json()
      state.snap = snap
      state.events = (snap.events || []).slice(-400)
      renderAll()
      toast('已刷新 · ' + new Date().toLocaleTimeString('zh-CN', { hour12: false }))
    } catch (e) { toast('刷新失败：' + e.message) }
    b.disabled = false; b.textContent = '刷新'
  })

  $('#copy-row').addEventListener('click', async () => {
    try {
      const r = await fetch(API + '/row', { cache: 'no-store' })
      const j = await r.json()
      await navigator.clipboard.writeText(j.row)
      toast('已复制 §1 行草稿（按 §0 校验后再提交）')
    } catch (e) { toast('复制失败：' + e.message) }
  })

  $('#copy-path').addEventListener('click', async () => {
    const p = (state.snap && state.snap.mdPath) || ''
    try { await navigator.clipboard.writeText(p); toast('已复制：' + p) } catch { toast(p) }
  })

  $('#close').addEventListener('click', closeSelf)
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeSelf() })

  $('#filters').addEventListener('click', (e) => {
    const b = e.target.closest('[data-f]')
    if (!b) return
    state.filter = b.dataset.f
    renderStream({ keepScroll: false })
  })

  $('#stream').addEventListener('scroll', () => {
    const list = $('#stream')
    const atBottom = list.scrollTop + list.clientHeight >= list.scrollHeight - 24
    if (atBottom) { state.unseen = 0; $('#newpill').hidden = true }
  })

  $('#newpill').addEventListener('click', () => {
    const list = $('#stream'); list.scrollTop = list.scrollHeight
    state.unseen = 0; $('#newpill').hidden = true
  })

  document.addEventListener('visibilitychange', () => { if (!document.hidden) loadSnapshot().catch(() => {}) })

  setInterval(() => { renderAsOf() }, 1000)
  setInterval(() => { if (!state.es || state.es.readyState === 2) connect() }, 15000)
  setInterval(() => { loadSnapshot().catch(() => {}) }, 20000)
}

function closeSelf() {
  window.dispatchEvent(new CustomEvent('alpha-dash-close'))
  if (window.parent && window.parent !== window) window.parent.postMessage({ type: 'alpha-dash-close' }, '*')
}

if (window.__ALPHA_EMBED__ || /embed=1/.test(location.search) || /embed=1/.test(location.hash)) $('#close').style.display = 'inline-block'

bind()
loadSnapshot().then(() => { connect(); setConn(true, '实时') }).catch((e) => { setConn(false, '加载失败'); toast('加载失败：' + e.message) })