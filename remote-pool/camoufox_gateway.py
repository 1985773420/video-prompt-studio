# -*- coding: utf-8 -*-
"""
camoufox_gateway.py — 单入口 + 动态扩缩容池网关

对外只暴露一个 API（默认 127.0.0.1:8080），内部按需拉起/释放 Camoufox worker。
特性：
  · 默认池 0：启动不拉 worker，首次 /open 自动拉起 1 个（懒启动）
  · 远程扩缩容：POST /admin/scale 按需增减 worker，上限 20
  · 远程释放：POST /admin/worker/release 释放指定或全部 worker
  · 会话粘性：同一 X-Session 始终落到同一 worker，页面/登录态不串
  · 空闲回收：会话超过 TTL 无请求，自动释放 worker

启动：
    set CAMOUFOX_API_KEY=强口令
    python camoufox_gateway.py

环境变量：
    CAMOUFOX_API_KEY         必填，对外 Key
    CAMOUFOX_MAX_POOL        worker 上限，默认 20
    CAMOUFOX_POOL_SIZE       初始 worker 数，默认 0（按需拉起）
    CAMOUFOX_WORKER_BASE_PORT worker 起始端口，默认 8100
    CAMOUFOX_PORT            网关端口，默认 8080
    CAMOUFOX_HOST            网关地址，默认 127.0.0.1
    CAMOUFOX_QUEUE_TIMEOUT   池满时新会话最长等待秒数，默认 120
    CAMOUFOX_SESSION_TTL     会话空闲回收秒数，默认 1800
"""
import os
import sys
import time
import uuid
import asyncio
import contextlib
import subprocess

import requests
from urllib.parse import urlparse
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

MAX_POOL = int(os.environ.get("CAMOUFOX_MAX_POOL", "20"))
INITIAL_POOL = int(os.environ.get("CAMOUFOX_POOL_SIZE", "0"))
HOT_POOL = int(os.environ.get("CAMOUFOX_HOT_POOL", "5"))   # 核心热池：预热常驻，永不自动回收
BASE_PORT = int(os.environ.get("CAMOUFOX_WORKER_BASE_PORT", "8100"))
API_KEY = os.environ.get("CAMOUFOX_API_KEY", "")
PORT = int(os.environ.get("CAMOUFOX_PORT", "8080"))
HOST = os.environ.get("CAMOUFOX_HOST", "127.0.0.1")
QUEUE_TIMEOUT = float(os.environ.get("CAMOUFOX_QUEUE_TIMEOUT", "120"))
SESSION_TTL = float(os.environ.get("CAMOUFOX_SESSION_TTL", "1800"))       # 会话空闲回收
WORKER_IDLE_TTL = float(os.environ.get("CAMOUFOX_WORKER_IDLE_TTL", "1800"))  # worker 空闲回收（核心池不适用）
HERE = os.path.dirname(os.path.abspath(__file__))

workers = []          # [{"port", "base", "session", "prewarm", "core", "tag", "free_since"}]
procs = {}            # port -> subprocess.Popen
sessions = {}         # sid -> {"worker": port, "tag": worker_tag, "last": ts, "lock": asyncio.Lock()}
alloc_lock = asyncio.Lock()
_port_cursor = BASE_PORT  # 下一个可用端口


def _auth(key):
    if not API_KEY or key != API_KEY:
        raise HTTPException(401, "unauthorized")


def _health(port, timeout=3):
    """读取 worker /health（含 browser_started 等就绪字段）。"""
    try:
        r = requests.get(f"http://127.0.0.1:{port}/health", timeout=timeout)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None


def _alive(port, timeout=3):
    return _health(port, timeout=timeout) is not None


def _next_port():
    global _port_cursor
    p = _port_cursor
    _port_cursor += 1
    return p


def _new_tag(port):
    """给 worker 一个唯一标签（端口 + 短 uuid），会话绑定此标签防止用错实例。"""
    return f"w{port}-{uuid.uuid4().hex[:6]}"


def _mask_proxy(raw):
    """脱敏：只回显 scheme://host:port，凭据打码为 ***。"""
    if not raw:
        return None
    s = raw.strip()
    if "://" not in s:
        s = "http://" + s
    u = urlparse(s)
    scheme = u.scheme or "http"
    host = u.hostname or ""
    if not host:
        return None
    default_port = {"http": 80, "https": 443, "socks5": 1080, "socks4": 1080}.get(scheme, 1080)
    port = u.port or default_port
    cred = "***@" if (u.username or u.password) else ""
    return f"{scheme}://{cred}{host}:{port}"


def _spawn_worker(port, prewarm=False, core=False, proxy=None):
    """拉起一个 worker 子进程。prewarm=True 启动即拉浏览器；core=True 永不自动回收；
    proxy=socks5://user:pass@host:port 或 http://...，注入浏览器出口代理（启动时生效）。"""
    env = dict(os.environ)
    env["CAMOUFOX_PREWARM"] = "1" if prewarm else ""
    env["CAMOUFOX_PROXY"] = proxy or ""
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "camoufox_worker:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=HERE,
        env=env,
    )
    procs[port] = proc
    workers.append({"port": port, "base": f"http://127.0.0.1:{port}",
                    "session": None, "prewarm": prewarm, "core": core,
                    "proxy": proxy,
                    "tag": _new_tag(port), "free_since": time.time()})
    print(f"[gateway] spawned worker {port} tag={workers[-1]['tag']} "
          f"(pid={proc.pid}, prewarm={prewarm}, core={core}, proxy={_mask_proxy(proxy)})")


def _kill_worker(port):
    """终止指定 worker，清理其会话和进程。"""
    # 先释放占用该 worker 的会话
    for sid, info in list(sessions.items()):
        if info["worker"] == port:
            sessions.pop(sid, None)
    # 终止进程
    proc = procs.pop(port, None)
    if proc:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    workers[:] = [w for w in workers if w["port"] != port]
    print(f"[gateway] killed worker on port {port}")


async def _wait_ready(port, timeout=150):
    """等待 worker 就绪。带代理的 worker 预热更慢，默认等 150s。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _alive(port):
            return True
        await asyncio.sleep(0.5)
    return False


async def _ensure_pool():
    """确保池非空：如果池空且未达上限，拉起 1 个 worker。"""
    async with alloc_lock:
        if not workers and len(procs) < MAX_POOL:
            port = _next_port()
            _spawn_worker(port)
            await _wait_ready(port)


def _forward(port, path, payload, timeout):
    try:
        r = requests.post(f"http://127.0.0.1:{port}{path}", json=payload, timeout=timeout)
    except requests.RequestException as e:
        raise HTTPException(502, f"worker {port} unreachable: {e}")
    if r.status_code != 200:
        raise HTTPException(r.status_code, r.text[:800])
    return r.json()


def _release(sid):
    info = sessions.pop(sid, None)
    if info:
        for w in workers:
            if w["session"] == sid:
                w["session"] = None
                w["free_since"] = time.time()
    return info


async def _acquire(sid, proxy=None):
    """返回 (sid, info, created)。给 sid 就复用；不给就分配空闲 worker。
    proxy：X-Proxy 指定的出口代理；只分配绑定了该代理的 worker，无则拉起新的；
    不带 X-Proxy 只分配无代理 worker（保证出口可预期）。"""
    await _ensure_pool()
    deadline = time.time() + QUEUE_TIMEOUT
    while True:
        async with alloc_lock:
            now = time.time()
            if sid:
                info = sessions.get(sid)
                if not info:
                    raise HTTPException(404, f"session '{sid}' not found or released")
                # 校验：会话绑定的 worker 标签必须与当前 worker 一致（防止用错 worker）
                w = next((w for w in workers if w["port"] == info["worker"]), None)
                if not w or w.get("tag") != info.get("tag"):
                    sessions.pop(sid, None)
                    raise HTTPException(404, f"session '{sid}' expired (worker recycled), reopen")
                info["last"] = now
                return sid, info, False
            # 代理匹配：带 X-Proxy → 只用绑定了该代理的空闲 worker；不带 → 只用无代理 worker
            if proxy:
                cands = [w for w in workers if w["session"] is None and w.get("proxy") == proxy]
            else:
                cands = [w for w in workers if w["session"] is None and not w.get("proxy")]
            for w in cands:
                new = "s" + uuid.uuid4().hex[:12]
                info = {"worker": w["port"], "tag": w.get("tag"), "last": now, "lock": asyncio.Lock()}
                sessions[new] = info
                w["session"] = new
                w.pop("free_since", None)
                return new, info, True
            # 无匹配 worker 且未达上限 → 拉起新 worker（带代理的预热拉起，加速首次可用）
            if len(procs) < MAX_POOL:
                port = _next_port()
                _spawn_worker(port, prewarm=bool(proxy), proxy=proxy or None)
                ok = await _wait_ready(port)
                if not ok or not _alive(port):
                    _kill_worker(port)          # 启动失败（如代理参数被拒）不留僵尸
                    raise HTTPException(502, "worker failed to start (proxy rejected/unreachable?)")
                for w in workers:
                    if w["session"] is None and w["port"] == port:
                        new = "s" + uuid.uuid4().hex[:12]
                        info = {"worker": port, "tag": w.get("tag"), "last": now, "lock": asyncio.Lock()}
                        sessions[new] = info
                        w["session"] = new
                        w.pop("free_since", None)
                        return new, info, True
            if time.time() > deadline:
                raise HTTPException(503, "pool busy: all workers in use, retry later")
        await asyncio.sleep(0.2)


def _need(sid):
    if not sid:
        raise HTTPException(400, "missing X-Session header")
    info = sessions.get(sid)
    if not info:
        raise HTTPException(404, f"session '{sid}' not found or released")
    w = next((w for w in workers if w["port"] == info["worker"]), None)
    if not w or w.get("tag") != info.get("tag"):
        sessions.pop(sid, None)
        raise HTTPException(404, f"session '{sid}' expired (worker recycled), reopen")
    return info


async def _call(sid, info, path, payload, timeout):
    async with info["lock"]:
        info["last"] = time.time()
        return await asyncio.to_thread(_forward, info["worker"], path, payload, timeout)


async def _sweeper():
    while True:
        await asyncio.sleep(30)
        now = time.time()
        async with alloc_lock:
            # 1) 回收空闲会话（超过 SESSION_TTL 无请求）
            stale = [s for s, i in sessions.items() if now - i["last"] > SESSION_TTL]
            for s in stale:
                _release(s)
            if stale:
                print(f"[gateway] released {len(stale)} idle session(s)")

            # 2) 回收空闲 worker（非核心池，超过 WORKER_IDLE_TTL 无会话），核心池永不回收
            for w in list(workers):
                if w.get("core"):
                    continue
                if w["session"] is None and now - w.get("free_since", now) > WORKER_IDLE_TTL:
                    _kill_worker(w["port"])
                    print(f"[gateway] recycled idle worker port={w['port']} tag={w.get('tag')}")

            # 3) 清理死亡 worker（含核心：进程已不存在，留着只会占列表）
            for w in list(workers):
                if not _alive(w["port"]):
                    _kill_worker(w["port"])
                    print(f"[gateway] cleaned dead worker port={w['port']} tag={w.get('tag')}")


@contextlib.asynccontextmanager
async def lifespan(app):
    if not API_KEY:
        print("[gateway] WARNING: CAMOUFOX_API_KEY empty, all protected calls will 401")
    # 热池：预热常驻 HOT_POOL 个 worker（启动即拉起浏览器，首开快）
    if HOT_POOL > 0:
        for _ in range(HOT_POOL):
            if len(procs) >= MAX_POOL:
                break
            port = _next_port()
            _spawn_worker(port, prewarm=True, core=True)
            await _wait_ready(port)
        print(f"[gateway] hot pool: {HOT_POOL} core workers {[w['port'] for w in workers]}")
    # 初始池：额外懒启动 INITIAL_POOL 个（默认 0）
    if INITIAL_POOL > 0:
        for _ in range(INITIAL_POOL):
            if len(procs) >= MAX_POOL:
                break
            port = _next_port()
            _spawn_worker(port)
            await _wait_ready(port)
        print(f"[gateway] initial pool: {[w['port'] for w in workers]}")
    if not workers:
        print(f"[gateway] pool mode: on-demand (max {MAX_POOL}, initial 0)")
    task = asyncio.create_task(_sweeper())
    try:
        yield
    finally:
        task.cancel()
        for port in list(procs.keys()):
            _kill_worker(port)


app = FastAPI(title="Camoufox Pool Gateway", lifespan=lifespan)


# ---------- 请求模型 ----------
class OpenReq(BaseModel):
    url: str
    wait_until: str = "domcontentloaded"
    timeout_ms: int = 60000


class EvalReq(BaseModel):
    script: str


class ShotReq(BaseModel):
    url: str = ""
    full_page: bool = True


class ScaleReq(BaseModel):
    action: str          # "up" or "down"
    count: int = 1       # 增减数量
    prewarm: bool = False  # up 时是否预热（启动即拉浏览器）
    core: bool = False     # up 时是否作为核心池（永不回收）
    proxy: str = ""        # up 时注入的出口代理（socks5://user:pass@host:port / http://... / host:port）


class ReleaseReq(BaseModel):
    port: int = 0       # 指定端口；0 表示释放全部空闲 worker
    all: bool = False    # true 则释放全部（含占用中的先关会话）


class WorkerProxyReq(BaseModel):
    port: int          # 目标 worker 端口
    proxy: str = ""     # 新代理；空串 = 移除代理直连


# ---------- 健康 / 会话 ----------
@app.get("/health")
def health():
    items = []
    for w in workers:
        h = _health(w["port"])
        alive = h is not None
        prewarm = w.get("prewarm", False)
        mode = "hot" if prewarm else "cold"
        if alive:
            ready = bool(h.get("browser_started"))
        else:
            ready = False
        if not alive:
            phase = "down"
        elif ready:
            phase = "hot-ready" if mode == "hot" else "cold-ready"
        else:
            phase = "hot-starting" if mode == "hot" else "cold-starting"
        items.append({"port": w["port"], "alive": alive, "session": w["session"],
                      "mode": mode, "ready": ready, "phase": phase,
                      "prewarm": prewarm, "core": w.get("core", False),
                      "proxy": _mask_proxy(w.get("proxy")),
                      "tag": w.get("tag"),
                      "idle_s": round(time.time() - w.get("free_since", time.time()), 1)})
    return {"ok": True, "pool_size": len(workers), "max_pool": MAX_POOL,
            "hot_pool": HOT_POOL, "active_sessions": len(sessions), "workers": items}


@app.get("/sessions")
def list_sessions(x_api_key: str = Header(default="")):
    _auth(x_api_key)
    now = time.time()
    return {"sessions": [
        {"session": s, "worker": i["worker"], "idle_s": round(now - i["last"], 1)}
        for s, i in sessions.items()
    ]}


# ---------- 浏览器操作 ----------
@app.post("/open")
async def open_url(body: OpenReq, x_api_key: str = Header(default=""), x_session: str = Header(default=""),
                   x_proxy: str = Header(default="")):
    _auth(x_api_key)
    sid_in = (x_session or "").strip() or None
    proxy_in = (x_proxy or "").strip() or None
    sid, info, created = await _acquire(sid_in, proxy_in)
    try:
        res = await _call(sid, info, "/open", body.model_dump(), 130)
    except HTTPException:
        if created:
            _release(sid)
        raise
    res["session"] = sid
    res["worker"] = info["worker"]
    res["tag"] = info.get("tag")
    return res


@app.post("/eval")
async def eval_js(body: EvalReq, x_api_key: str = Header(default=""), x_session: str = Header(default="")):
    _auth(x_api_key)
    sid = (x_session or "").strip()
    info = _need(sid)
    return await _call(sid, info, "/eval", {"script": body.script}, 90)


@app.post("/screenshot")
async def screenshot(body: ShotReq, x_api_key: str = Header(default=""), x_session: str = Header(default="")):
    _auth(x_api_key)
    sid = (x_session or "").strip()
    info = _need(sid)
    return await _call(sid, info, "/screenshot",
                       {"url": body.url, "full_page": body.full_page}, 130)


@app.post("/session/close")
def close_session(x_api_key: str = Header(default=""), x_session: str = Header(default="")):
    _auth(x_api_key)
    sid = (x_session or "").strip()
    if not sid:
        raise HTTPException(400, "missing X-Session header")
    _release(sid)
    return {"ok": True, "closed": sid}


# ---------- 管理接口：扩缩容 / 释放 ----------
@app.post("/admin/scale")
async def scale(body: ScaleReq, x_api_key: str = Header(default="")):
    """远程增减 worker。action="up" 拉起 count 个；action="down" 释放 count 个空闲。"""
    _auth(x_api_key)
    if body.action == "up":
        ok_added, failed = 0, 0
        proxy_in = body.proxy.strip() or None
        for _ in range(body.count):
            if len(procs) >= MAX_POOL:
                break
            port = _next_port()
            _spawn_worker(port, prewarm=body.prewarm, core=body.core, proxy=proxy_in)
            ok = await _wait_ready(port)
            if ok and _alive(port):
                ok_added += 1
            else:
                failed += 1
                _kill_worker(port)          # 启动失败（如 socks5 带认证被拒）不留僵尸
        return {"ok": True, "action": "up", "added": ok_added, "failed": failed,
                "prewarm": body.prewarm, "core": body.core,
                "mode": "hot" if body.prewarm else "cold",
                "proxy": _mask_proxy(proxy_in),
                "current": len(workers), "max": MAX_POOL}
    elif body.action == "down":
        released = 0
        for _ in range(body.count):
            idle = [w for w in workers if w["session"] is None]
            if not idle:
                break
            _kill_worker(idle[0]["port"])
            released += 1
        return {"ok": True, "action": "down", "released": released,
                "current": len(workers)}
    else:
        raise HTTPException(400, "action must be 'up' or 'down'")


@app.post("/admin/worker/proxy")
async def set_worker_proxy(body: WorkerProxyReq, x_api_key: str = Header(default="")):
    """给 worker 换代理（或传空串移除）。代理在浏览器启动时注入，换代理 = 重启该 worker：
    同端口重启、生成新 tag；其上旧会话按现有语义返回 404，需重新 /open。预热 worker 重启约 25–45s。"""
    _auth(x_api_key)
    target = next((w for w in workers if w["port"] == body.port), None)
    if not target:
        raise HTTPException(404, f"worker {body.port} not found")
    prewarm = target.get("prewarm", False)
    core = target.get("core", False)
    _kill_worker(body.port)                # 先杀：进程终止 + 旧会话记录清理
    proxy_in = body.proxy.strip() or None
    _spawn_worker(body.port, prewarm=prewarm, core=core, proxy=proxy_in)   # 同端口重启
    ok = await _wait_ready(body.port)
    if not ok or not _alive(body.port):
        _kill_worker(body.port)
        raise HTTPException(502, "worker failed to restart with new proxy (rejected/unreachable?)")
    return {"ok": True, "port": body.port, "proxy": _mask_proxy(proxy_in), "restarted": True}


@app.post("/admin/worker/release")
async def release_worker(body: ReleaseReq, x_api_key: str = Header(default="")):
    """释放 worker。port=0 且 all=false → 释放全部空闲 worker；
    port=N → 释放指定 worker（占用中的会话先关闭）；
    all=true → 释放全部（含占用中的）。"""
    _auth(x_api_key)
    if body.all:
        count = 0
        for w in list(workers):
            _kill_worker(w["port"])
            count += 1
        return {"ok": True, "released": count, "all": True}
    if body.port == 0:
        # 释放全部空闲（含核心池）
        count = 0
        for w in list(workers):
            if w["session"] is None:
                _kill_worker(w["port"])
                count += 1
        return {"ok": True, "released": count, "all_idle": True}
    # 释放指定端口
    target = next((w for w in workers if w["port"] == body.port), None)
    if not target:
        raise HTTPException(404, f"worker {body.port} not found")
    _kill_worker(body.port)
    return {"ok": True, "released": 1, "port": body.port}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")