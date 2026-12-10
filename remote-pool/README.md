# Camoufox 多实例并发 · 动态扩缩容 + 热池版

对外只开**一个 API**（默认 `127.0.0.1:8080`，经 frp 映射为 `8.137.162.154:14266`），
内部按需拉起/释放 Camoufox worker（默认热池 5 个预热，上限 20）。

```
                     ┌────────────── camoufox_gateway.py :8080 ──────────────┐
控制服务器 / 任意客户端 │  鉴权 · 会话路由 · 排队 · 回收 · 动态扩缩容        │
   ─────────────────► │                                                      │
    X-Session        ├─ 热池：8100-8104 预热常驻（首开 1-2s）              │
    X-API-Key        ├─ 冷启动：8105+ 按需拉起（首开 25-45s）              │
                     └─────────────────────────────────────────────────────┘
                          ▲ /admin/scale up|down  ▲ /admin/worker/release
```

**热启动实测（8GB 机器）**：预热 worker 首次 /open 约 1.2s（只需导航）；
冷启动 worker 首开约 25–45s（含浏览器拉起）。每个预热空闲 worker 占内存约 518MB，
因此 8GB 机器推荐热池 5（约 2.6GB）；15–20 个常驻需要 16–24GB 内存的机器。

## 1. 文件

| 文件 | 作用 |
|---|---|
| `camoufox_gateway.py` | **唯一入口**。鉴权、会话路由、排队、回收、动态扩缩容 |
| `camoufox_worker.py` | 单实例 worker，只监听回环，不要直接暴露 |
| `camoufox_client.py` | 客户端 SDK（会话自动管理） |
| `example_pool.py` | 并发 + 隔离演示 |
| `API.md` | 给 AI 智能体的接口文档 |
| `requirements.txt` | requests |

## 2. 启动（宿主机一条命令）

```powershell
set CAMOUFOX_API_KEY=你的强口令
set CAMOUFOX_HOT_POOL=5
python camoufox_gateway.py
```

默认热池 5：启动即预热 5 个 worker（浏览器已拉起，首开 1–2s）。
池满后按需冷启动拉起新 worker（上限 20）。设 `CAMOUFOX_HOT_POOL=0` 则完全按需。

## 3. 客户端用法

```python
from camoufox_client import CamoufoxRemote

api = CamoufoxRemote()
api.open("https://www.baidu.com")     # 自动分配 session（池空则自动拉起 worker）
api.fill("#kw", "关键词")
api.click("#su")
api.screenshot(path="a.png")
api.close()                            # 释放会话，worker 可复用

# 并发：new 多个对象即可
a, b = CamoufoxRemote(), CamoufoxRemote()
```

## 4. 管理接口（扩缩容 / 释放）

```bash
# 拉起 3 个预热 worker（prewarm=true 启动即拉浏览器）
curl -X POST http://8.137.162.154:14266/admin/scale \
  -H "X-API-Key: <KEY>" -H "Content-Type: application/json" \
  -d '{"action":"up","count":3,"prewarm":true}'

# 拉起 3 个懒启动 worker（首次用时才拉浏览器）
curl -X POST http://8.137.162.154:14266/admin/scale \
  -H "X-API-Key: <KEY>" -H "Content-Type: application/json" \
  -d '{"action":"up","count":3,"prewarm":false}'

# 释放 2 个空闲 worker
curl -X POST http://8.137.162.154:14266/admin/scale \
  -H "X-API-Key: <KEY>" -H "Content-Type: application/json" \
  -d '{"action":"down","count":2}'

# 释放全部空闲 worker
curl -X POST http://8.137.162.154:14266/admin/worker/release \
  -H "X-API-Key: <KEY>" -H "Content-Type: application/json" \
  -d '{"port":0}'

# 释放指定端口 worker
curl -X POST http://8.137.162.154:14266/admin/worker/release \
  -H "X-API-Key: <KEY>" -H "Content-Type: application/json" \
  -d '{"port":8100}'

# 释放全部（含占用中的）
curl -X POST http://8.137.162.154:14266/admin/worker/release \
  -H "X-API-Key: <KEY>" -H "Content-Type: application/json" \
  -d '{"all":true}'
```

## 5. 行为说明

| 场景 | 行为 |
|---|---|
| 首次 `/open`（池空） | 自动拉起 1 个 worker，再分配会话 |
| 池满时新会话 | 尝试拉起新 worker（未达上限）；达上限则排队，超时 → 503 |
| 请求不带 `X-Session` 调 `/open` | 自动分配空闲 worker 并新建 session |
| 带已知 `X-Session` | 粘到原 worker；未知 → 404 |
| `/open` 带 `X-Proxy` | 只分配绑定了同一代理的 worker；无则自动拉起一个带该代理的新 worker |
| `/open` 不带 `X-Proxy` | 只分配无代理 worker（出口可预期，不会被带代理 worker 掺入） |
| 同一 session 并发请求 | 串行化 |
| 会话空闲超过 `SESSION_TTL` | 会话自动回收，worker 回池 |
| **非核心** worker 空闲超过 `WORKER_IDLE_TTL` | 自动回收（进程终止，旧 session 复用 → 404） |
| **核心热池** worker | 永不自动回收（仅 `/admin/scale down` 或 release 可关） |
| `/admin/scale up` | 拉起 N 个 worker（不超过上限 20）；`proxy` 字段可注入出口代理 |
| `/admin/scale down` | 释放 N 个空闲 worker |
| `/admin/worker/release` | 按端口释放或释放全部 |
| `/admin/worker/proxy` | 给 worker 换代理 / 移除代理（同端口重启、新 tag，旧会话 404） |

### 代理出口（多 worker 多代理）

代理在浏览器启动时注入（Playwright/Firefox 内核限制：运行中不可切换），支持 socks5/http 带账号密码：

```bash
# 给不同 worker 分不同代理：调多次、每次带不同 proxy
POST /admin/scale {"action":"up","count":2,"prewarm":true,"proxy":"socks5://user:pass@ip:1080"}
POST /admin/scale {"action":"up","count":1,"prewarm":true,"proxy":"http://user:pass@ip:8080"}

# 客户端按代理选 worker：/open 带 X-Proxy 头（与拉起时字符串完全一致）
POST /open  头 X-Proxy: socks5://user:pass@ip:1080

# 换代理 / 移除代理（重启该 worker，约 25–45s）
POST /admin/worker/proxy {"port":8105,"proxy":"http://user:pass@ip:8080"}
POST /admin/worker/proxy {"port":8105,"proxy":""}
```

代理凭据在 /health、接口响应、网关日志中一律脱敏（`scheme://***@host:port`）。

## 6. 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `CAMOUFOX_API_KEY` | 空 | 必填；为空则所有受保护接口 401 |
| `CAMOUFOX_HOT_POOL` | 5 | 热池：预热常驻 worker 数（启动即拉起浏览器，首开 1–2s） |
| `CAMOUFOX_POOL_SIZE` | 0 | 额外懒启动 worker 数（首次使用才拉浏览器） |
| `CAMOUFOX_MAX_POOL` | 20 | worker 总上限 |
| `CAMOUFOX_WORKER_BASE_PORT` | 8100 | worker 起始端口 |
| `CAMOUFOX_PORT` / `CAMOUFOX_HOST` | 8080 / 127.0.0.1 | 网关监听 |
| `CAMOUFOX_QUEUE_TIMEOUT` | 120 | 池满排队秒数 |
| `CAMOUFOX_SESSION_TTL` | 1800 | 会话空闲回收秒数 |
| `CAMOUFOX_WORKER_IDLE_TTL` | 1800 | 非核心 worker 空闲回收秒数（核心热池不适用） |
| `CAMOUFOX_PROXY` | 空 | worker 内部变量：浏览器出口代理（由网关 /admin 接口设置，无需手动填） |

内存估算：预热 worker 约 518MB/个（空闲）；实际页面再加 100–300MB。
8GB 机器建议 `HOT_POOL=5`（约 2.6GB）；更大内存机器可提高热池。

## 8. 已验证行为（2026-12-09 实测）

隔离测试网关（`HOT_POOL=1`、`WORKER_IDLE_TTL=45`）实测：

- ✅ 非核心 worker（8201）空闲超 TTL 后被 sweeper 自动回收（日志 `recycled idle worker port=8201`）
- ✅ 核心热池 worker（8200）空闲远超 TTL（97s+）仍存活，不被回收
- ✅ 被回收 worker 上绑定的旧 session 复用时返回 404（`session not found or released`），需重新 /open
- ✅ 会话粘性：带 `X-Session` 复用同一 worker；会话关闭后 worker 可被新会话复用
- ✅ `/admin/worker/release {"all":true}` 释放全部（含占用中的）

## 9. 接口总览

| 方法 | 路径 | 鉴权 | 说明 |
|---|---|---|---|
| GET | `/health` | 无 | 池状态 |
| GET | `/sessions` | 需 Key | 当前会话列表 |
| POST | `/open` | 需 Key | 打开页面（可带 X-Session 复用） |
| POST | `/eval` | 需 Key + X-Session | 执行 JS |
| POST | `/screenshot` | 需 Key + X-Session | 截图 |
| POST | `/session/close` | 需 Key + X-Session | 释放会话 |
| POST | `/admin/scale` | 需 Key | 远程增减 worker |
| POST | `/admin/worker/release` | 需 Key | 远程释放 worker |
| POST | `/admin/worker/proxy` | 需 Key | 给 worker 换代理 / 移除代理（重启生效） |

> `/health` 的每个 worker 含 `mode`（`hot` 热启动 / `cold` 冷启动）、`ready`（浏览器是否已就绪）、
> `phase`（`hot-ready` / `hot-starting` / `cold-ready` / `cold-starting` / `down`），
> 可据此判断"哪些是热启动、能否立刻干活"。详见 `API.md` 3.1。

## 10. 运维

```powershell
# 停整池：杀网关父进程即可连带所有 worker
taskkill.exe /PID <网关父进程PID> /T /F
```

日志出现 `[gateway] spawned worker on port 8100` 即按需拉起成功。
frp 隧道无需改动，仍把 8080 映射出去即可（单入口不变）。

> AI生成