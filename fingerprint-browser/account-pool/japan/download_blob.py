# DEPRECATED 2026-12-09 (Phase 4): superseded by daemon.py
# (send_prompt / download_video commands) + generate_via_daemon.py via the
# daemon socket. Do NOT run: it opens its own Camoufox browser on the
# account profile and will collide with the resident daemon's profile lock.
# Kept for reference only; do not delete before Phase 4 sign-off.
import os, sys, base64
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
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(3000)
    # get unique blob urls from video elements
    srcs = page.evaluate("""() => {
        const vs = [...document.querySelectorAll('video')].map(v => v.currentSrc || v.src).filter(Boolean);
        return [...new Set(vs)];
    }""")
    print("BLOB SRCS:", srcs, flush=True)
    for i, src in enumerate(srcs):
        b64 = page.evaluate("""async (url) => {
            const r = await fetch(url);
            const buf = await r.arrayBuffer();
            let binary = '';
            const bytes = new Uint8Array(buf);
            const chunk = 0x8000;
            for (let j = 0; j < bytes.length; j += chunk) {
                binary += String.fromCharCode.apply(null, bytes.subarray(j, j + chunk));
            }
            return btoa(binary);
        }""", src)
        data = base64.b64decode(b64)
        print(f"blob {i}: {len(data)} bytes, head={data[:12]!r}", flush=True)
        path = f"{outdir}/account{slot}-test-video-{i}.mp4"
        open(path, "wb").write(data)
        print("SAVED:", path, flush=True)
    print("DONE", flush=True)
