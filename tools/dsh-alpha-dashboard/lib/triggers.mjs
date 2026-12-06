/**
 * 阈值触发引擎：把看板 §4「关键位」和当日波动变成事件流条目。
 *
 * 纪律：
 * - 只在「跨越」时触发一次（带滞回 + 去重），不做每 20 秒的重复播报。
 * - 事件文本必须带上前值与现值，方便回看时判断是不是噪声。
 */

const NAME_KEY = [
  [/现货金|\u73b0\u8d27\u91d1/, 'gold'],
  [/现货银|\u73b0\u8d27\u94f6/, 'silver'],
  [/沪金/, 'au'],
  [/沪银/, 'ag'],
  [/金银比|\u91d1\u94f6\u6bd4/, 'ratio'],
]

export function keyOfName(name) {
  for (const [re, key] of NAME_KEY) if (re.test(String(name || ''))) return key
  return null
}

/** §4 表格 -> 结构化关键位。 */
export function buildLevels(model) {
  const out = []
  for (const row of model?.levels?.rows || []) {
    const key = keyOfName(row.name)
    if (!key) continue
    const levels = []
    for (const s of row.support || []) levels.push({ value: s.n, role: '支撑' })
    if (row.pivot) levels.push({ value: row.pivot.n, role: '枢轴' })
    for (const r of row.resistance || []) levels.push({ value: r.n, role: '阻力' })
    if (row.target) levels.push({ value: row.target.n, role: '破位目标' })
    out.push({ key, name: row.name, levels })
  }
  return out
}

const fmt = (n, d = 2) =>
  Number(n).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: d })

const MOVE_THRESHOLD = { gold: 1.5, silver: 3, au: 1.5, ag: 3, ratio: 1.2 }
const LABEL = { gold: '现货金', silver: '现货银', au: '沪金主连', ag: '沪银主连', ratio: '金银比' }

function fresh(state, key, ttlMs) {
  const last = state.get(key) || 0
  if (Date.now() - last < ttlMs) return false
  state.set(key, Date.now())
  return true
}

/**
 * @param {{prev: Record<string, number>, quotes: Record<string, any>, levels: any[],
 *          dedupe: Map<string, number>}} input
 * @returns {Array<{kind:string,severity:string,title:string,text:string,meta:object}>}
 */
export function detectCrossings({ prev, quotes, levels, dedupe, onlyNearest = false }) {
  const events = []
  for (const group of levels) {
    const q = quotes[group.key]
    if (!q || q.price == null) continue
    const before = prev[group.key]
    if (before == null) continue
    const hits = []
    for (const lv of group.levels) {
      const v = lv.value
      if (!Number.isFinite(v) || v === 0) continue
      const crossedUp = before < v && q.price >= v
      const crossedDown = before > v && q.price <= v
      if (!crossedUp && !crossedDown) continue
      const dir = crossedUp ? '上破' : '跌破'
      const id = `${group.key}:${v}:${dir}`
      if (!fresh(dedupe, id, 6 * 3600 * 1000)) continue
      const high = (lv.role === '支撑' && crossedDown) || lv.role === '破位目标' || (lv.role === '枢轴')
      hits.push({
        kind: 'trigger',
        severity: high ? 'high' : 'medium',
        title: `${LABEL[group.key] || group.name} ${dir} ${lv.role} ${fmt(v)}`,
        text: `前值 ${fmt(before)} → 现价 ${fmt(q.price)}（${lv.role} ${fmt(v)}）`,
        meta: { key: group.key, price: q.price, level: v, role: lv.role, direction: crossedUp ? 'up' : 'down' },
      })
    }
    if (onlyNearest && hits.length > 1) {
      hits.sort((a, b) => Math.abs(a.meta.level - q.price) - Math.abs(b.meta.level - q.price))
      events.push(hits[0])
    } else {
      events.push(...hits)
    }
  }
  return events
}

/** 日内异动：单日涨跌超过该品种阈值时播报一次（4 小时内去重）。 */
export function detectMoves({ quotes, dedupe }) {
  const events = []
  for (const [key, q] of Object.entries(quotes)) {
    if (!q || q.chgPct == null) continue
    const th = MOVE_THRESHOLD[key]
    if (!th) continue
    if (Math.abs(q.chgPct) < th) continue
    const bucket = Math.floor(Date.now() / (4 * 3600 * 1000))
    if (!fresh(dedupe, `move:${key}:${bucket}`, 4 * 3600 * 1000)) continue
    events.push({
      kind: 'quote',
      severity: Math.abs(q.chgPct) >= th * 2 ? 'high' : 'medium',
      title: `${LABEL[key]} 日内 ${q.chgPct > 0 ? '+' : ''}${q.chgPct.toFixed(2)}%`,
      text: `现价 ${fmt(q.price)}，前收 ${fmt(q.prev)}（来源：${q.source}，等级 ${q.grade}）`,
      meta: { key, price: q.price, chgPct: q.chgPct },
    })
  }
  return events
}

/** 数据源状态变化（从好变坏 / 从坏变好）也进事件流，避免「静默失效」。 */
export function detectHealthChanges(prevHealth, nextHealth, dedupe) {
  const events = []
  for (const [name, h] of Object.entries(nextHealth || {})) {
    const before = prevHealth?.[name]
    if (before == null) continue
    if (before.ok === h.ok) continue
    if (!fresh(dedupe, `health:${name}:${h.ok}`, 10 * 60 * 1000)) continue
    events.push({
      kind: 'system',
      severity: h.ok ? 'low' : 'medium',
      title: `${name} ${h.ok ? '恢复' : '不可用'}`,
      text: h.ok ? `延迟 ${h.ms}ms` : String(h.error || '未知错误').slice(0, 160),
      meta: { source: name, ok: h.ok },
    })
  }
  return events
}