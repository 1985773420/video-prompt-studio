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
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True,
               accept_downloads=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    # open the test side chat
    chat = page.get_by_text("Generate train tunnel volcano video")
    print("CHAT ENTRY:", chat.count(), flush=True)
    if chat.count():
        chat.first.click()
        page.wait_for_timeout(6000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(2000)
    src = page.evaluate("""() => {
        const v = document.querySelector('video.h-full');
        return v ? (v.currentSrc || v.src) : null;
    }""")
    print("VIDEO SRC:", src, flush=True)
    if not src:
        print("NO VIDEO FOUND", flush=True)
        sys.exit(1)
    with page.expect_download(timeout=60000) as dl_info:
        page.evaluate("""(url) => {
            const a = document.createElement('a');
            a.href = url;
            a.download = 'account1-test-video.mp4';
            document.body.appendChild(a);
            a.click();
            a.remove();
        }""", src)
    dl = dl_info.value
    path = f"{outdir}/account{slot}-test-video.mp4"
    dl.save_as(path)
    print("SAVED:", path, "size:", os.path.getsize(path), flush=True)
    print("DONE", flush=True)
