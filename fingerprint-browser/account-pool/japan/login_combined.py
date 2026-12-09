# DEPRECATED 2026-12-09 (Phase 2/3): superseded by daemon.py
# (send_code / enter_code commands) via daemon_client.py. Do NOT run: it
# opens its own Camoufox browser on the account profile and will collide
# with the resident daemon's profile lock. Kept for reference only.
import os, sys, time, re
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

slot = sys.argv[1]
email = sys.argv[2]
code_file = f_FB + "/account-pool/japan/code-jp-{slot}.txt"
# clear old code file
if os.path.exists(code_file):
    os.remove(code_file)
port = 18200 + int(slot)
profile_dir = f_FB + "/account-pool/japan/profile-jp-{slot}"
print(f"slot {slot} email {email} waiting for code in {code_file}", flush=True)
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    print("URL:", page.url, flush=True)
    # if already logged in, stop
    body = page.inner_text("body")
    if "コード" not in body and "ログイン" not in body:
        print("MAYBE ALREADY LOGGED IN", body[:500], flush=True)
    inp = page.locator("input").first
    inp.click()
    inp.fill(email)
    page.wait_for_timeout(1000)
    btn = page.get_by_role("button", name="次へ")
    btn.click()
    page.wait_for_timeout(8000)
    print("AFTER NEXT:", page.inner_text("body")[:800], flush=True)
    page.screenshot(path=f_FB + "/account-pool/japan/code-jp-{slot}.png")
    print("CODE SENT - waiting for code file", flush=True)
    # poll for code
    code = None
    for _ in range(120):  # 10 minutes
        if os.path.exists(code_file):
            txt = open(code_file).read().strip()
            m = re.search(r"\d{6}", txt)
            if m:
                code = m.group(0)
                break
        time.sleep(5)
    if not code:
        print("TIMEOUT waiting for code", flush=True)
        sys.exit(2)
    print(f"GOT CODE, entering...", flush=True)
    inputs = page.locator("input")
    print("INPUT COUNT:", inputs.count(), flush=True)
    # OTP is a single input (6 visual boxes) + a remember-device checkbox; fill whole code into first input
    inputs.nth(0).click()
    inputs.nth(0).fill(code)
    page.wait_for_timeout(2000)
    btn = page.get_by_role("button", name="次へ")
    if btn.count():
        btn.click()
    page.wait_for_timeout(12000)
    print("AFTER CODE URL:", page.url, flush=True)
    print("AFTER BODY:", page.inner_text("body")[:2000], flush=True)
    page.screenshot(path=f_FB + "/account-pool/japan/loggedin-jp-{slot}.png")
    print("DONE", flush=True)
