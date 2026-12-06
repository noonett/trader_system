/* 注入到 DSH Web GUI 的入口。
 *
 * 不用 iframe：桌面端主窗口是 dsh-app://app 自定义协议，iframe 到该协议的
 * 子文档行为不可靠（实测黑屏）。改为把看板页面搬进 Shadow DOM 直接渲染，
 * CSS 天然隔离，脚本以 module 方式在页面里执行。
 *
 * 任何失败都要「看得见」：面板里显示原因，同时 POST /api/beat 落一条日志，
 * 方便事后判断是注入没跑、还是页面没起来。
 */
(function () {
  if (window.__alphaDashLauncher) return
  window.__alphaDashLauncher = true
  var BASE = '/alpha-dash'
  var Z = 2147483000

  function beat(e, extra) {
    try {
      fetch(BASE + '/api/beat?e=' + encodeURIComponent(e) + '&x=' + encodeURIComponent(extra || ''), { method: 'GET', cache: 'no-store' }).catch(function () {})
    } catch (err) {}
  }
  beat('launcher')

  var css = document.createElement('style')
  css.setAttribute('data-alpha-dash', '1')
  css.textContent = [
    '.adash-tab{position:fixed;right:0;top:38%;z-index:' + Z + ';appearance:none;border:0;cursor:pointer;',
    'writing-mode:vertical-rl;letter-spacing:3px;font:600 12px/1 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;',
    'color:#1a1405;background:linear-gradient(180deg,#f2cc63,#c99a1e);padding:14px 7px;border-radius:12px 0 0 12px;',
    'box-shadow:-4px 0 18px rgba(0,0,0,.35),0 0 0 1px rgba(255,255,255,.12) inset;transition:padding .15s,box-shadow .15s;}',
    '.adash-tab:hover{padding-right:10px;box-shadow:-6px 0 24px rgba(0,0,0,.45),0 0 0 1px rgba(255,255,255,.2) inset;}',
    '.adash-tab b{font-size:15px;letter-spacing:0;display:block;margin-bottom:6px;}',
    '.adash-backdrop[hidden]{display:none;}',
    '.adash-backdrop{position:fixed;inset:0;z-index:' + (Z + 1) + ';background:rgba(4,6,9,.62);backdrop-filter:blur(3px);',
    'display:flex;align-items:stretch;justify-content:stretch;padding:18px;animation:adash-fade .18s ease;}',
    '.adash-frame{position:relative;flex:1;border-radius:14px;overflow:hidden;border:1px solid #2c3542;',
    'box-shadow:0 30px 80px rgba(0,0,0,.6);background:#0a0c0f;animation:adash-pop .2s ease;}',
    '.adash-frame iframe{width:100%;height:100%;border:0;display:block;background:#0a0c0f;}',
    '.adash-loading,.adash-err{position:absolute;inset:0;display:flex;flex-direction:column;gap:10px;align-items:center;justify-content:center;',
    'color:#8b95a3;font:13px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;padding:24px;text-align:center;}',
    '.adash-err a{color:#e8b93e;text-decoration:none;}',
    '.adash-err code{color:#e8b93e;background:#161c23;padding:2px 6px;border-radius:5px;font-size:11px;}',
    '@keyframes adash-fade{from{opacity:0}to{opacity:1}}',
    '@keyframes adash-pop{from{transform:scale(.985);opacity:.6}to{transform:none;opacity:1}}',
  ].join('')
  document.head.appendChild(css)

  var btn = document.createElement('button')
  btn.className = 'adash-tab'
  btn.type = 'button'
  btn.title = 'α 贵金属看板（Ctrl+Shift+A）'
  btn.innerHTML = '<b>α</b>贵金属看板'
  document.body.appendChild(btn)

  var overlay = null
  var mounted = false

  function showError(why, detail) {
    if (!overlay) return
    var frame = overlay.querySelector('.adash-frame')
    frame.innerHTML = '<div class="adash-err"><div>看板没加载出来</div>' +
      '<div>' + why + '</div>' + (detail ? '<div><code>' + String(detail).slice(0, 240) + '</code></div>' : '') +
      '<div><a href="' + BASE + '" target="_blank" rel="noreferrer">在新窗口直接打开</a></div></div>'
    beat('error', why + '|' + String(detail || '').slice(0, 120))
  }

  function mount(frame) {
    Promise.all([
      fetch(BASE, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('页面 HTTP ' + r.status) ; return r.text() }),
      fetch(BASE + '/app.css', { cache: 'no-store' }).then(function (r) { return r.ok ? r.text() : '' }),
    ]).then(function (res) {
      var html = res[0]
      var cssText = res[1]
      var doc = new DOMParser().parseFromString(html, 'text/html')
      var body = doc.body
      if (!body) throw new Error('页面里没有 body')
      body.querySelectorAll('script').forEach(function (s) { s.remove() })
      frame.innerHTML = ''
      var host = document.createElement('div')
      host.style.cssText = 'width:100%;height:100%;background:#0a0c0f;color:#e7eaee;font:13px/1.45 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;'
      frame.appendChild(host)
      var shadow = host.attachShadow({ mode: 'open' })
      var style = document.createElement('style')
      style.textContent = (cssText || '').replace(/:root\b/g, ':host')
      shadow.appendChild(style)
      var wrap = document.createElement('div')
      wrap.className = 'adash-scope'
      wrap.style.cssText = 'height:100%;overflow:auto;background:#0a0c0f;'
      wrap.innerHTML = body.innerHTML
      shadow.appendChild(wrap)
      mounted = true
      window.__ALPHA_ROOT__ = shadow
      window.__ALPHA_EMBED__ = true
      var s = document.createElement('script')
      s.type = 'module'
      s.src = BASE + '/app.js'
      s.onerror = function () { showError('看板脚本加载失败', BASE + '/app.js') }
      shadow.appendChild(s)
      beat('mounted')
    }).catch(function (e) { showError('页面加载失败', e && e.message) })
  }

  function open() {
    if (overlay) { overlay.hidden = false; return }
    overlay = document.createElement('div')
    overlay.className = 'adash-backdrop'
    overlay.innerHTML = '<div class="adash-frame"><div class="adash-loading">正在加载看板…</div></div>'
    overlay.addEventListener('mousedown', function (e) { if (e.target === overlay) close() })
    document.body.appendChild(overlay)
    beat('open')
    mount(overlay.querySelector('.adash-frame'))
  }
  function close() { if (overlay) overlay.hidden = true }

  btn.addEventListener('click', function () { if (overlay && !overlay.hidden) close(); else open() })
  window.addEventListener('keydown', function (e) {
    if (e.ctrlKey && e.shiftKey && (e.key === 'A' || e.key === 'a')) { e.preventDefault(); if (overlay && !overlay.hidden) close(); else open() }
    else if (e.key === 'Escape' && overlay && !overlay.hidden) close()
  })
  window.addEventListener('message', function (e) { if (e.data && e.data.type === 'alpha-dash-close') close() })
  window.addEventListener('alpha-dash-close', function () { close() })
  window.addEventListener('error', function (e) { if (overlay && !overlay.hidden && !mounted) beat('winerr', String(e.message || '').slice(0, 120)) })
})()