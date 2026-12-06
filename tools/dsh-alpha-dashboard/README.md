# dsh-alpha-dashboard · α 贵金属看板

把 `research/analysis/precious_metals_dashboard.md` 变成 DSH Web GUI 里**可实时刷新**的看板 + 事件流。

![看板](docs/dashboard.png)

- **数据**：京东金/银、沪金/沪银主连（含持仓）、金银比、布伦特、WTI、美元指数、COMEX 铜、美债 10Y；COT、仓单、宏观、四灯、关键位、待验证问题全部从看板 markdown 解析。
- **事件流**：行情异动、关键位穿越（看板 §4）、看板文件变更（§1 追加 / 四灯变化 / 问题出结果）、快讯（华尔街见闻 + 金十，按相关度打分过滤）、数据源健康。
- **不写文件**：本插件对看板**只读**。写入仍然走 §0 更新协议（AI/人 + git 提交）；界面里的「复制今日行」只生成草稿到剪贴板。

## 目录

```
lib/
  index.js      Cordis 插件入口：注册 /alpha-dash 路由 + 两条注入通道
  service.mjs   状态机：解析看板 / 抓行情 / 抓快讯 / 触发事件 / 持久化
  sources.mjs   数据源：新浪行情(GB18030) / FRED DGS10 / 华尔街见闻 / 金十
  triggers.mjs  事件引擎：关键位穿越、日内异动、数据源健康
  md.mjs        看板 markdown 解析器（容忍缺项，不改原文）
  http.mjs      静态 UI + JSON API + SSE
  config.mjs    配置解析
public/
  index.html app.css app.js   看板页面（无框架）
  launcher.js                注入 GUI 的右侧竖标签 + Shadow DOM 浮层（不用 iframe）
dev/serve.mjs   本地预览服务器（不依赖 DSH）
```

## 安装（桌面端）

插件目录已链接进 profile：`~/.dsh/profiles/desktop/node_modules/dsh-alpha-dashboard`，
并在 profile `package.json` 的 `dsh.profile.bundles` 里登记。**装完需要重启一次 DeepSeek Harness**
（宿主在启动时收集 bundle 与注入行；重启后右侧出现金色「α 贵金属看板」竖标签）。

手工安装等价步骤：

```powershell
# 1) 链接包
New-Item -ItemType Junction -Path "$env:USERPROFILE\.dsh\profiles\desktop\node_modules\dsh-alpha-dashboard" `
  -Target "D:\project_x\tools\dsh-alpha-dashboard"
# 2) 在 profile package.json 的 dsh.profile.bundles 里加 "dsh-alpha-dashboard"
# 3) 重启应用
```

卸载：从 `bundles` 里删掉这一项、删除 junction，重启。

## 使用

- 右侧竖标签点开，或 `Ctrl+Shift+A` 开关浮层；`Esc` 关闭。\n- 浮层是把看板页面搬进 **Shadow DOM** 直接渲染（不走 iframe）：桌面端主窗口是 `dsh-app://app`\n  自定义协议，iframe 到该协议的子文档会黑屏，所以注入脚本改为 fetch 页面后用 shadow root 承载，CSS 天然隔离。
- 顶部「刷新」= 立即重抓行情/快讯；「复制今日行」= 按 §1 表头生成一行 markdown（草稿）。
- 事件流可按 行情 / 新闻 / 阈值 / 看板 / 系统 过滤；新闻条目可点开原文。
- 不打开 GUI 也能直接访问：`http://127.0.0.1:<端口>/alpha-dash/`（需宿主运行中）。

本地预览（不装插件也能看）：

```powershell
cd D:\project_x\tools\dsh-alpha-dashboard
node dev/serve.mjs            # http://127.0.0.1:7801/alpha-dash/
```

## 配置

优先级：环境变量 / `overrides` > `$DSH_HOME/alpha-dashboard/config.json` > 默认值。

```json
{
  "mdPath": "D:\\project_x\\research\\analysis\\precious_metals_dashboard.md",
  "quoteIntervalMs": 20000,
  "newsIntervalMs": 60000,
  "mdPollMs": 15000,
  "maxEvents": 600
}
```

状态与会话日志在 `$DSH_HOME/alpha-dashboard/`（`state.json`、`events.jsonl`），可随时删除重置。

## 数据等级（沿用看板 §9）

| 等级 | 含义 | 本插件里的来源 |
|---|---|---|
| S | 官方/交易所 | FRED DGS10 |
| M | 转发/聚合 | 新浪行情（含沪金/银主连）、华尔街见闻、金十 |
| W | 自算 | 金银比 |
| U | 不确定 | 解析失败的字段（显示 `—`，不猜） |

> 注意：新浪是转发源，看板 §7.1 记录过它的串位前科（金 4201.15 / 银 5398.33）。
> 所以实时價只作「盘中参考」，**§1 收盘行仍以人工核验为准**；插件不会自动把实时价写进看板。

## 事件规则（防噪声）

- 关键位穿越：需前值/现价跨过阈值，同一条 6 小时内只播一次；启动时用 §1 最新收盘做一次「隔夜补播」。
- 日内异动：金/沪金 ≥1.5%、银/沪银 ≥3%、金银比 ≥1.2%，每品种每 4 小时一次。
- 快讯：相关度评分 ≥2 才进流（黄金/白银 +3、美联储 +2、通胀数据 +2…），A 股/欧债/费半等噪声直接丢弃。
- 数据源从好变坏、从坏变好各播一次，避免「静默失效」。

## 排障\n\n- **点开黑屏**：先确认浮层里有没有提示文字。新版会在加载失败时直接显示原因（页面 HTTP 状态 / 脚本加载失败 / 空页面）。\n- 注入日志：`$DSH_HOME/alpha-dashboard/beats.jsonl`，记录 `launcher / open / mounted / error / winerr`，\n  `mounted` 出现即说明浮层已挂上、看板脚本已执行；若一直是 `launcher` 而没有 `open`，说明点击没触发或注入脚本没跑。\n- 不打开浮层也能直接用：浏览器访问 `http://127.0.0.1:<GUI 端口>/alpha-dash`（插件路由不走宿主鉴权）。\n\n## 已知限制

- 只有桌面端/`dsh web` 同源页面能访问 `/alpha-dash`；跨端口访问会被宿主的 Host 校验拒绝。
- 上期所仓单、CFTC COT、官方进口盈亏仍是 §7.1 的缺口，插件不伪造，界面照实显示 `—`。
- 浏览器版（`dsh web`）走 `tapIndex` 注入；桌面版走 `webserver/index-inject` 注入行，两条通道都在 `lib/index.js` 里。