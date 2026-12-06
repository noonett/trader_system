/**
 * HTTP 层：静态 UI + JSON API + SSE。宿主插件和 dev server 共用。
 * 只注册固定路径（exact），不开放目录遍历。
 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.json': 'application/json; charset=utf-8',
}

function json(res, obj, code = 200) {
  const body = JSON.stringify(obj)
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
  res.end(body)
}

function staticFile(res, dir, name) {
  const file = path.join(dir, name)
  if (!file.startsWith(path.resolve(dir))) { res.writeHead(403); res.end(); return }
  fs.readFile(file, (err, buf) => {
    if (err) { res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' }); res.end('not found'); return }
    res.writeHead(200, {
      'Content-Type': MIME[path.extname(file)] || 'application/octet-stream',
      'Cache-Control': 'no-cache',
    })
    res.end(buf)
  })
}

function sse(req, res, svc) {
  res.writeHead(200, {
    'Content-Type': 'text/event-stream; charset=utf-8',
    'Cache-Control': 'no-cache, no-transform',
    Connection: 'keep-alive',
    'X-Accel-Buffering': 'no',
  })
  res.write('retry: 3000\n\n')
  res.write('event: hello\ndata: ' + JSON.stringify({ at: Date.now() }) + '\n\n')
  const off = svc.on((ev) => {
    try { res.write('data: ' + JSON.stringify(ev) + '\n\n') } catch {}
  })
  const hb = setInterval(() => { try { res.write(': hb\n\n') } catch {} }, 15000)
  const close = () => { clearInterval(hb); off() }
  req.on('close', close)
  req.on('error', close)
}

const fmt = (n, d = 2) => (n == null ? '—' : Number(n).toLocaleString('en-US', { maximumFractionDigits: d }))

/** 生成 §1 表格的一行草稿（只复制，不写文件——写入必须走 §0 协议）。 */
export function draftRow(snapshot) {
  const q = Object.fromEntries((snapshot.quotes || []).map((x) => [x.key, x]))
  const d = new Date()
  const date = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  const cells = [
    date,
    fmt(q.gold?.price), fmt(q.silver?.price), fmt(q.gold && q.silver ? q.gold.price / q.silver.price : null, 1),
    fmt(q.au?.price), fmt(q.ag?.price, 0), fmt(q.au?.oi, 0), fmt(q.ag?.oi, 0),
    fmt(q.brent?.price), fmt(q.tenY?.price), 'M',
  ]
  return '| ' + cells.join(' | ') + ' |'
}

export function createHandler(svc, { publicDir, prefix = '/alpha-dash' }) {
  return async function handler(req, res) {
    const url = new URL(req.url || '/', 'http://127.0.0.1')
    const p = url.pathname.replace(/\/+$/, '') || '/'
    try {
      if (p === prefix) return staticFile(res, publicDir, 'index.html')
      if (p === prefix + '/index.html') return staticFile(res, publicDir, 'index.html')
      if (p === prefix + '/app.js') return staticFile(res, publicDir, 'app.js')
      if (p === prefix + '/app.css') return staticFile(res, publicDir, 'app.css')
      if (p === prefix + '/launcher.js') return staticFile(res, publicDir, 'launcher.js')
      if (p === prefix + '/api/snapshot') return json(res, svc.getSnapshot())
      if (p === prefix + '/api/events') {
        const since = Number(url.searchParams.get('since') || 0)
        return json(res, { events: svc.getEvents({ since }) })
      }
      if (p === prefix + '/api/row') return json(res, { row: draftRow(svc.getSnapshot()) })
      if (p === prefix + '/api/beat') {
        try {
          const dir = path.join(process.env.DSH_HOME || path.join(os.homedir(), '.dsh'), 'alpha-dashboard')
          fs.mkdirSync(dir, { recursive: true })
          fs.appendFileSync(path.join(dir, 'beats.jsonl'), JSON.stringify({
            t: Date.now(),
            e: String(url.searchParams.get('e') || '').slice(0, 40),
            x: String(url.searchParams.get('x') || '').slice(0, 200),
            ua: String(req.headers['user-agent'] || '').slice(0, 90),
          }) + '\n', 'utf8')
        } catch {}
        res.writeHead(204, { 'Cache-Control': 'no-store' })
        return res.end()
      }
      if (p === prefix + '/api/refresh') {
        if (req.method !== 'POST') return json(res, { error: 'POST only' }, 405)
        const snap = await svc.refreshAll()
        return json(res, snap)
      }
      if (p === prefix + '/api/stream') return sse(req, res, svc)
      return json(res, { error: 'not found', path: p }, 404)
    } catch (err) {
      return json(res, { error: String(err && err.message ? err.message : err) }, 500)
    }
  }
}