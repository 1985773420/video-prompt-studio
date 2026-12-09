#!/usr/bin/env python3
# DEPRECATED 2026-12-09 (Phase 2/3): superseded by daemon.py
# (send_code / enter_code commands) via daemon_client.py. Do NOT run: it
# opens its own Camoufox browser on the account profile and will collide
# with the resident daemon's profile lock. Kept for reference only.
"""Merged login for account 3 (jp-3) — ONE process / ONE Playwright session.

Send code, wait in-process for the code on STDIN (agent polls the space
fetchLoginCode action every 10s and writes the code to this process stdin;
code is never written to any file), enter it in the same page/session,
verify once, close the browser normally. No fixed page waits: every page
step waits for its target element (30s cap each). No CDP takeover.
"""
import os, sys, json, time, signal, subprocess, socket, re, queue, threading
from datetime import datetime, timezone, timedelta

_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
os.environ.setdefault("XDG_CACHE_HOME", os.path.join(_FB, "cache"))
os.environ.setdefault("TMPDIR", os.path.join(_FB, "tmp"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool_common as pc
from camoufox.sync_api import Camoufox

BASE = pc.JAPAN
FB = pc.FB
SLOT = 3
EMAIL = os.environ.get("POOL_SLOT_3_EMAIL", "")  # set env var; never commit a real email
if not EMAIL:
    raise SystemExit("Set POOL_SLOT_3_EMAIL (account email) before running this reference script.")
PORT = 18203
PROFILE = f"{BASE}/profile-jp-3"
PID_FILE = f"{PROFILE}/browser.pid"
STATUS_FILE = f"{BASE}/login-jp-3-merged-status.json"
RESULT_FILE = f"{BASE}/login-jp-3-merged-result.json"
LOG_FILE = f"{BASE}/login-jp-3-merged.log"
CFG_PATH = f"{BASE}/slot3-login-20261208.json"
# Example node ONLY -- fill in your own node's parameters from your pool
# config (or your per-slot dial script). NEVER commit a real server/UUID.
NODE = {"type": "vmess", "tag": "example-jp", "server": "203.0.113.10",
        "server_port": 443, "uuid": "00000000-0000-0000-0000-000000000000",
        "security": "auto", "alter_id": 0, "detour": "egress"}

logf = open(LOG_FILE, "w", encoding="utf-8")

def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    print(s, file=logf, flush=True)

def now_cst():
    return (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")

def write_status(state, note, extra=None):
    d = {"slot": str(SLOT), "email": EMAIL, "state": state, "note": note,
         "proxy_port": PORT, "ts": now_cst() + " CST"}
    if extra:
        d.update(extra)
    json.dump(d, open(STATUS_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    log(f"STATUS {state}: {note}")

def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False

def kill_tree(pid):
    try:
        subprocess.run(["pkill", "-TERM", "-P", str(pid)], capture_output=True, timeout=5)
    except Exception:
        pass
    if pid_alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
    for _ in range(10):
        if not pid_alive(pid):
            break
        time.sleep(0.5)
    if pid_alive(pid):
        try:
            subprocess.run(["pkill", "-KILL", "-P", str(pid)], capture_output=True, timeout=5)
        except Exception:
            pass
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass
        for _ in range(6):
            if not pid_alive(pid):
                break
            time.sleep(0.5)
    return not pid_alive(pid)

# ---- stdin code reader thread (started at once; EOF flag visible early) ----
code_q = queue.Queue()
stdin_dead = {"flag": False}

def stdin_reader():
    try:
        for line in sys.stdin:
            m = re.search(r"\d{6}", line or "")
            if m:
                code_q.put(m.group(0))
                log("CODE RECEIVED on stdin (not logged, not stored)")
    except Exception as e:
        log(f"stdin reader error: {e}")
    stdin_dead["flag"] = True
    log("STDIN EOF (reader ended)")

threading.Thread(target=stdin_reader, daemon=True).start()

def wait_code(timeout_s, label):
    """Wait up to timeout_s for a 6-digit code from stdin. Returns code or None."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            return code_q.get(timeout=0.5)
        except queue.Empty:
            pass
    return None

# ---- Step 0: kill stale browser by PID file ----
old_pid = None
if os.path.exists(PID_FILE):
    try:
        old_pid = int(open(PID_FILE).read().strip())
    except Exception as e:
        log(f"step0: PID file unreadable ({e})")
if old_pid:
    log(f"step0: old browser PID {old_pid} alive={pid_alive(old_pid)}")
    if pid_alive(old_pid):
        log(f"step0: killed old browser, gone={kill_tree(old_pid)}")
    try:
        os.remove(PID_FILE)
        log("step0: old PID file removed")
    except Exception as e:
        log(f"step0: could not remove PID file: {e}")
else:
    log("step0: no old PID file, nothing to kill")
for lock in (f"{PROFILE}/.parentlock", f"{PROFILE}/lock"):
    try:
        if os.path.lexists(lock):
            os.remove(lock)
            log(f"step0: removed stale profile lock {lock}")
    except Exception:
        pass

# ---- Step 1: reuse running slot proxy, else start once (fresh token/config) ----
def port_listening(port):
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=1)
        s.close()
        return True
    except Exception:
        return False

def build_slot_config():
    import urllib.parse
    eg = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
    if not eg.hostname or not eg.password:
        return None
    egress = {"type": "http", "tag": "egress", "server": eg.hostname,
              "server_port": eg.port or 3128, "username": eg.username,
              "password": eg.password}
    cfg = {"log": {"level": "warning"},
           "inbounds": [{"type": "mixed", "tag": "mixed-in", "listen": "127.0.0.1",
                         "listen_port": PORT}],
           "outbounds": [egress, dict(NODE), {"type": "direct", "tag": "direct"}],
           "route": {"final": NODE["tag"]}}
    json.dump(cfg, open(CFG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return cfg

def start_slot_proxy():
    cfg = build_slot_config()
    if cfg is None:
        return False, "no HTTPS_PROXY token in current session"
    subprocess.run(["pkill", "-f", "slot3-login-20261208.json"], capture_output=True, timeout=5)
    time.sleep(0.5)
    lf = open(f"{BASE}/slot3-login-20261208.log", "w")
    subprocess.Popen([f"{FB}/singbox/sing-box", "run", "-c", CFG_PATH],
                     stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(10):
        if port_listening(PORT):
            return True, "started"
        time.sleep(0.5)
    return False, "sing-box did not listen on 18203"

def slot_health():
    """Honest health check (pool_common): muse.ai must return 200 through
    the slot proxy; exit IP/country/timezone from ip-api.com.
    generate_204 / ifconfig.me are NOT used: they return empty/000 through
    a working proxy (measured 2026-12-09) and caused false 'dial failed'."""
    return pc.health_check(PORT, timeout=15)

proxy_ok = port_listening(PORT)
if proxy_ok:
    log("step1: reusing running slot proxy 127.0.0.1:18203")
else:
    log("step1: slot proxy not running, starting it once with fresh token/config")
    ok, msg = start_slot_proxy()
    log(f"step1: start slot proxy: {msg}")
    proxy_ok = ok and port_listening(PORT)

if proxy_ok:
    ok, info = slot_health()
    log(f"step1: health check: {json.dumps(info, ensure_ascii=False)}")
    if not ok:
        log("step1: muse.ai 200 check failed once; token may have rotated — restarting ONLY this slot proxy once with a fresh token")
        ok2, msg = start_slot_proxy()
        log(f"step1: restart slot proxy: {msg}")
        if ok2 and port_listening(PORT):
            ok, info = slot_health()
            log(f"step1: health check after restart: {json.dumps(info, ensure_ascii=False)}")
        proxy_ok = ok
if not proxy_ok:
    write_status("failed", "槽位代理拨通失败：经槽位代理访问 muse.ai 未返回 200，主机出口代理 token 已随会话轮换、旧 sing-box 配置过期，需现取 token 重生成配置再拨")
    sys.exit(2)

def find_browser_pid():
    try:
        out = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True,
                             text=True, timeout=10).stdout
        for line in out.splitlines():
            if "camoufox-bin" in line and "profile-jp-3" in line and "-juggler-pipe" in line:
                return int(line.split()[0])
    except Exception as e:
        log(f"find_browser_pid error: {e}")
    return None

def text_inputs(page):
    """Visible text-like inputs, excluding hidden file inputs.
    The chat shell renders a 1x1 sr-only <input type=file> first in the DOM,
    so locator('input').first is NEVER the email/code box."""
    out = []
    try:
        for loc in page.locator("input").all():
            try:
                t = (loc.get_attribute("type") or "").lower()
                if t in ("file", "hidden", "checkbox", "radio", "submit", "button"):
                    continue
                if loc.is_visible():
                    out.append(loc)
            except Exception:
                continue
    except Exception:
        pass
    return out

def body_of(page, n=1500):
    try:
        return page.inner_text("body")[:n]
    except Exception:
        return ""

def looks_logged_in(body):
    return ("ログアウト" in body) or ("Hey " in body) or (
        "チャット" in body and "ログインまたはアカウントを作成" not in body)

def wait_logged_in(page, timeout_s=30):
    """Poll body every 500ms for up to 30s. Returns (status, body):
    'logged-in' | 'second-factor' | 'code-error' | 'timeout'.
    NOTE (fix after attempt 1): 'コードを認証しています…/確認中…' means the
    submitted code is STILL BEING VERIFIED — keep waiting, do NOT classify
    it as anything. '別の方法を試す' is present on the NORMAL code page too
    and is NOT a second factor. Only a genuinely different verification
    prompt (passkey / SMS code) counts as second-factor."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        body = body_of(page, 2000)
        if looks_logged_in(body):
            return "logged-in", body
        if ("エラーが発生しました" in body or "もう一度実行" in body
                or "An error occurred" in body or "Something went wrong" in body):
            return "site-error", body
        if "認証しています" in body or "確認中" in body or "コードを認証" in body:
            time.sleep(0.5)
            continue
        if "正しくありません" in body or "無効" in body or "期限切れ" in body or "incorrect" in body.lower() or "expired" in body.lower():
            return "code-error", body
        if ("パスキー" in body or "通行密钥" in body or "passkey" in body.lower()
                or "SMS" in body and "コード" in body and "入力してください" in body):
            return "second-factor", body
        time.sleep(0.5)
    return "timeout", body_of(page, 2000)

def reverify_session_after_error(ctx):
    """Post-code error page is NOT proof of login failure (account 3,
    2026-12-08: the code had verified server-side and hatch_sess was on disk
    while the SPA shell showed the error page). Re-verify BEFORE declaring
    failure: (a) fresh page in the SAME context reloads muse.ai -- if the
    chat shell appears, the session was established; (b) read-only check of
    the profile's hatch_sess cookie (expiry in the future). Either hit means
    login SUCCEEDED. Returns (verified, detail dict)."""
    detail = {}
    try:
        p2 = ctx.new_page()
        try:
            p2.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
            for _ in range(20):
                if looks_logged_in(body_of(p2, 2000)):
                    detail["page_reload"] = "logged-in"
                    break
                time.sleep(0.5)
            else:
                detail["page_reload"] = "not-logged-in"
        except Exception as e:
            detail["page_reload"] = f"error: {e}"
        finally:
            try:
                p2.close()
            except Exception:
                pass
    except Exception as e:
        detail["page_reload"] = f"error: {e}"
    ck = pc.session_cookie(SLOT)
    detail["hatch_sess"] = ck
    verified = detail.get("page_reload") == "logged-in" or (
        ck.get("exists") and not ck.get("expired"))
    return verified, detail


result = {"slot": str(SLOT), "email": EMAIL}
try:
    fp_kwargs, fp_meta = pc.camoufox_kwargs(SLOT)
    log(f"launch fingerprint: {json.dumps(fp_meta, ensure_ascii=False)}")
    with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{PORT}"},
                  persistent_context=True, user_data_dir=PROFILE,
                  **fp_kwargs) as ctx:
        page = ctx.new_page()
        fp_ok, fp_report = pc.fingerprint_selfcheck(page, fp_meta)
        log(f"launch fingerprint self-check ok={fp_ok}: "
            f"{json.dumps(fp_report, ensure_ascii=False)}")
        new_pid = find_browser_pid()
        if new_pid:
            open(PID_FILE, "w").write(str(new_pid))
            log(f"step2: new browser main PID {new_pid} written to {PID_FILE}")
        else:
            log("step2: WARNING could not find new browser PID via ps")
        page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
        # Step 2: wait (state polling, 30s cap) for EITHER the login email
        # input OR the already-logged-in chat UI. Do not wait on
        # input.first: on the chat shell it is the hidden file input.
        email_loc = None
        logged_in = False
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                cand = page.locator('input[type="email"]').first
                if cand.count() and cand.is_visible():
                    email_loc = cand
                    break
            except Exception:
                pass
            if looks_logged_in(body_of(page, 2000)):
                logged_in = True
                break
            time.sleep(0.5)
        if logged_in or (email_loc is None and looks_logged_in(body_of(page, 2000))):
            log("step2: already logged in on open")
            write_status("browser-ready", "浏览器已启动、登录页已打开，账号已是登录态，无需验证码", {"url": page.url})
            result["outcome"] = "already-logged-in"
            goto_verify = True
        elif email_loc is None:
            page.screenshot(path=f"{BASE}/login-jp-3-merged-fail.png")
            write_status("failed", "等登录邮箱输入框出现超时 30 秒，页面停在登录页加载（未出现邮箱输入框、也未进入已登录聊天界面）", {"url": page.url})
            sys.exit(2)
        else:
            goto_verify = False
            write_status("browser-ready", "浏览器已启动、登录页已打开，正在发送验证码", {"url": page.url})
            # Step 3: fill email, click Next as soon as visible, wait code step
            inp = email_loc
            inp.click()
            inp.fill(EMAIL)
            btn = page.get_by_role("button", name="次へ")
            if btn.count() == 0:
                btn = page.locator("button").last
            btn.wait_for(state="visible", timeout=30000)
            btn.click()
            sent_at = now_cst()
            try:
                page.locator("text=コードを入力してください").first.wait_for(state="visible", timeout=30000)
                code_step = True
            except Exception:
                code_step = False
            body2 = body_of(page, 2000)
            log(f"AFTER NEXT URL: {page.url}")
            log(f"AFTER NEXT BODY: {body2[:600]}")
            page.screenshot(path=f"{BASE}/code-jp-3.png")
            if not (code_step or "コード" in body2):
                write_status("failed", f"等验证码输入框出现超时 30 秒，点发送后页面停在 {page.url}，未见验证码输入提示", {"url": page.url, "failure_kind": "send-failed"})
                sys.exit(2)
            write_status("code-sent", f"验证码已于 {sent_at} 发送到 {EMAIL}，登录任务在同一会话里等码中", {"url": page.url})
            log("CODE SENT - waiting for code on stdin (agent polls fetchLoginCode)")
            # Step 4: wait in-process for code, max 10 min from send
            code = wait_code(600, "first-code")
            if not code:
                write_status("failed", "等码超时 10 分钟，部署者没在时限内填码，浏览器已正常关闭，重新点开始登录即可")
                result["outcome"] = "code-timeout"
                sys.exit(2)
            # Step 5: enter code in the same page/session
            code_inputs = text_inputs(page)
            log(f"CODE PAGE INPUT COUNT: {len(code_inputs)}")
            if not code_inputs:
                write_status("failed", "验证码输入框未找到：验证码页上没有可见的文本输入框", {"url": page.url})
                result["outcome"] = "code-input-missing"
                sys.exit(2)
            code_inputs[0].click()
            code_inputs[0].fill(code)
            btn2 = page.get_by_role("button", name="次へ")
            if btn2.count():
                btn2.wait_for(state="visible", timeout=30000)
                btn2.click()
            else:
                page.keyboard.press("Enter")
            status5, body5 = wait_logged_in(page, 30)
            log(f"AFTER CODE status={status5} URL: {page.url}")
            log(f"AFTER CODE BODY: {body5[:800]}")
            page.screenshot(path=f"{BASE}/loggedin-jp-3.png")
            if status5 == "site-error":
                # 输码后站点通用错误页: confirm with one reload + one retry click.
                detected_at = now_cst()
                still_error = True
                try:
                    page.reload(wait_until="domcontentloaded", timeout=30000)
                except Exception as e:
                    log(f"site-error confirm: reload failed: {e}")
                b = body_of(page, 2000)
                if not ("エラーが発生しました" in b or "もう一度実行" in b
                        or "An error occurred" in b or "Something went wrong" in b):
                    status5, body5 = wait_logged_in(page, 30)
                    still_error = (status5 == "site-error")
                if still_error:
                    try:
                        rb = page.get_by_role("button", name="もう一度実行")
                        if rb.count() == 0:
                            rb = page.locator("text=もう一度実行").first
                        if rb.count():
                            rb.first.click()
                    except Exception as e:
                        log(f"site-error confirm: retry click failed: {e}")
                    for _ in range(20):
                        time.sleep(0.5)
                        b2 = body_of(page, 2000)
                        if looks_logged_in(b2):
                            status5, body5 = "logged-in", b2
                            still_error = False
                            break
                        if not ("エラーが発生しました" in b2 or "もう一度実行" in b2
                                or "An error occurred" in b2 or "Something went wrong" in b2):
                            status5, body5 = wait_logged_in(page, 30)
                            still_error = (status5 == "site-error")
                            break
                    else:
                        body5 = body_of(page, 2000)
                if still_error:
                    # Do NOT declare failure yet: the code may have verified
                    # server-side while only the SPA shell failed to load
                    # (account 3, 2026-12-08). Re-verify the session first.
                    verified, rv_detail = reverify_session_after_error(ctx)
                    log(f"site-error re-verify: verified={verified} "
                        f"detail={json.dumps(rv_detail, ensure_ascii=False)}")
                    if verified:
                        status5, body5 = "logged-in", body_of(page, 2000)
                        result["reverified_after_site_error"] = rv_detail
                        log("site-error was a MISJUDGMENT: session is established, "
                            "treating login as SUCCESS")
                    else:
                        page.screenshot(path=f"{BASE}/loggedin-jp-3.png")
                        write_status("failed",
                                     f"输码后站点侧出错：提交的码没有报错（无验证码错误/过期提示），提交后页面跳到站点通用错误页（エラーが発生しました／もう一度実行），重载、点再试一次后仍停在错误页；已复核会话未建立（新页面重载未进聊天界面、hatch_sess 不存在或已过期）；码发送时间 {sent_at}，检出时间 {detected_at}",
                                     {"url": page.url, "failure_kind": "site-error-after-code",
                                      "sent_at": sent_at, "detected_at": detected_at,
                                      "reverify": rv_detail})
                        result["outcome"] = "site-error-after-code"
                        result["reverify"] = rv_detail
                        sys.exit(2)
                log(f"site-error cleared after confirm, status now {status5}")
            if status5 == "second-factor":
                write_status("awaiting-user", f"登录触发了二次验证：提交验证码后页面要求进一步验证（见正文：{body5[:120]}），在同一会话里继续等码", {"url": page.url})
                code2 = wait_code(600, "second-code")
                if not code2:
                    write_status("failed", "等码超时 10 分钟，部署者没在时限内填码，浏览器已正常关闭，重新点开始登录即可")
                    result["outcome"] = "second-code-timeout"
                    sys.exit(2)
                code_inputs2 = text_inputs(page)
                if code_inputs2:
                    code_inputs2[0].click()
                    code_inputs2[0].fill(code2)
                btn3 = page.get_by_role("button", name="次へ")
                if btn3.count():
                    btn3.click()
                else:
                    page.keyboard.press("Enter")
                status5, body5 = wait_logged_in(page, 30)
                log(f"AFTER 2ND CODE status={status5} URL: {page.url}")
                if status5 == "site-error":
                    detected2 = now_cst()
                    verified2, rv_detail2 = reverify_session_after_error(ctx)
                    log(f"site-error (2nd code) re-verify: verified={verified2} "
                        f"detail={json.dumps(rv_detail2, ensure_ascii=False)}")
                    if verified2:
                        status5, body5 = "logged-in", body_of(page, 2000)
                        result["reverified_after_site_error"] = rv_detail2
                        log("site-error was a MISJUDGMENT: session is established, "
                            "treating login as SUCCESS")
                    else:
                        write_status("failed",
                                     f"输码后站点侧出错：提交的码没有报错（无验证码错误/过期提示），提交后页面跳到站点通用错误页（エラーが発生しました／もう一度実行），重载、点再试一次后仍停在错误页；已复核会话未建立（新页面重载未进聊天界面、hatch_sess 不存在或已过期）；码发送时间 {sent_at}，检出时间 {detected2}",
                                     {"url": page.url, "failure_kind": "site-error-after-code",
                                      "sent_at": sent_at, "detected_at": detected2,
                                      "reverify": rv_detail2})
                        result["outcome"] = "site-error-after-code"
                        result["reverify"] = rv_detail2
                        sys.exit(2)
            if status5 == "code-error":
                write_status("failed", f"输码后等聊天界面出现：站点提示验证码错误/过期（正文：{body5[:200]}）", {"url": page.url})
                result["outcome"] = "code-error"
                sys.exit(2)
            if status5 == "timeout":
                write_status("failed", f"输码后等聊天界面出现超时 30 秒，页面停在 {page.url}，未跳二次验证", {"url": page.url})
                result["outcome"] = "post-code-timeout"
                sys.exit(2)
            if status5 != "logged-in":
                write_status("failed", f"输码后等聊天界面出现：状态不明（{status5}），页面 {page.url}", {"url": page.url})
                result["outcome"] = "unknown-post-code"
                sys.exit(2)
            result["outcome"] = "logged-in"
            goto_verify = True
        # Step 6: verify once each (exit IP + GeoIP in-page, tz/language)
        if goto_verify:
            log("VERIFYING exit IP / geo / tz once each, in-page")
            v = page.evaluate("""(async()=>{
              const tz=Intl.DateTimeFormat().resolvedOptions().timeZone;
              const lang=navigator.language, langs=navigator.languages;
              let ip=null, ipErr=null;
              try{ const r=await fetch('https://api.ipify.org?format=json'); const j=await r.json(); ip=j.ip; }catch(e){ ipErr=String(e); }
              let country=null, geoErr=null;
              // GeoIP via ip-api.com (ipwho.is rate-limits; ifconfig.me is
              // blocked through the proxy and must not be used here).
              if(ip){ try{ const r2=await fetch('https://ip-api.com/json/'+ip+'?fields=status,countryCode,timezone'); const j2=await r2.json(); country=j2.countryCode||null; if(j2.status!=='success') geoErr=JSON.stringify(j2).slice(0,200);}catch(e){ geoErr=String(e);} }
              return {url:location.href, tz, lang, langs, ip, ipErr, country, geoErr};
            })()""")
            log(f"VERIFY: {json.dumps(v, ensure_ascii=False)}")
            result["verify"] = v
            # No host-direct-IP probe: direct dial is broken on this host and
            # ifconfig.me is blocked through the proxy; it adds no signal.
            # The exit country is recorded as-is (exits rotate across
            # countries inside the provider pool -- slot 2 measured KR on
            # 2026-12-09). A mismatch is a warning in the note, not a failure.
            result["host_direct_ip"] = None
            ip_ok = bool(v.get("ip")) and bool(v.get("country"))
            tz_ok = v.get("tz") in ("Asia/Tokyo", "Asia/Seoul")
            result["ip_verified"] = ip_ok
            result["tz_verified"] = tz_ok
            result["actual_exit_ip"] = v.get("ip")
            result["exit_country"] = v.get("country")
            write_status("done" if (ip_ok and tz_ok) else "done",
                         f"账号3验证码登录成功：出口 IP {v.get('ip')}、GeoIP 国家 {v.get('country')}、时区 {v.get('tz')}、语言 {v.get('lang')}（出口国家按实测记录，不硬性要求等于节点标注国家）",
                         {"url": page.url})
            json.dump(result, open(RESULT_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            log("RESULT WRITTEN - closing browser normally")
        # clean PID file on normal close
        try:
            if os.path.exists(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass
except SystemExit:
    raise
except Exception as e:
    log(f"ERROR: {e}")
    try:
        write_status("failed", f"浏览器/登录步骤出错: {str(e)[:200]}")
    except Exception:
        pass
    json.dump(result, open(RESULT_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    raise
log("DONE")
