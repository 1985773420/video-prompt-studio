# -*- coding: utf-8 -*-
"""
camoufox_client.py — 池化版 Camoufox 客户端 SDK

网关单入口对外，内部自动调度多个浏览器实例。客户端只需关心 session：
  · open() 不传 session 时自动新建，并把返回的 session 记住
  · 之后同一对象的 eval/screenshot 自动带上该 session，页面/登录态不串
  · 想跑多个互不干扰的任务，就 new 多个 CamoufoxRemote 对象

依赖：pip install requests
"""
import os
import json
import base64
import requests

DEFAULT_BASE = "http://8.137.162.154:14266"
DEFAULT_KEY = ""  # no built-in key: set CAMOUFOX_API_KEY or pass api_key=


class CamoufoxRemoteError(Exception):
    def __init__(self, status_code, body, path=""):
        self.status_code = status_code
        self.body = body
        self.path = path
        super().__init__(f"[{status_code}] {path} -> {body[:500]}")


class CamoufoxRemote:
    def __init__(self, base=None, api_key=None, timeout=120, session=None):
        self.base = (base or os.environ.get("CAMOUFOX_BASE") or DEFAULT_BASE).rstrip("/")
        self.api_key = api_key or os.environ.get("CAMOUFOX_API_KEY") or DEFAULT_KEY
        self.timeout = timeout
        self.session = session
        self.tag = None

    # ---------- 底层 ----------
    def _headers(self):
        h = {"X-API-Key": self.api_key}
        if self.session:
            h["X-Session"] = self.session
        return h

    def _post(self, path, payload, timeout=None):
        try:
            r = requests.post(self.base + path, json=payload, headers=self._headers(),
                              timeout=timeout or self.timeout)
        except requests.RequestException as e:
            raise CamoufoxRemoteError(0, str(e), path)
        if r.status_code != 200:
            raise CamoufoxRemoteError(r.status_code, r.text, path)
        return r.json()

    # ---------- 基础接口 ----------
    def health(self):
        """网关与各 worker 的存活状态。"""
        r = requests.get(self.base + "/health", timeout=15)
        r.raise_for_status()
        return r.json()

    def open(self, url, wait_until="domcontentloaded", timeout_ms=60000):
        """打开页面。首次会自动申请 session，返回里含 session / worker 端口。"""
        j = self._post("/open", {"url": url, "wait_until": wait_until, "timeout_ms": timeout_ms})
        if j.get("session"):
            self.session = j["session"]
        if j.get("tag"):
            self.tag = j["tag"]
        return j

    def eval(self, script):
        return self._post("/eval", {"script": script})["result"]

    def screenshot(self, url=None, full_page=True, path=None):
        j = self._post("/screenshot", {"url": url or "", "full_page": full_page})
        data = base64.b64decode(j["png_base64"])
        if path:
            with open(path, "wb") as f:
                f.write(data)
            return path
        return data

    # ---------- 会话管理 ----------
    def sessions(self):
        r = requests.get(self.base + "/sessions", headers=self._headers(), timeout=15)
        r.raise_for_status()
        return r.json()

    def close(self):
        """释放当前会话占用的 worker（不关浏览器进程）。"""
        if not self.session:
            return {"ok": True, "closed": None}
        j = self._post("/session/close", {})
        self.session = None
        return j

    # ---------- 常用封装 ----------
    def get_text(self, selector):
        sel = json.dumps(selector)
        return self.eval(
            "( () => { const e = document.querySelector(%s); "
            "return e ? e.innerText : null; } )()" % sel)

    def get_html(self, selector="html"):
        sel = json.dumps(selector)
        return self.eval(
            "( () => { const e = document.querySelector(%s); "
            "return e ? e.outerHTML : null; } )()" % sel)

    def click(self, selector):
        sel = json.dumps(selector)
        return self.eval(
            "( () => { const e = document.querySelector(%s); "
            "if (!e) return false; e.click(); return true; } )()" % sel)

    def fill(self, selector, text):
        sel, val = json.dumps(selector), json.dumps(text)
        return self.eval(
            "( () => { const e = document.querySelector(%s); if (!e) return false; "
            "e.focus(); e.value = %s; "
            "e.dispatchEvent(new Event('input', {bubbles:true})); "
            "e.dispatchEvent(new Event('change', {bubbles:true})); return true; } )()"
            % (sel, val))

    def wait(self, ms):
        return self.eval("new Promise(r => setTimeout(r, %d))" % int(ms))

    def title(self):
        return self.eval("document.title")

    def current_url(self):
        return self.eval("location.href")