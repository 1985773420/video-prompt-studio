#!/usr/bin/env python3
"""Resident per-account browser daemon (Phase 2).

ONE process owns ONE account's Camoufox persistent context (fixed
fingerprint, slot proxy). It listens on a Unix socket for newline-delimited
JSON commands and executes them IN ITS OWN THREAD -- Playwright's sync API
is thread-bound, so socket-handler threads only enqueue; the main thread
runs every page operation. No other process ever opens this profile or
tries to take over this browser (that is architecturally impossible with
Camoufox's juggler-pipe; see login research 2026-12-09).

Protocol (one JSON object per line):
  request:  {"id": <any>, "cmd": "<command>", "args": {...}}
  response: {"id": <same>, "ok": true, "result": {...}}
            {"id": <same>, "ok": false, "error": "<message>"}

Commands:
  status        -> daemon state (no page navigation)
  check_session -> open muse.ai (fresh page), report logged_in + hatch_sess
  send_code     {email} -> login-page flow, returns already-logged-in or
                 code-sent (NEVER sends a code when already logged in)
  enter_code    {code}  -> fill + submit the code on the code page, waits
                 for the chat shell; site-error pages trigger the same
                 session re-verification as login_jp3_merged.py (page reload
                 + hatch_sess cookie check) before any failure is reported.
                 The code is NEVER written to disk or logs.
  goto          {url}   -> navigate the main page
  evaluate      {js, arg?} -> run JS on the main page, return the value
                 (arg, when given, is passed as the JS function's argument)
  screenshot    {path}  -> save a screenshot of the main page
  send_prompt   {text}  -> (Phase 4) fill the chat message input with the
                 prompt via Playwright locator fill (works for textarea
                 AND contenteditable; never JS-inject text into a
                 contenteditable) and press Enter to send. The prompt text
                 is NEVER written to disk or logs (length only).
  download_video {out_path, filename?, src?} -> (Phase 4) find the
                 generated video on the main page (720x1280 / h-full,
                 excluding the 480x480 avatar video), click an in-page
                 <a download> on its blob URL inside page.expect_download
                 and save it to out_path. src optionally pins the exact
                 blob URL the client detected during polling. Returns path
                 and size. A successful download releases the caller's
                 generation hold (owner must match).
  release_generation {owner?, force?} -> explicitly release the
                 generation hold (see GEN_HOLD_TIMEOUT_SECS).
  shutdown              -> clean close (browser + socket + pid file)

Generation serialization (Phase 4 fix, 2026-12-09): send_prompt,
attach_image and goto claim the slot's generation hold in the socket
handler thread before the command is queued (same-owner calls
re-enter free; other owners wait up to 120s, then fail with a clear
"slot busy" error; a hold older than 600s is stale and force-released).
The hold is released by a matching-owner download_video or
release_generation. status reports the current holder. Login commands
(send_code/enter_code), check_session, evaluate, screenshot and the
heartbeat are NOT gated.

Heartbeat: every 30 min idle, a FRESH page (not the main page, so an
in-progress login is never disturbed) opens muse.ai and records the
session state.

Idle exit (on-demand slots only): --idle-timeout-mins N shuts the daemon
down cleanly after N minutes without a command. The watchdog only
auto-restarts RESIDENT slots (1, 2); slot 3 is on-demand.

Usage: daemon.py --slot N [--idle-timeout-mins N]
Files: run/daemon-jp-N.sock, run/daemon-jp-N.pid, run/daemon-jp-N.log
"""
import argparse, json, logging, logging.handlers, os, queue, re, signal
import socket, sys, threading, time
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool_common as pc

os.environ.setdefault("XDG_CACHE_HOME", os.path.join(pc.FB, "cache"))
os.environ.setdefault("TMPDIR", os.path.join(pc.FB, "tmp"))
from camoufox.sync_api import Camoufox

RUN_DIR = os.path.join(pc.JAPAN, "run")
os.makedirs(RUN_DIR, exist_ok=True)

HEARTBEAT_SECS = 30 * 60
CMD_TIMEOUT_SECS = 180

# Phase 4 fix (2026-12-09): daemon-side generation serialization.
#
# The daemon's main thread already runs commands one at a time, so two
# send_prompts can never interleave INSIDE one send. The real hazard is
# CROSS-command: caller A sends prompt A, then caller B (a raw
# daemon_client.py call, a space task, a manual probe) sends prompt B
# into the SAME chat 19s later while A's video is still generating
# (measured 2026-12-09 01:15:21 91 chars vs 01:15:40 604 chars, the
# volcano card-5 draw). generate_via_daemon.py's flock only constrains
# its own runs, not raw socket callers.
#
# So the guard is a GENERATION hold, not a send mutex: send_prompt
# acquires it and it stays held until the generation completes
# (matching-owner download_video), an explicit release, or staleness.
# It is acquired in the SOCKET-HANDLER thread, before enqueueing:
# waiting on the main thread would deadlock, because the download
# that releases the hold could never run while the waiter occupies
# the main thread. The wait is capped below CMD_TIMEOUT_SECS.
GEN_HOLD_TIMEOUT_SECS = 600   # a live generation polls at most 10 min
GEN_ACQUIRE_TIMEOUT_SECS = 120  # max a caller waits for the slot
GEN_GATED_CMDS = ("send_prompt", "attach_image", "goto")

# Phase 4: generated-video selection rule (verified job-3 + pool-test-3).
# Target = 720x1280 video, or an h-full video that is not the avatar.
# Avatar = inside [data-hatch-avatar-layer], or 480x480. Blob fetch /
# clipboard / network capture are unreliable and forbidden; retrieval is
# always an in-page <a download> click on the blob URL inside
# page.expect_download.
FIND_TARGET_VIDEO_JS = """() => {
  const vs = [...document.querySelectorAll('video')];
  const isAvatar = (v) => {
    if (v.closest('[data-hatch-avatar-layer]')) return true;
    if (v.videoWidth === 480 && v.videoHeight === 480) return true;
    return false;
  };
  const isTarget = (v) => !isAvatar(v) && (
    (v.videoWidth === 720 && v.videoHeight === 1280) ||
    ((v.className || '').includes('h-full') && v.videoWidth !== 480));
  const t = vs.filter(isTarget);
  if (!t.length) return null;
  const v = t[t.length - 1];
  return v.currentSrc || v.src || null;
}"""

LIST_VIDEOS_JS = """() => {
  return [...document.querySelectorAll('video')].map(v => ({
    w: v.videoWidth, h: v.videoHeight,
    cls: (v.className || '').toString().slice(0, 120),
    src: (v.currentSrc || v.src || '').slice(0, 100)}));
}"""

ANCHOR_DOWNLOAD_JS = """(args) => {
  const a = document.createElement('a');
  a.href = args.url;
  a.download = args.filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}"""

# Phase 4 (fixed after the first live run, 2026-12-09): the poll that
# waits for a NEWLY generated video. Snapshot-by-blob-src is NOT a valid
# discriminator: the chat list is virtualized, old videos re-mount with
# FRESH blob URLs after a prompt is sent (measured: the same old clip
# changed blob f5a20d6c -> c0ea309d), so "src not seen before" false-fires
# on an old clip. The structural signal is the prompt itself: the reply
# video is the FIRST target video AFTER this prompt's message in document
# order. The anchor is a slice from the MIDDLE of the prompt -- the first
# 30 chars are shared by many prompts ("请帮我生成一段3秒的视频…")
# and false-match older messages, and the last lines are boilerplate
# ("生成完成后把视频发给我。"). The client computes the same slice.
FIND_NEW_VIDEO_JS = """(anchor_text) => {
  const vs = [...document.querySelectorAll('video')];
  const isAvatar = (v) => {
    if (v.closest('[data-hatch-avatar-layer]')) return true;
    if (v.videoWidth === 480 && v.videoHeight === 480) return true;
    return false;
  };
  const isTarget = (v) => !isAvatar(v) && (
    (v.videoWidth === 720 && v.videoHeight === 1280) ||
    ((v.className || '').includes('h-full') && v.videoWidth !== 480));
  const targets = vs.filter(isTarget);
  const info = (v) => ({src: v.currentSrc || v.src || '',
                         dur: v.duration, w: v.videoWidth,
                         h: v.videoHeight});
  let anchor = null;
  if (anchor_text) {
    const leaves = [...document.querySelectorAll('body *')].filter(
      el => el.children.length === 0 &&
            (el.textContent || '').includes(anchor_text));
    if (leaves.length) anchor = leaves[leaves.length - 1];
  }
  if (anchor) {
    // Scroll the prompt into view so the virtualized reply mounts.
    anchor.scrollIntoView({block: 'center'});
    const after = targets.filter(
      v => (anchor.compareDocumentPosition(v) &
            Node.DOCUMENT_POSITION_FOLLOWING) !== 0);
    const t = after.length ? after[0] : null;
    return {anchor_found: true, target: t ? info(t).src : null,
            dur: t ? t.duration : null, count: targets.length,
            after_count: after.length};
  }
  // Anchor text given but not in the DOM yet: do NOT fall back to the
  // last video (that is how the old clip got picked). No anchor text at
  // all: legacy fallback, last target video.
  if (anchor_text) {
    return {anchor_found: false, target: null, dur: null,
            count: targets.length, after_count: 0};
  }
  const t = targets.length ? targets[targets.length - 1] : null;
  return {anchor_found: false, target: t ? info(t).src : null,
          dur: t ? t.duration : null, count: targets.length,
          after_count: 0};
}"""


def now_cst():
    return datetime.now(timezone.utc).astimezone(
        timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def rss_mb():
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return None


class Daemon:
    def __init__(self, slot, idle_timeout_mins=0):
        self.slot = slot
        self.port = pc.slot_port(slot)
        self.profile = pc.profile_dir(slot)
        self.sock_path = os.path.join(RUN_DIR, f"daemon-jp-{slot}.sock")
        self.pid_path = os.path.join(RUN_DIR, f"daemon-jp-{slot}.pid")
        self.log_path = os.path.join(RUN_DIR, f"daemon-jp-{slot}.log")
        self.idle_timeout = idle_timeout_mins * 60 if idle_timeout_mins else 0
        self.cmd_q = queue.Queue()
        self._gen_guard = threading.Lock()  # protects _gen_holder only
        self._gen_holder = None  # {"owner": str, "started_at": float}
        self.stop_flag = threading.Event()
        self.last_cmd_at = time.time()
        self.started_at = time.time()
        self.last_heartbeat = None
        self.last_session = {"logged_in": None, "checked_at": None}
        self.fp_meta = None
        self.ctx = None
        self.page = None
        self.log = self._setup_log()

    def _setup_log(self):
        lg = logging.getLogger(f"daemon-jp-{self.slot}")
        lg.setLevel(logging.INFO)
        lg.handlers.clear()
        h = logging.handlers.RotatingFileHandler(
            self.log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        lg.addHandler(h)
        lg.propagate = False
        return lg

    # ---------- page helpers (run on the main thread only) ----------

    @staticmethod
    def _safe_args_for_log(cmd, args):
        """Args as logged: NEVER log prompt/code text.

        send_prompt already redacts `text`; evaluate is the hole: its
        `js` and `arg` can embed prompt text (a poll anchor slice, a
        probe string). Log only sizes for evaluate, redact sensitive
        keys everywhere else.
        """
        if cmd == "evaluate":
            js = args.get("js", "")
            arg = args.get("arg")
            return {"js_chars": len(js),
                    "arg_chars": (len(arg) if isinstance(arg, str)
                                  else ("<present>" if arg is not None
                                        else None))}
        return {k: ("<redacted>" if k in ("code", "text", "arg") else v)
                for k, v in (args or {}).items()}

    # ---------- generation serialization (Phase 4 fix) ----------

    @staticmethod
    def gen_owner_of(args):
        """Caller identity for the generation hold. Raw callers that
        pass no owner share the owner "default" (legacy path)."""
        owner = (args or {}).get("owner")
        return str(owner).strip() if owner else "default"

    def gen_holder_info(self):
        """Snapshot of the current hold for status/errors (no text)."""
        with self._gen_guard:
            h = self._gen_holder
            if not h:
                return None
            return {"owner": h["owner"],
                    "started_at": datetime.fromtimestamp(
                        h["started_at"],
                        tz=timezone(timedelta(hours=8))).strftime(
                            "%Y-%m-%d %H:%M:%S"),
                    "age_secs": int(time.time() - h["started_at"])}

    def acquire_generation(self, owner, wait_secs):
        """Claim the slot for one generation. Runs in the SOCKET-HANDLER
        thread (never the main thread: waiting there would block the
        download that releases the hold). Same owner re-enters free;
        a holder older than GEN_HOLD_TIMEOUT_SECS is stale (its client
        died mid-generation) and is force-released with a warning.
        Returns (ok, holder_info_or_None)."""
        wait_secs = max(0, min(int(wait_secs or 0), GEN_ACQUIRE_TIMEOUT_SECS))
        deadline = time.time() + wait_secs
        warned = False
        while True:
            with self._gen_guard:
                h = self._gen_holder
                if h is None:
                    self._gen_holder = {"owner": owner,
                                        "started_at": time.time()}
                    return True, None
                if h["owner"] == owner:
                    return True, None
                age = time.time() - h["started_at"]
                if age > GEN_HOLD_TIMEOUT_SECS:
                    self.log.warning(
                        "generation hold stale (owner=%s age=%ds > %ds); "
                        "force-releasing for owner=%s",
                        h["owner"], int(age), GEN_HOLD_TIMEOUT_SECS, owner)
                    self._gen_holder = {"owner": owner,
                                        "started_at": time.time()}
                    return True, None
                holder = {"owner": h["owner"],
                          "started_at": h["started_at"],
                          "age_secs": int(age)}
            if time.time() >= deadline:
                return False, holder
            if not warned and wait_secs >= 10:
                self.log.info(
                    "generation busy: owner=%s waiting for holder=%s "
                    "(age=%ds, wait up to %ds)",
                    owner, holder["owner"], holder["age_secs"], wait_secs)
                warned = True
            time.sleep(1)

    def release_generation(self, owner, force=False):
        """Release the hold. Only the owning caller (or force) clears
        it, so a foreign download can never end another job's
        generation early. Returns (released, detail)."""
        with self._gen_guard:
            h = self._gen_holder
            if h is None:
                return False, {"reason": "no-holder"}
            if force or h["owner"] == owner:
                prev = {"owner": h["owner"],
                        "age_secs": int(time.time() - h["started_at"])}
                self._gen_holder = None
                if force and h["owner"] != owner:
                    self.log.warning(
                        "generation hold force-released by owner=%s "
                        "(previous=%s)", owner, prev)
                else:
                    self.log.info(
                        "generation hold released by owner=%s (%s)",
                        owner, prev)
                return True, {"previous": prev}
            return False, {"reason": "owner-mismatch", "holder": {
                "owner": h["owner"],
                "age_secs": int(time.time() - h["started_at"])}}

    @staticmethod
    def body_of(page, n=2000):
        try:
            return page.inner_text("body")[:n]
        except Exception:
            return ""

    @staticmethod
    def text_inputs(page):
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

    def wait_logged_in(self, page, timeout_s=30):
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            body = self.body_of(page, 2000)
            if pc.looks_logged_in(body):
                return "logged-in", body
            if ("エラーが発生しました" in body or "もう一度実行" in body
                    or "An error occurred" in body or "Something went wrong" in body):
                return "site-error", body
            if "認証しています" in body or "確認中" in body or "コードを認証" in body:
                time.sleep(0.5)
                continue
            if ("正しくありません" in body or "無効" in body or "期限切れ" in body
                    or "incorrect" in body.lower() or "expired" in body.lower()):
                return "code-error", body
            if ("パスキー" in body or "通行密钥" in body or "passkey" in body.lower()
                    or ("SMS" in body and "コード" in body and "入力してください" in body)):
                return "second-factor", body
            time.sleep(0.5)
        return "timeout", self.body_of(page, 2000)

    def reverify_session(self):
        """Post-code error page is NOT proof of failure (account 3,
        2026-12-08). Fresh page reload + hatch_sess cookie check."""
        detail = {}
        try:
            p2 = self.ctx.new_page()
            try:
                p2.goto("https://muse.ai/", timeout=60000,
                        wait_until="domcontentloaded")
                for _ in range(20):
                    if pc.looks_logged_in(self.body_of(p2, 2000)):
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
        ck = pc.session_cookie(self.slot)
        detail["hatch_sess"] = ck
        verified = detail.get("page_reload") == "logged-in" or (
            ck.get("exists") and not ck.get("expired"))
        return verified, detail

    # ---------- commands (main thread) ----------

    def cmd_status(self, args):
        return {"slot": self.slot, "alive": True,
                "uptime_secs": int(time.time() - self.started_at),
                "rss_mb": rss_mb(),
                "last_session": self.last_session,
                "last_heartbeat": self.last_heartbeat,
                "fingerprint": self.fp_meta,
                "generation": self.gen_holder_info(),
                "idle_timeout_mins": (self.idle_timeout // 60) if self.idle_timeout else 0,
                "idle_secs": int(time.time() - self.last_cmd_at)}

    def cmd_release_generation(self, args):
        """Explicitly release the generation hold (owner must match,
        or force=true to take over from a dead client). Used by
        generate_via_daemon.py in its finally path and by --no-send
        resume (force) after a crashed run."""
        owner = self.gen_owner_of(args)
        force = bool((args or {}).get("force"))
        released, detail = self.release_generation(owner, force=force)
        return {"released": released, "owner": owner, "detail": detail}

    def cmd_check_session(self, args):
        page = self.ctx.new_page()
        try:
            page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
            logged_in = False
            for _ in range(20):
                if pc.looks_logged_in(self.body_of(page, 2000)):
                    logged_in = True
                    break
                time.sleep(0.5)
            ck = pc.session_cookie(self.slot)
            self.last_session = {"logged_in": logged_in,
                                 "checked_at": now_cst(),
                                 "hatch_sess": ck}
            return {"logged_in": logged_in, "url": page.url, "hatch_sess": ck}
        finally:
            try:
                page.close()
            except Exception:
                pass

    def cmd_send_code(self, args):
        email = args.get("email") or pc.SLOT_EMAIL.get(self.slot)
        page = self.page
        page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
        email_loc, logged_in = None, False
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                cand = page.locator('input[type="email"]').first
                if cand.count() and cand.is_visible():
                    email_loc = cand
                    break
            except Exception:
                pass
            if pc.looks_logged_in(self.body_of(page, 2000)):
                logged_in = True
                break
            time.sleep(0.5)
        if logged_in or (email_loc is None and pc.looks_logged_in(self.body_of(page, 2000))):
            self.last_session = {"logged_in": True, "checked_at": now_cst()}
            return {"outcome": "already-logged-in",
                    "note": "Account already logged in; no code sent."}
        if email_loc is None:
            page.screenshot(path=os.path.join(pc.JAPAN, f"daemon-jp-{self.slot}-send-fail.png"))
            raise RuntimeError("email input did not appear within 30s")
        email_loc.click()
        email_loc.fill(email)
        btn = page.get_by_role("button", name="次へ")
        if btn.count() == 0:
            btn = page.locator("button").last
        btn.wait_for(state="visible", timeout=30000)
        btn.click()
        sent_at = now_cst()
        try:
            page.locator("text=コードを入力してください").first.wait_for(
                state="visible", timeout=30000)
            code_step = True
        except Exception:
            code_step = False
        body = self.body_of(page, 2000)
        if not (code_step or "コード" in body):
            raise RuntimeError(f"code step did not appear after send; url={page.url}")
        return {"outcome": "code-sent", "sent_at": sent_at, "email": email,
                "note": "Code sent; daemon holds the same page/session for enter_code."}

    def cmd_enter_code(self, args):
        code = str(args.get("code", "")).strip()
        if not re.fullmatch(r"\d{6}", code):
            raise ValueError("enter_code requires a 6-digit code")
        page = self.page
        inputs = self.text_inputs(page)
        if not inputs:
            raise RuntimeError("no visible text input on the code page")
        inputs[0].click()
        inputs[0].fill(code)
        btn = page.get_by_role("button", name="次へ")
        if btn.count():
            btn.wait_for(state="visible", timeout=30000)
            btn.click()
        else:
            page.keyboard.press("Enter")
        status, body = self.wait_logged_in(page, 30)
        if status == "site-error":
            # Confirm once (reload + retry), then re-verify the SESSION.
            try:
                page.reload(wait_until="domcontentloaded", timeout=30000)
            except Exception:
                pass
            b = self.body_of(page, 2000)
            if not ("エラーが発生しました" in b or "もう一度実行" in b):
                status, body = self.wait_logged_in(page, 30)
            if status == "site-error":
                verified, detail = self.reverify_session()
                self.log.info("site-error re-verify: verified=%s detail=%s",
                              verified, json.dumps(detail, ensure_ascii=False))
                if verified:
                    status = "logged-in"
                    self.last_session = {"logged_in": True, "checked_at": now_cst(),
                                         "reverified_after_site_error": detail}
                    return {"outcome": "logged-in",
                            "note": "Site error page appeared but the session "
                                    "was verified established (misjudgment "
                                    "avoided); login counts as SUCCESS.",
                            "reverify": detail}
                return {"outcome": "site-error-after-code",
                        "note": "Code itself showed no error; the site error "
                                "page persisted after reload, and session "
                                "re-verification found no established session.",
                        "reverify": detail}
        if status == "code-error":
            return {"outcome": "code-error",
                    "note": "Site reported the code invalid/expired.",
                    "body_head": body[:200]}
        if status == "second-factor":
            return {"outcome": "second-factor",
                    "note": "A second verification step appeared; send its "
                            "code with enter_code again.",
                    "body_head": body[:200]}
        if status == "timeout":
            return {"outcome": "post-code-timeout",
                    "note": "Chat shell did not appear within 30s after submit.",
                    "url": page.url}
        if status != "logged-in":
            return {"outcome": f"unknown-{status}", "url": page.url}
        self.last_session = {"logged_in": True, "checked_at": now_cst()}
        return {"outcome": "logged-in", "url": page.url}

    def cmd_goto(self, args):
        self.page.goto(args["url"], timeout=60000, wait_until="domcontentloaded")
        return {"url": self.page.url}

    def cmd_evaluate(self, args):
        if "arg" in args:
            return {"value": self.page.evaluate(args["js"], args["arg"])}
        return {"value": self.page.evaluate(args["js"])}

    def cmd_screenshot(self, args):
        path = args["path"]
        self.page.screenshot(path=path)
        return {"path": path}

    @staticmethod
    def _distinct_slice(text):
        """A prompt slice that identifies THIS message, not an older one.

        Middle 40 chars: prompt prefixes ("请帮我生成一段3秒的视频…")
        are shared across prompts and prompt suffixes are boilerplate.
        Short prompts use the whole text. The client uses the same
        algorithm for its poll anchor -- keep them in sync.
        """
        t = text.strip()
        if len(t) <= 40:
            return t
        mid = len(t) // 2
        return t[max(0, mid - 20):mid + 20]

    def cmd_send_prompt(self, args):
        """Phase 4: send a generation prompt in the chat input.

        Playwright locator fill (textarea or contenteditable) + Enter.
        Never JS-inject text into a contenteditable (unreliable).
        Confirms the send by the input clearing or the prompt's
        DISTINCTIVE middle slice appearing in the chat (the first 30
        chars false-match older prompts that share the same prefix);
        a page navigation after send (new chat) also counts as sent.
        All waits are capped well under the 180s socket timeout. The
        prompt text is never logged (length only).
        """
        text = args.get("text", "")
        if not text or not text.strip():
            raise ValueError("send_prompt requires non-empty text")
        self.log.info("send_prompt: text_len=%d chars", len(text))
        page = self.page
        box = page.locator("textarea, [contenteditable='true']").first
        if not box.count():
            raise RuntimeError("no message input found on the page")
        box.click()
        box.fill(text)
        page.wait_for_timeout(800)
        page.keyboard.press("Enter")
        echo = self._distinct_slice(text)
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                found = page.evaluate(
                    """(s) => {
                      return [...document.querySelectorAll('body *')].some(
                        el => (el.textContent || '').includes(s));
                    }""", echo)
                if found:
                    return {"sent": True,
                            "confirmed_by": "prompt-echo-in-chat",
                            "url": page.url}
                try:
                    tag = page.evaluate(
                        """() => { const el = document.querySelector(
                        'textarea, [contenteditable="true"]');
                        return el ? el.tagName : null; }""")
                    if tag == "TEXTAREA":
                        val = box.input_value()
                        if val.strip() == "":
                            return {"sent": True,
                                    "confirmed_by": "input-cleared",
                                    "url": page.url}
                    elif tag:
                        inner = box.inner_text().strip()
                        if inner == "":
                            return {"sent": True,
                                    "confirmed_by": "input-cleared",
                                    "url": page.url}
                except Exception:
                    # Locator went stale: the page navigated after send
                    # (e.g. a new chat opened) -- that is a send.
                    return {"sent": True, "confirmed_by": "page-navigated",
                            "url": page.url}
            except Exception:
                return {"sent": True, "confirmed_by": "page-navigated",
                        "url": page.url}
            time.sleep(0.5)
        raise RuntimeError(
            "prompt did not appear sent within 15s (input still holds text)")

    def cmd_attach_image(self, args):
        """Attach a local image file to the chat composer.

        Playwright set_input_files on the composer's (sr-only) file
        input -- works for hidden inputs, no file-chooser dance.
        Success is judged by the attachment PREVIEW (an <img> whose
        alt is the file name) appearing in the composer -- NOT by
        input.files: this app consumes the selection and resets the
        input to empty, so input.files is 0 after a GOOD attach
        (measured live 2026-12-09: judging by input.files falsely
        failed and a blind retry attached the image twice). The
        preview is re-checked before any retry, so a retry can never
        duplicate an attachment that already landed. The path is
        local to the host (the daemon's filesystem). Added for
        shot-card draws, whose splice anchor is the previous shot's
        last frame.
        """
        path = args.get("path", "")
        if not path or not os.path.exists(path):
            raise ValueError("attach_image requires an existing file path")
        page = self.page
        inp = page.locator("input[type=file]").first
        if not inp.count():
            raise RuntimeError("no file input found on the page")
        name = os.path.basename(path)
        preview_js = """(n) => [...document.querySelectorAll('img')]
            .filter(im => (im.alt || '') === n).length"""
        for _attempt in range(2):
            before = page.evaluate(preview_js, name)
            if before:
                return {"attached": True, "path": path,
                        "check": {"previews": before,
                                  "note": "already attached"}}
            inp.set_input_files(path)
            page.wait_for_timeout(2500)
            n = page.evaluate(preview_js, name)
            if n:
                self.log.info("attach_image: path=%s previews=%s",
                              path, n)
                return {"attached": True, "path": path,
                        "check": {"previews": n}}
            page.wait_for_timeout(2000)
            n = page.evaluate(preview_js, name)
            if n:
                self.log.info("attach_image: path=%s previews=%s (late)",
                              path, n)
                return {"attached": True, "path": path,
                        "check": {"previews": n}}
        raise RuntimeError(
            "no attachment preview appeared for %s after set_input_files"
            % name)

    def cmd_download_video(self, args):
        """Phase 4: download the generated video via <a download>.

        Finds the target video (720x1280 / h-full, non-avatar) on the
        main page -- or uses args.src to pin the exact blob URL the
        client detected -- then clicks an in-page <a download> on it
        inside page.expect_download and saves to out_path. The daemon
        context was created without an explicit accept_downloads flag;
        Playwright defaults accept_downloads to True, so this is
        expected to work; if it ever does not, add accept_downloads=True
        to the Camoufox context (requires a daemon restart).
        """
        out_path = args.get("out_path")
        if not out_path:
            raise ValueError("download_video requires out_path")
        filename = args.get("filename") or os.path.basename(out_path)
        src = args.get("src") or self.page.evaluate(FIND_TARGET_VIDEO_JS)
        if not src:
            raise RuntimeError(
                "no generated video (720x1280 / h-full, non-avatar) "
                "on the page")
        self.log.info("download_video: src_prefix=%s out=%s",
                      src[:60], out_path)
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with self.page.expect_download(timeout=120000) as dl_info:
            self.page.evaluate(ANCHOR_DOWNLOAD_JS,
                               {"url": src, "filename": filename})
        dl = dl_info.value
        dl.save_as(out_path)
        size = os.path.getsize(out_path)
        if size < 10000:
            raise RuntimeError(
                f"downloaded file suspiciously small: {size} bytes")
        # The generation is done: release the hold, but only for the
        # caller that owns it -- a foreign download (e.g. a probe
        # downloading an old clip) must never end another job's
        # generation early. A failed download keeps the hold; the
        # owner is expected to release it (or it goes stale after
        # GEN_HOLD_TIMEOUT_SECS).
        owner = self.gen_owner_of(args)
        released, detail = self.release_generation(owner)
        if not released:
            self.log.warning(
                "download_video by owner=%s did not release the "
                "generation hold: %s", owner, detail)
        return {"path": out_path, "size_bytes": size,
                "src_prefix": src[:60],
                "generation_released": released}

    COMMANDS = ("status", "check_session", "send_code", "enter_code",
                "goto", "evaluate", "screenshot", "send_prompt",
                "attach_image", "download_video", "shutdown",
                "release_generation")

    def dispatch(self, cmd, args):
        if cmd == "shutdown":
            return {"outcome": "shutting-down"}
        fn = getattr(self, f"cmd_{cmd}", None)
        if fn is None:
            raise ValueError(f"unknown command: {cmd}")
        return fn(args or {})

    # ---------- heartbeat (main thread, fresh page only) ----------

    def heartbeat(self):
        try:
            page = self.ctx.new_page()
            try:
                page.goto("https://muse.ai/", timeout=60000,
                          wait_until="domcontentloaded")
                logged_in = False
                for _ in range(20):
                    if pc.looks_logged_in(self.body_of(page, 2000)):
                        logged_in = True
                        break
                    time.sleep(0.5)
                ck = pc.session_cookie(self.slot)
                self.last_session = {"logged_in": logged_in,
                                     "checked_at": now_cst(), "hatch_sess": ck}
                self.last_heartbeat = now_cst()
                self.log.info("heartbeat: logged_in=%s hatch_sess=%s",
                              logged_in, ck)
            finally:
                try:
                    page.close()
                except Exception:
                    pass
        except Exception as e:
            self.log.warning("heartbeat failed: %s", e)

    # ---------- socket server ----------

    def serve(self):
        try:
            os.unlink(self.sock_path)
        except FileNotFoundError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self.sock_path)
        srv.listen(8)
        srv.settimeout(1.0)
        os.chmod(self.sock_path, 0o600)
        self.log.info("listening on %s", self.sock_path)

        def handle(conn):
            try:
                buf = b""
                while b"\n" not in buf:
                    chunk = conn.recv(65536)
                    if not chunk:
                        return
                    buf += chunk
                    if len(buf) > 1_000_000:
                        return
                req = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
                # Generation serialization (Phase 4 fix): page-mutating
                # commands claim the slot's generation hold HERE, in the
                # handler thread, before enqueueing. Waiting on the main
                # thread would deadlock (the download that releases the
                # hold could never run). send_code/enter_code are NOT
                # gated (login flows, per task scope); status,
                # check_session, evaluate, screenshot, download_video
                # and release_generation are read-only or release the
                # hold, so they are not gated either.
                cmd = req.get("cmd")
                if cmd in GEN_GATED_CMDS:
                    rargs = req.get("args") or {}
                    wait_secs = rargs.pop("wait_secs", None)
                    owner = self.gen_owner_of(rargs)
                    ok, holder = self.acquire_generation(
                        owner, wait_secs if wait_secs is not None
                        else GEN_ACQUIRE_TIMEOUT_SECS)
                    if not ok:
                        resp = {"id": req.get("id"), "ok": False,
                                "error": (
                                    "slot busy: another generation is in "
                                    f"progress (owner={holder['owner']}, "
                                    f"started {holder['age_secs']}s ago); "
                                    "waited the full queue timeout. Retry "
                                    "later, or clear it with "
                                    "release_generation once the holder's "
                                    "client is known dead.")}
                        conn.sendall((json.dumps(resp, ensure_ascii=False)
                                      + "\n").encode("utf-8"))
                        return
                ev = threading.Event()
                box = {}
                self.cmd_q.put((req, ev, box))
                if not ev.wait(timeout=CMD_TIMEOUT_SECS):
                    resp = {"id": req.get("id"), "ok": False,
                            "error": "daemon command timed out"}
                else:
                    resp = box.get("resp", {"id": req.get("id"), "ok": False,
                                            "error": "no response"})
                conn.sendall((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            except Exception as e:
                try:
                    conn.sendall((json.dumps(
                        {"id": None, "ok": False, "error": str(e)},
                        ensure_ascii=False) + "\n").encode("utf-8"))
                except Exception:
                    pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass

        def accept_loop():
            while not self.stop_flag.is_set():
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                except Exception:
                    break
                threading.Thread(target=handle, args=(conn,), daemon=True).start()

        threading.Thread(target=accept_loop, daemon=True).start()
        return srv

    # ---------- main ----------

    def run(self):
        with open(self.pid_path, "w") as f:
            f.write(str(os.getpid()))
        self.log.info("daemon starting slot=%s idle_timeout_mins=%s",
                      self.slot, self.idle_timeout // 60 if self.idle_timeout else 0)
        fp_kwargs, self.fp_meta = pc.camoufox_kwargs(self.slot)
        self.log.info("fingerprint: %s", json.dumps(self.fp_meta, ensure_ascii=False))
        srv = self.serve()
        try:
            with Camoufox(headless=True,
                          proxy={"server": f"http://127.0.0.1:{self.port}"},
                          persistent_context=True, user_data_dir=self.profile,
                          **fp_kwargs) as ctx:
                self.ctx = ctx
                self.page = ctx.new_page()
                self.page.set_default_timeout(30000)
                fp_ok, fp_report = pc.fingerprint_selfcheck(self.page, self.fp_meta)
                self.log.info("fingerprint self-check ok=%s %s", fp_ok,
                              json.dumps(fp_report, ensure_ascii=False))
                # Initial session state (fresh page, main page untouched).
                try:
                    self.cmd_check_session({})
                except Exception as e:
                    self.log.warning("initial check_session failed: %s", e)
                next_heartbeat = time.time() + HEARTBEAT_SECS
                while not self.stop_flag.is_set():
                    try:
                        req, ev, box = self.cmd_q.get(
                            timeout=min(5, max(1, next_heartbeat - time.time())))
                    except queue.Empty:
                        req = None
                    if req is not None:
                        self.last_cmd_at = time.time()
                        cmd, args = req.get("cmd"), req.get("args") or {}
                        self.log.info("cmd %s args=%s", cmd,
                                      self._safe_args_for_log(cmd, args))
                        try:
                            result = self.dispatch(cmd, args)
                            box["resp"] = {"id": req.get("id"), "ok": True,
                                           "result": result}
                        except Exception as e:
                            self.log.warning("cmd %s failed: %s", cmd, e)
                            box["resp"] = {"id": req.get("id"), "ok": False,
                                           "error": str(e)}
                        ev.set()
                        if cmd == "shutdown":
                            self.log.info("shutdown command received")
                            break
                    now = time.time()
                    if now >= next_heartbeat:
                        self.heartbeat()
                        next_heartbeat = now + HEARTBEAT_SECS
                    if self.idle_timeout and now - self.last_cmd_at > self.idle_timeout:
                        self.log.info("idle timeout reached, exiting")
                        break
        finally:
            self.log.info("daemon exiting")
            try:
                srv.close()
            except Exception:
                pass
            for p in (self.sock_path, self.pid_path):
                try:
                    os.unlink(p)
                except Exception:
                    pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", type=int, required=True)
    ap.add_argument("--idle-timeout-mins", type=int, default=0)
    a = ap.parse_args()
    d = Daemon(a.slot, a.idle_timeout_mins)

    def on_signal(signum, frame):
        d.stop_flag.set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    d.run()


if __name__ == "__main__":
    main()
