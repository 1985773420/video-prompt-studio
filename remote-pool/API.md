# Camoufox 远程浏览器池 · AI 智能体接口文档

> 本文档面向**AI 智能体 / 自动化程序**。你（或你调用的模型）只需会发 HTTP 请求，就能操作一个远程浏览器池：打开网页、读取内容、点击、填表、截图。

## 0. 当前部署信息

| 项 | 值 |
|---|---|
| 服务地址 | `http://8.137.162.154:14266`（frp 隧道，全程加密压缩） |
| 鉴权 | 请求头 `X-API-Key: YOUR_API_KEY` |
| 池规模 | 动态：默认热池 5 个预热 worker，上限 20，超出按需冷启动 |
| 热启动 | 首次 /open 约 1–2 秒（浏览器已预拉起，只需导航） |
| 冷启动 | 新拉起 worker 首开约 25–45 秒（含浏览器启动） |
| 会话模型 | 一个 `X-Session` = 一台专属浏览器 = 一个独立页面 |
| 网络 | 可打开中国境内站点；境外站点（google/github 等）会被宿主网络重置，需先给浏览器配代理 |

## 1. 核心概念（必读）

1. **单入口**：所有请求都发到同一个地址，池子自动给你分配浏览器，你不需要关心端口。
2. **会话**：首次 `POST /open` 不带 `X-Session`，服务会新建会话并在**响应里返回 `session` 值**；之后的所有请求（eval/screenshot/close）都把这个值放进请求头 `X-Session`，就始终用同一台浏览器——页面、Cookie、登录态保持连续。
3. **并发**：需要同时干 N 件互不干扰的事，就开 N 个会话（各自首次 `/open`），每个会话各占一台浏览器。
4. **串行**：同一个会话内，操作必须一步步来（一台浏览器同一时刻只有一个页面）。
5. **释放**：任务做完务必 `POST /session/close`，把浏览器让给别的任务；忘了我也会在空闲 60 分钟后自动回收。

## 2. 接口一览

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | `/health` | 无 | 池状态（几台浏览器、是否在线） |
| GET | `/sessions` | 需 Key | 当前活跃会话列表 |
| POST | `/open` | 需 Key | 打开网页；不带 X-Session 则新建会话；可选 `X-Proxy` 指定出口代理 |
| POST | `/eval` | 需 Key + X-Session | 在页面上执行 JavaScript，返回结果 |
| POST | `/screenshot` | 需 Key + X-Session | 截图，返回 PNG(base64) |
| POST | `/session/close` | 需 Key + X-Session | 释放会话 |
| POST | `/admin/scale` | 需 Key | 远程增减 worker（扩缩容；可带 proxy 拉起带代理 worker） |
| POST | `/admin/worker/release` | 需 Key | 远程释放 worker（指定端口或全部） |
| POST | `/admin/worker/proxy` | 需 Key | 给 worker 换代理 / 移除代理（重启该 worker） |

## 3. 接口详情与示例

以下示例用 `curl`（任何语言/任何智能体等价）。设：
`BASE=http://8.137.162.154:14266`，`KEY=YOUR_API_KEY`

### 3.1 GET /health — 池状态（探活用）

```bash
curl "$BASE/health"
```

响应（每个 worker 含 `mode`/`ready`/`phase` 显式区分热启动、冷启动）：

```json
{"ok": true, "pool_size": 5, "hot_pool": 5, "active_sessions": 0,
 "workers": [
  {"port": 8100, "alive": true, "session": null, "mode": "hot", "ready": true,
   "phase": "hot-ready", "prewarm": true, "core": true,
   "proxy": null, "tag": "w8100-cf254d", "idle_s": 12.3}]}
```

| 字段 | 含义 |
|---|---|
| `mode` | `hot` = 热启动（预预热 worker）；`cold` = 冷启动（懒启动 worker） |
| `ready` | 浏览器是否已就绪（`browser_started`）；`false` 表示仍在拉起中 |
| `phase` | 综合状态：`hot-ready` / `hot-starting` / `cold-ready` / `cold-starting` / `down` |
| `proxy` | 该 worker 的出口代理（**脱敏**：只显示 `socks5://***@ip:port`，不含账号密码）；`null` = 直连无代理 |
| `idle_s` | 该 worker 空闲秒数（自 `free_since` 起算） |

**判读口诀**：`mode` 看启动方式（热/冷），`ready` 看浏览器能不能立刻干活，`phase` 一句话概括。

### 3.2 POST /open — 打开网页（入口动作）

```bash
curl -X POST "$BASE/open" \
  -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.baidu.com"}'
```

请求体字段：`url`（必填）、`wait_until`（默认 `domcontentloaded`，可 `load`/`networkidle`）、`timeout_ms`（默认 60000）。

响应（**注意记住 `session`**）：

```json
{"ok": true, "url": "https://www.baidu.com/", "title": "百度一下，你就知道",
 "session": "YOUR_SESSION_ID", "worker": 8100}
```

带 `X-Session: <session>` 再次调用 = 在同一台浏览器上跳转到新网址。

**可选：指定出口代理**。请求头加 `X-Proxy: <代理串>`（如 `socks5://user:pass@ip:1080` 或 `http://ip:8080`）：

```bash
curl -X POST "$BASE/open" \
  -H "X-API-Key: $KEY" -H "X-Proxy: socks5://user:pass@YOUR_PROXY_HOST:1080" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.baidu.com"}'
```

行为：只会分配**绑定了同一代理**的 worker；没有则自动拉起一个带该代理的新 worker（预热，约 25–45s 后可用）。
不带 `X-Proxy` 则只用无代理 worker（出口可预期）。注意：`X-Proxy` 传的字符串必须与拉起 worker 时用的代理串**完全一致**；代理账号密码在 /health 中永远脱敏显示。

### 3.3 POST /eval — 执行 JavaScript（万能动作）

```bash
curl -X POST "$BASE/eval" \
  -H "X-API-Key: $KEY" -H "X-Session: YOUR_SESSION_ID" \
  -H "Content-Type: application/json" \
  -d '{"script": "document.title"}'
```

响应：

```json
{"ok": true, "result": "百度一下，你就知道"}
```

`script` 可以是任意表达式或 async 函数体，返回值会被序列化回来（支持返回 Promise）。

### 3.4 POST /screenshot — 截图

```bash
curl -X POST "$BASE/screenshot" \
  -H "X-API-Key: $KEY" -H "X-Session: YOUR_SESSION_ID" \
  -H "Content-Type: application/json" \
  -d '{"full_page": true}'
```

响应：

```json
{"ok": true, "png_base64": "iVBORw0KGgo..."}
```

请求体：`url`（可选，给了就先跳转再截）、`full_page`（默认 true 整页，false 只截视口）。

### 3.5 POST /session/close — 释放浏览器

```bash
curl -X POST "$BASE/session/close" \
  -H "X-API-Key: $KEY" -H "X-Session: YOUR_SESSION_ID"
```

响应：`{"ok": true, "closed": "s3f8a1c2..."}`

### 3.6 GET /sessions — 看当前活跃会话

```bash
curl "$BASE/sessions" -H "X-API-Key: $KEY"
```

### 3.7 POST /admin/scale — 远程扩缩容（可带代理）

按需增减 worker 数量（上限 20，默认池 0）。`proxy` 字段：给本次拉起的 worker 注入出口代理，
支持 `socks5://user:pass@host:port` / `http://user:pass@host:port` / `host:port`（默认 http）。
**调多次、每次带不同 proxy，即可给不同 worker 分配不同代理。**

```bash
# 拉起 2 个走 socks5 代理的预热 worker
curl -X POST "$BASE/admin/scale" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"action": "up", "count": 2, "prewarm": true, "proxy": "socks5://user:pass@YOUR_PROXY_HOST:1080"}'

# 再拉 1 个走 http 代理的 worker
#   -d '{"action": "up", "count": 1, "prewarm": true, "proxy": "http://user:pass@1.2.3.4:8080"}'

# 拉起 3 个无代理懒启动 worker（不带 proxy 字段）
curl -X POST "$BASE/admin/scale" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"action": "up", "count": 3}'

# 释放 2 个空闲 worker
curl -X POST "$BASE/admin/scale" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"action": "down", "count": 2}'
```

响应：

```json
{"ok": true, "action": "up", "added": 2, "mode": "hot", "proxy": "socks5://***@YOUR_PROXY_HOST:1080", "current": 7, "max": 20}
```

| 字段 | 说明 |
|---|---|
| `action` | `up` 或 `down` |
| `count` | 增减数量 |
| `added`/`released` | 实际增减数 |
| `mode` | `hot` = 预热（prewarm=true）；`cold` = 懒启动 |
| `current` | 当前 worker 总数 |
| `max` | 上限（20） |

### 3.8 POST /admin/worker/release — 远程释放 worker

```bash
# 释放全部空闲 worker
curl -X POST "$BASE/admin/worker/release" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"port": 0}'

# 释放指定端口 worker（占用中的会话先关闭）
curl -X POST "$BASE/admin/worker/release" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"port": 8100}'

# 释放全部 worker（含占用中的）
curl -X POST "$BASE/admin/worker/release" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"all": true}'
```

响应：

```json
{"ok": true, "released": 3, "all_idle": true}
```

| 参数 | 说明 |
|---|---|
| `port` | 指定端口释放；`0` 表示释放全部空闲 |
| `all` | `true` 释放全部（含占用中的） |

### 3.9 POST /admin/worker/proxy — 给 worker 换代理 / 移除代理

代理在浏览器启动时注入，运行中不可切换，因此换代理 = 重启该 worker（同端口、新 tag）。
其上旧会话按现有语义返回 404，需重新 `/open`。预热 worker 重启约 25–45s。

```bash
# 把 8105 换成 http 代理
curl -X POST "$BASE/admin/worker/proxy" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"port": 8105, "proxy": "http://user:pass@1.2.3.4:8080"}'

# 移除代理改为直连（proxy 传空串）
curl -X POST "$BASE/admin/worker/proxy" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"port": 8105, "proxy": ""}'
```

响应：

```json
{"ok": true, "port": 8105, "proxy": "http://***@1.2.3.4:8080", "restarted": true}
```

> 注意：worker 的 prewarm/core 属性在重启后保留；核心热池 worker 也可以这样换代理。
> 代理凭据不会出现在任何接口返回或日志中（一律脱敏为 `scheme://***@host:port`）。

### 3.10 多节点模式：每个节点绑定一个专属 worker（按需）

推荐用法：**5 个热池 worker 常驻（直连），每个代理节点按需绑定一个专属 worker**——用哪个节点就拉起哪个，不用的自然闲置（30 分钟自动回收）。

节点清单见包内 `nodes.json`（26 个日本节点，含端口/代理 URL）。

**方式 A：显式拉起（推荐，可控预热量与数量）**

```bash
# 给节点 23013 拉起一个专属 worker（prewarm=false 用前不占浏览器内存）
curl -X POST "$BASE/admin/scale" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"action": "up", "count": 1, "prewarm": false, "proxy": "socks5://YOUR_PROXY_HOST:23013"}'
```

**方式 B：直接访问（自动按需绑定）**

```bash
# 池里没有绑定该节点的 worker 时自动拉起一个（预热），有则直接复用
curl -X POST "$BASE/open" \
  -H "X-API-Key: $KEY" -H "X-Proxy: socks5://YOUR_PROXY_HOST:23013" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.google.com"}'
```

**怎么确认节点绑定情况**

```bash
curl "$BASE/health"
# 每个 worker 的 proxy 字段就是它绑定的节点（脱敏显示）；null = 直连
```

**内存规则（8GB 机器）**：冷 worker（未用）约 90MB/个；浏览器一旦拉起约 500MB+/个，同时在线浏览器建议 ≤ 8–10 个。所以「节点全绑定」用冷启动按需拉起，不要一次性预热全部节点。

**线路质量提示**：这批共享线路可用窗口短（实测 6 分钟内 CONNECT 窗口仅 2 次），单页加载可能撞不上窗口而超时，建议应用层对 `/open` 超时做重试；节点 23013 已实测完整打开过 Google（HTTP 200）。

## 4. 错误码

| 码 | 含义 | 智能体应如何处理 |
|---|---|---|
| 401 | Key 错误 | 检查 `X-API-Key`，不要重试 |
| 400 | 缺 `X-Session` | 先 `/open` 拿 session |
| 404 | session 不存在/已回收 | 重新 `/open` 新建会话，重放任务 |
| 503 | 池满（排队超时） | 等 10–30s 后重试，或先 close 闲置会话 |
| 502 | worker 无响应 | 等 5s 重试；连续失败则查 `/health` |
| 500 | 页面层错误（超时/JS 异常/站点被墙 reset） | 看返回体 `detail`；换站重试或延长 `timeout_ms` |

## 5. 智能体最佳实践

1. **任务生命周期**：`open → (eval)* → close`。一个任务从头到尾一个 session，不要跨任务复用。
2. **并发**：要并行就多开会话（每个独立 open），池按需拉起 worker（上限 20）；达到上限会排队，最长排 300s，超了报 503。
3. **等待页面**：不要死等，用 `wait_until: "networkidle"` 打开，或 eval 里 `await new Promise(r=>setTimeout(r,2000))`。
4. **常见操作 JS 速查**：

```js
// 取文本 / 取属性
document.querySelector('h1')?.innerText
// 列表抓取（返回数组）
[...document.querySelectorAll('.item')].map(e => e.innerText)
// 点击
document.querySelector('#btn')?.click()
// 填输入框（记得触发事件）
const e = document.querySelector('#kw'); e.value='词'; e.dispatchEvent(new Event('input',{bubbles:true}));
// 滚到底
window.scrollTo(0, document.body.scrollHeight); 'ok'
// 等待
new Promise(r => setTimeout(r, 2000))
// 取 cookie
document.cookie
```

5. **不要**在 `eval` 里发无限循环/长阻塞脚本（会占死浏览器）；单次 eval 建议 ≤ 90s。
6. **境外站**会 `NS_ERROR_NET_RESET`（宿主网络限制，非接口故障）。要访问境外站点，需要先为浏览器配代理（当前未配）。
7. 截图很大（整页可达数 MB base64），不需要视觉确认就别截。

## 6. Python 快速开始

```python
from camoufox_client import CamoufoxRemote   # 本包附带，仅依赖 requests

api = CamoufoxRemote()                       # 已内置地址与 Key
api.open("https://www.baidu.com")            # 自动管理 session
print(api.title())                            # '百度一下，你就知道'
api.fill("#kw", "具身智能")                   # 填搜索框
api.click("#su"); api.wait(2000)             # 点搜索 + 等 2 秒
api.screenshot(path="result.png")            # 截图落盘
api.close()                                  # 释放浏览器
```

## 7. 实测压测数据（2026-12-09，8GB 机器，12 worker 池）

| 指标 | 数值 |
|---|---|
| 同时在线不同页面数 | **10**（百度/腾讯/搜狐/网易/新浪/知乎/B站/京东/淘宝/Gitee） |
| 失败数 | 2（CSDN 超时、hao123 500，内存逼近 944MB 底线时） |
| 单页冷启动耗时 | 25–120s（重站如淘宝 73s、Gitee 30s） |
| 单页内存占用 | 约 300–650MB（含浏览器进程） |
| 12 worker 满载内存 | 约 3.3GB（从 4.4GB 空闲降到 ~1GB） |
| 安全建议 | 生产池 **8–10**；跑轻页面可到 12；重页面（电商/视频）建议 6–8 |

**结论**：8GB 机器上 10 个不同页面可同时在线且各自独立；12 个能开但内存贴底线。生产建议 8–10 worker。

## 8. 可直接粘贴给其他 AI 智能体的工具说明（系统提示词模板）

> 你可以调用一个远程浏览器池服务来上网操作。服务地址 `http://8.137.162.154:14266`，所有请求带请求头 `X-API-Key: YOUR_API_KEY`。
> 使用流程：
> 1. `POST /open`，body `{"url":"..."}`，不带 X-Session → 响应里拿 `session`；
> 2. 后续 `POST /eval`（body `{"script":"JS代码}"）读页面/点击/填表，都带请求头 `X-Session: <session>`；
> 3. 需要画面时 `POST /screenshot`；
> 4. 任务结束 `POST /session/close` 释放。
> 管理（可选）：`POST /admin/scale` body `{"action":"up","count":N}` 拉起 N 个 worker；`{"action":"down","count":N}` 释放 N 个空闲；`POST /admin/worker/release` body `{"port":0}` 释放全部空闲、`{"all":true}` 释放全部。池上限 20，默认 0，首次 open 自动拉起 1 个。
> 注意：同一 session 只能串行操作；要并发就多开几个 session；收到 404 就重新 open；503 等半分钟重试；境外网站打不开是环境限制。

> AI生成
