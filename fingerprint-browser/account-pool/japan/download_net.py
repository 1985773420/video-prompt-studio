# DEPRECATED 2026-12-09 (Phase 4): superseded by daemon.py
# (send_prompt / download_video commands) + generate_via_daemon.py via the
# daemon socket. Do NOT run: it opens its own Camoufox browser on the
# account profile and will collide with the resident daemon's profile lock.
# Kept for reference only; do not delete before Phase 4 sign-off.
import os, sys
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

slot = sys.argv[1]
port = 18200 + int(slot)
profile_dir = f_FB + "/account-pool/japan/profile-jp-{slot}"
outdir = f_FB + "/account-pool/japan/results"
os.makedirs(outdir, exist_ok=True)
saved = []

def on_response(resp):
    try:
        url = resp.url
        ct = resp.headers.get("content-type", "")
        if "video" in ct or url.endswith(".mp4"):
            print(f"VIDEO RESPONSE: {resp.status} {ct} {url[:200]}", flush=True)
            body = resp.body()
            print(f"  body {len(body)} bytes", flush=True)
            if len(body) > 10000:
                path = f"{outdir}/account{slot}-test-video-net.mp4"
                open(path, "wb").write(body)
                saved.append(path)
                print("  SAVED:", path, flush=True)
    except Exception as e:
        print("resp handler err:", e, flush=True)

with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True) as ctx:
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(10000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(3000)
    # click the video to play it, which should trigger fetch
    videos = page.locator("video")
    print("VIDEO COUNT:", videos.count(), flush=True)
    if videos.count():
        try:
            videos.last.click()
            print("clicked video", flush=True)
        except Exception as e:
            print("click err:", e, flush=True)
    page.wait_for_timeout(20000)
    print("SAVED FILES:", saved, flush=True)
    print("DONE", flush=True)
