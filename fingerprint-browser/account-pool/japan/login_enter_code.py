# DEPRECATED 2026-12-09 (Phase 2/3): superseded by daemon.py
# (send_code / enter_code commands) via daemon_client.py. Do NOT run: it
# opens its own Camoufox browser on the account profile and will collide
# with the resident daemon's profile lock. Kept for reference only.
import os, sys
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

slot = sys.argv[1]
code = sys.argv[2]
port = 18200 + int(slot)
profile_dir = f_FB + "/account-pool/japan/profile-jp-{slot}"
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(6000)
    print("URL:", page.url)
    body = page.inner_text("body")[:1500]
    print("BODY:", body)
    inputs = page.locator("input")
    print("INPUT COUNT:", inputs.count())
    if "コード" in body or inputs.count() >= 6:
        # fill code digit by digit across inputs
        for i, digit in enumerate(code):
            try:
                inputs.nth(i).fill(digit)
            except Exception as e:
                print(f"fill box {i} failed: {e}")
        page.wait_for_timeout(2000)
        page.screenshot(path=f_FB + "/account-pool/japan/code-filled-jp-{slot}.png")
        btn = page.get_by_role("button", name="次へ")
        if btn.count():
            btn.click()
        else:
            page.keyboard.press("Enter")
        page.wait_for_timeout(10000)
        print("AFTER CODE URL:", page.url)
        print("AFTER BODY:", page.inner_text("body")[:2000])
        page.screenshot(path=f_FB + "/account-pool/japan/loggedin-jp-{slot}.png")
        print("SCREENSHOT SAVED")
    else:
        page.screenshot(path=f_FB + "/account-pool/japan/loggedin-jp-{slot}.png")
        print("NO CODE PAGE - screenshot saved, check if already logged in")
