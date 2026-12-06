/** 配置解析：环境变量 > $DSH_HOME/alpha-dashboard/config.json > 默认路径。 */
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export const DSH_HOME = process.env.DSH_HOME || path.join(os.homedir(), '.dsh')

const DEFAULT_MD = 'D:\\project_x\\research\\analysis\\precious_metals_dashboard.md'

const CANDIDATES = [
  process.env.ALPHA_DASH_MD,
  DEFAULT_MD,
  path.join(process.cwd(), 'research', 'analysis', 'precious_metals_dashboard.md'),
  path.join(process.cwd(), '..', 'research', 'analysis', 'precious_metals_dashboard.md'),
]

function firstExisting(list) {
  for (const p of list) {
    if (!p) continue
    try { if (fs.statSync(p).isFile()) return path.resolve(p) } catch {}
  }
  return DEFAULT_MD
}

export function loadConfig(overrides = {}) {
  const storageDir = path.join(DSH_HOME, 'alpha-dashboard')
  let fileCfg = {}
  try { fileCfg = JSON.parse(fs.readFileSync(path.join(storageDir, 'config.json'), 'utf8')) } catch {}
  const mdPath = firstExisting([overrides.mdPath, fileCfg.mdPath, ...CANDIDATES])
  return {
    mdPath,
    storageDir,
    quoteIntervalMs: fileCfg.quoteIntervalMs ?? 20000,
    newsIntervalMs: fileCfg.newsIntervalMs ?? 60000,
    fredIntervalMs: fileCfg.fredIntervalMs ?? 1800000,
    mdPollMs: fileCfg.mdPollMs ?? 15000,
    quoteTimeoutMs: fileCfg.quoteTimeoutMs ?? 10000,
    newsTimeoutMs: fileCfg.newsTimeoutMs ?? 10000,
    maxEvents: fileCfg.maxEvents ?? 600,
    ...overrides,
  }
}