/** 本地预览：node dev/serve.mjs → http://127.0.0.1:7801/alpha-dash/ */
import http from 'node:http'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createService } from '../lib/service.mjs'
import { loadConfig } from '../lib/config.mjs'
import { createHandler } from '../lib/http.mjs'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const PORT = Number(process.env.ALPHA_DASH_PORT || 7801)
const cfg = loadConfig({
  storageDir: process.env.ALPHA_DASH_STORE || path.join(ROOT, '.devdata'),
})
const svc = createService(cfg)
const handler = createHandler(svc, { publicDir: path.join(ROOT, 'public'), prefix: '/alpha-dash' })

await svc.start()
http.createServer((req, res) => { handler(req, res) }).listen(PORT, '127.0.0.1', () => {
  console.log('[alpha-dash dev] http://127.0.0.1:' + PORT + '/alpha-dash/')
  console.log('[alpha-dash dev] md =', cfg.mdPath)
})