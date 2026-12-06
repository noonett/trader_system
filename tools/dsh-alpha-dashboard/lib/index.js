/**
 * DSH 宿主插件（Cordis）：把 α 看板挂到 Web GUI 上。
 *
 * 两条注入通道都走（与 dsh-whale-widget 相同的实证路径）：
 *  1. web 形态：webServer.tapIndex 往 index.html 里塞 <script src>
 *  2. 桌面形态（Electron）：webserver/index-inject 结构化行（宿主启动时收集一次）
 * 两者都去重，谁先生效谁算。
 */
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createService } from './service.mjs'
import { loadConfig } from './config.mjs'
import { createHandler } from './http.mjs'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const PUBLIC = path.join(ROOT, 'public')
const PREFIX = '/alpha-dash'

const ROW_TEXT =
  '(function(){try{var d=document.body||document.documentElement;if(!d)return;' +
  'if(document.querySelector("script[data-alpha-dash]"))return;' +
  'var s=document.createElement("script");s.src="' + PREFIX + '/launcher.js";s.async=true;' +
  's.setAttribute("data-alpha-dash","1");s.onerror=function(){};d.appendChild(s)}catch(e){}})()'

const PATHS = [
  PREFIX,
  PREFIX + '/',
  PREFIX + '/index.html',
  PREFIX + '/app.js',
  PREFIX + '/app.css',
  PREFIX + '/launcher.js',
  PREFIX + '/api/snapshot',
  PREFIX + '/api/events',
  PREFIX + '/api/row',
  PREFIX + '/api/refresh',
  PREFIX + '/api/beat',
  PREFIX + '/api/stream',
]

export default {
  name: 'dsh-alpha-dashboard',
  apply(root) {
    const disposers = []
    try { root.effect(() => () => { for (const d of disposers) { try { d() } catch {} } }) } catch {}

    // ① 桌面端注入行：必须尽早注册（宿主启动时一次性收集）
    try {
      disposers.push(root.on('webserver/index-inject', (table) => {
        if (!Array.isArray(table)) return
        for (const row of table) {
          if (row && row.kind === 'script' && typeof row.text === 'string' && row.text.indexOf('/alpha-dash/launcher.js') >= 0) return
        }
        table.push({ kind: 'script', placement: 'body', text: ROW_TEXT })
      }))
    } catch (err) {
      console.warn('[alpha-dash] index-inject 通道不可用：', err && err.message)
    }

    const boot = (ctx) => {
      try {
        const cfg = loadConfig()
        const svc = createService(cfg)
        svc.start().catch((err) => console.warn('[alpha-dash] 服务启动失败：', err))
        disposers.push(() => svc.stop())
        const handler = createHandler(svc, { publicDir: PUBLIC, prefix: PREFIX })
        for (const p of PATHS) {
          try { disposers.push(ctx.webServer.register({ kind: 'exact', path: p, handler })) }
          catch (err) { console.warn('[alpha-dash] 路由注册失败', p, err && err.message) }
        }
        try {
          disposers.push(ctx.webServer.tapIndex((html) => {
            if (typeof html !== 'string' || html.indexOf('/alpha-dash/launcher.js') >= 0) return html
            const tag = '<script defer src="' + PREFIX + '/launcher.js"></script>'
            return html.indexOf('</body>') >= 0 ? html.replace('</body>', tag + '</body>') : html + tag
          }))
        } catch (err) { console.warn('[alpha-dash] tapIndex 不可用：', err && err.message) }
        console.log('[alpha-dash] 已挂载 ' + PREFIX + ' · ' + cfg.mdPath)
      } catch (err) {
        console.warn('[alpha-dash] 初始化异常：', (err && err.stack) || err)
      }
    }

    if (typeof root.inject === 'function') root.inject(['webServer'], boot)
    else boot(root)
  },
}