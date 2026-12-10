# -*- coding: utf-8 -*-
"""
camoufox_worker.py — 单实例 Camoufox worker（仅监听回环，由网关调度）

不要直接暴露本文件的服务；对外只开 camoufox_gateway.py。
端口由启动 uvicorn 时指定，例如：
    python -m uvicorn camoufox_worker:app --host 127.0.0.1 --port 8100

预热：环境变量 CAMOUFOX_PREWARM=1 时，worker 启动即拉起浏览器停在 about:blank，
首次 /open 只需导航（热启动，快）；默认懒启动（冷启动，首次 /open 时才拉浏览器）。

代理：环境变量 CAMOUFOX_PROXY 注入浏览器出口代理，支持：
    socks5://user:pass@host:port
    http://user:pass@host:port
    host:port            （默认按 http 代理处理）
代理在浏览器启动时注入，运行中不可切换；/health 回显脱敏后的代理（不返回账号密码）。

实现说明：使用 AsyncCamoufox（Playwright 异步 API），浏览器对象与请求处理
都在同一个事件循环线程，避免 sync API 的 greenlet 线程绑定冲突。
"""
import os
import base64
import asyncio
import contextlib
from urllib.parse import urlparse

from fastapi import FastAPI
from pydantic import BaseModel
from camoufox.async_api import AsyncCamoufox

PREWARM = os.environ.get("CAMOUFOX_PREWARM", "") == "1"
PROXY_RAW = os.environ.get("CAMOUFOX_PROXY", "").strip() or None


def parse_proxy(raw):
    """把 socks5://user:pass@host:port / http://... / host:port 解析成 Playwright proxy dict。"""
    if not raw:
        return None
    s = raw.strip()
    if "://" not in s:
        s = "http://" + s
    u = urlparse(s)
    scheme = u.scheme or "http"
    default_port = {"http": 80, "https": 443, "socks5": 1080, "socks4": 1080}.get(scheme, 1080)
    host, port = u.hostname, (u.port or default_port)
    if not host:
        return None
    p = {"server": f"{scheme}://{host}:{port}"}
    if u.username:
        p["username"] = u.username
    if u.password:
        p["password"] = u.password
    return p


def mask_proxy(raw):
    """脱敏：只回显 scheme://host:port，凭据打码为 ***。"""
    p = parse_proxy(raw)
    if not p:
        return None
    server = p["server"]
    if p.get("username") or p.get("password"):
        scheme, hostport = server.split("://", 1)
        return f"{scheme}://***@{hostport}"
    return server


PROXY = parse_proxy(PROXY_RAW)


class _Holder:
    """异步持有器：懒加载或预热一个 Camoufox 浏览器。"""

    def __init__(self):
        self.cm = None
        self.browser = None
        self.page = None
        self.lock = asyncio.Lock()

    async def get_page(self):
        async with self.lock:
            if self.browser is None:
                await self._launch()
            return self.page

    async def _launch(self):
        kwargs = {}
        if PROXY:
            kwargs["proxy"] = PROXY          # 代理只能在浏览器启动时注入
            if PROXY.get("server", "").startswith("socks5"):
                # 域名型 socks5 代理普遍拒绝裸 IP 直连（只转域名）。
                # socks_remote_dns=True 让 DNS 也经代理解析（socks5h 语义），
                # 否则 Firefox 本地解析 DNS 后向代理发 IP，请求会被挂起超时。
                kwargs["firefox_user_prefs"] = {"network.proxy.socks_remote_dns": True}
        self.cm = AsyncCamoufox(headless=True, humanize=True, **kwargs)
        self.browser = await self.cm.__aenter__()
        self.page = await self.browser.new_page()

    async def close(self):
        try:
            if self.cm is not None:
                await self.cm.__aexit__(None, None, None)
        except Exception:
            pass
        finally:
            self.cm = None
            self.browser = None
            self.page = None


holder = _Holder()


@contextlib.asynccontextmanager
async def _lifespan(app):
    if PREWARM:
        print("[worker] prewarming browser (background) ...", flush=True)
        # 后台预热：uvicorn 立即可服务（/health 显示 browser_started=false），
        # 浏览器就绪后 /health 自动变 true；首次 /open 若预热未完成会等同一把锁，行为不变。
        async def _bg():
            try:
                await holder.get_page()
                print("[worker] prewarm done, browser ready", flush=True)
            except Exception as e:
                print(f"[worker] prewarm failed: {e}", flush=True)
        asyncio.create_task(_bg())
    try:
        yield
    finally:
        await holder.close()


app = FastAPI(title="Camoufox Worker", lifespan=_lifespan)


class OpenReq(BaseModel):
    url: str
    wait_until: str = "domcontentloaded"
    timeout_ms: int = 60000


class EvalReq(BaseModel):
    script: str


class ShotReq(BaseModel):
    url: str = ""
    full_page: bool = True


@app.get("/health")
def health():
    return {"ok": True, "browser_started": holder.browser is not None,
            "proxy": mask_proxy(PROXY_RAW)}


@app.post("/open")
async def open_url(body: OpenReq):
    page = await holder.get_page()
    await page.goto(body.url, wait_until=body.wait_until, timeout=body.timeout_ms)
    return {"ok": True, "url": page.url, "title": await page.title()}


@app.post("/eval")
async def eval_js(body: EvalReq):
    page = await holder.get_page()
    result = await page.evaluate(body.script)
    return {"ok": True, "result": result}


@app.post("/screenshot")
async def screenshot(body: ShotReq):
    page = await holder.get_page()
    if body.url:
        await page.goto(body.url, wait_until="domcontentloaded", timeout=60000)
    png = await page.screenshot(full_page=body.full_page)
    return {"ok": True, "png_base64": base64.b64encode(png).decode("ascii")}