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
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(2000)
    info = page.evaluate("""() => {
        const out = [];
        document.querySelectorAll('video').forEach((v, i) => {
            let el = v, chain = [];
            for (let d = 0; d < 5 && el; d++) { chain.push(el.tagName + '.' + (el.className||'').toString().slice(0,80)); el = el.parentElement; }
            const btns = [];
            let p = v.parentElement;
            for (let d = 0; d < 4 && p; d++) {
                p.querySelectorAll('button, a').forEach(b => btns.push((b.tagName) + ':' + (b.getAttribute('aria-label')||b.textContent||'').trim().slice(0,40) + ' href=' + (b.getAttribute('href')||'')));
                p = p.parentElement;
            }
            out.push({i, src: (v.currentSrc||v.src).slice(0,80), visible: v.offsetParent !== null, w: v.videoWidth, h: v.videoHeight, dur: v.duration, chain, btns: [...new Set(btns)].slice(0,10)});
        });
        return out;
    }""")
    import json
    print(json.dumps(info, ensure_ascii=False, indent=2))
