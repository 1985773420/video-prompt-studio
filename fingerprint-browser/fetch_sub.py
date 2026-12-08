import os, sys
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

url = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else _FB + "/clash/subscription.yaml"
with Camoufox(headless=True) as browser:
    ctx = browser.new_context(ignore_https_errors=True)
    page = ctx.new_page()
    try:
        resp = page.goto(url, timeout=60000, wait_until="domcontentloaded")
        print("STATUS:", resp.status if resp else None)
        page.wait_for_timeout(8000)
        body = page.inner_text("body")
        print("BODY_LEN:", len(body))
        print("BODY_HEAD:", body[:2000])
        with open(out, "w", encoding="utf-8") as f:
            f.write(body)
        print("SAVED:", out)
    except Exception as e:
        print("ERR:", e)
        page.screenshot(path=_FB + "/clash/sub_fetch.png")
        print("SCREENSHOT SAVED")
