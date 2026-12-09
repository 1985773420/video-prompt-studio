# DEPRECATED 2026-12-09 (Phase 2/3): superseded by daemon.py
# (send_code / enter_code commands) via daemon_client.py. Do NOT run: it
# opens its own Camoufox browser on the account profile and will collide
# with the resident daemon's profile lock. Kept for reference only.
import os, sys, json
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

slot = sys.argv[1]
email = sys.argv[2]
port = 18200 + int(slot)
profile_dir = f_FB + "/account-pool/japan/profile-jp-{slot}"
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    print("URL:", page.url)
    # find email/phone input
    inp = page.locator("input").first
    inp.click()
    inp.fill(email)
    page.wait_for_timeout(1000)
    # click Next button (次へ)
    btn = page.get_by_role("button", name="次へ")
    if btn.count() == 0:
        btn = page.locator("button").last
    btn.click()
    page.wait_for_timeout(8000)
    print("AFTER NEXT URL:", page.url)
    print("BODY:", page.inner_text("body")[:2000])
    page.screenshot(path=f_FB + "/account-pool/japan/code-jp-{slot}.png")
    print("SCREENSHOT SAVED")
