#!/usr/bin/env python3
# DEPRECATED 2026-12-09 (Phase 2/3): superseded by daemon.py
# (send_code / enter_code commands) via daemon_client.py. Do NOT run: it
# opens its own Camoufox browser on the account profile and will collide
# with the resident daemon's profile lock. Kept for reference only.
"""Session probe for one slot: open muse.ai with the account's FIXED
fingerprint and report whether the session is alive (chat shell visible
and/or hatch_sess cookie present and unexpired) plus the in-page identity
self-check. Never sends a code, never logs in, never modifies the profile.
Usage: login_probe.py <slot> [url]
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool_common as pc

os.environ.setdefault("XDG_CACHE_HOME", os.path.join(pc.FB, "cache"))
os.environ.setdefault("TMPDIR", os.path.join(pc.FB, "tmp"))
from camoufox.sync_api import Camoufox

slot = int(sys.argv[1])
port = pc.slot_port(slot)
url = sys.argv[2] if len(sys.argv) > 2 else "https://muse.ai/"
kwargs, meta = pc.camoufox_kwargs(slot)
print("LAUNCH META:", json.dumps(meta, ensure_ascii=False), flush=True)
print("HATCH_SESS (before open):",
      json.dumps(pc.session_cookie(slot), ensure_ascii=False), flush=True)
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"},
              persistent_context=True, user_data_dir=pc.profile_dir(slot),
              **kwargs) as ctx:
    page = ctx.new_page()
    try:
        page.goto(url, timeout=60000, wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        body = page.inner_text("body")
        print("URL:", page.url, flush=True)
        print("TITLE:", page.title(), flush=True)
        print("LOGGED_IN:", pc.looks_logged_in(body), flush=True)
        print("BODY_HEAD:", body[:1000], flush=True)
        fp_ok, fp_report = pc.fingerprint_selfcheck(page, meta)
        print("FINGERPRINT SELFCHECK OK:", fp_ok, flush=True)
        print(json.dumps(fp_report, ensure_ascii=False, indent=2), flush=True)
        page.screenshot(path=os.path.join(pc.JAPAN, f"login-jp-{slot}.png"), full_page=False)
        print("SCREENSHOT SAVED", flush=True)
    except Exception as e:
        print("ERR:", e, flush=True)
        try:
            page.screenshot(path=os.path.join(pc.JAPAN, f"login-jp-{slot}-err.png"))
        except Exception:
            pass
print("HATCH_SESS (after close):",
      json.dumps(pc.session_cookie(slot), ensure_ascii=False), flush=True)
