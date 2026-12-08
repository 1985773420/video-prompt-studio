#!/usr/bin/env python3
"""download_golden.py <slot> <outfile> [target_duration_secs]
Open muse.ai in the slot's persistent profile and download the generated clip.

Lessons learned 2026-12-08 (job-3):
- The LAST <video> on the page is the Muse avatar video (480x480, ~4.96s,
  data-hatch-avatar-layer) — never take it.
- The generated clip is 720x1280; pick by videoWidth/videoHeight AND by
  duration closest to the target (slot 1's chat also holds the 6s volcano
  clip at 720x1280, so resolution alone picks the wrong video).
- The message video is a poster + play button until clicked; the <video>
  element only mounts after clicking play, so click it first.
- Blob URLs cannot be fetched via browser request; use in-page anchor
  download (expect_download).
Usage: download_golden.py 1 clips/clip1.mp4 3.0
"""
import os, sys
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

slot = sys.argv[1]
outfile = sys.argv[2]
target = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0
port = 18200 + int(slot)
profile_dir = f_FB + "/account-pool/japan/profile-jp-{slot}"
logdir = _JOB3 + "/logs"
os.makedirs(logdir, exist_ok=True)

def list_videos(page):
    return page.evaluate("""() => [...document.querySelectorAll('video')].map((v, i) => ({
        i, src: (v.currentSrc || v.src || '').slice(-40),
        w: v.videoWidth, h: v.videoHeight, d: v.duration,
        cls: (v.className || '').slice(0, 80),
        avatar: !!(v.getAttribute('data-hatch-avatar-layer') || v.closest('[data-hatch-avatar-layer]'))
    }))""")

with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True, accept_downloads=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    # Open the golden chat explicitly (sidebar entry, latest first)
    chat = page.get_by_text("生成雪地金毛奔跑视频")
    print("CHAT ENTRY:", chat.count(), flush=True)
    if chat.count():
        chat.first.click()
        page.wait_for_timeout(6000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(2000)
    vids = list_videos(page)
    print("VIDEOS BEFORE PLAY:", vids, flush=True)
    # Mount the message video: the chat pane is an inner scroll container, so
    # scroll every scrollable element to the bottom and scroll the latest
    # assistant message into view; videos mount via IntersectionObserver.
    # Poll up to ~40s for a 720x1280 video to appear.
    def has_target(vs):
        return any(v["w"] == 720 and v["h"] == 1280 and v["d"] and abs(v["d"] - target) < 1.0 for v in vs)
    for attempt in range(8):
        if has_target(vids):
            break
        page.evaluate("""() => {
            document.querySelectorAll('*').forEach(el => {
                if (el.scrollHeight > el.clientHeight + 50) el.scrollTop = el.scrollHeight;
            });
            const nodes = [...document.querySelectorAll('div, p')].filter(e => /视频已经生成好了|做好了/.test(e.innerText || '') && e.innerText.length < 200);
            if (nodes.length) nodes[nodes.length-1].scrollIntoView({block: 'center'});
        }""")
        page.wait_for_timeout(5000)
        vids = list_videos(page)
        print(f"VIDEOS POLL {attempt+1}:", vids, flush=True)
    if not has_target(vids):
        # last resort: click the mounted video (toggles play/mounts poster)
        try:
            page.locator("video").last.click(timeout=5000)
        except Exception as e:
            print("video click n/a:", e, flush=True)
        page.wait_for_timeout(3000)
        vids = list_videos(page)
        print("VIDEOS AFTER PLAY-CLICK:", vids, flush=True)
    # pick 720x1280 candidate with duration closest to target
    cands = [v for v in vids if v["w"] == 720 and v["h"] == 1280 and v["d"]]
    if not cands:
        cands = [v for v in vids if v["w"] == 720 and v["h"] == 1280]
    if not cands:
        print("NO 720x1280 VIDEO FOUND", flush=True)
        page.screenshot(path=f"{logdir}/download-{os.path.basename(outfile).replace('.mp4', '')}-FAIL.png")
        sys.exit(1)
    best = min(cands, key=lambda v: abs((v["d"] or 0) - target))
    print(f"CHOSEN: idx={best['i']} {best['w']}x{best['h']} dur={best['d']} target={target}", flush=True)
    src = page.evaluate("(i) => { const v = document.querySelectorAll('video')[i]; return v ? (v.currentSrc || v.src) : null; }", best["i"])
    print("SRC:", (src or "")[:120], flush=True)
    if not src:
        print("NO SRC", flush=True)
        sys.exit(1)
    with page.expect_download(timeout=120000) as dl_info:
        page.evaluate("""(url) => {
            const a = document.createElement('a');
            a.href = url; a.download = 'clip-download.mp4';
            document.body.appendChild(a); a.click(); a.remove();
        }""", src)
    dl = dl_info.value
    dl.save_as(outfile)
    print("SAVED:", outfile, "size:", os.path.getsize(outfile), flush=True)
    page.screenshot(path=f"{logdir}/download-{os.path.basename(outfile).replace('.mp4', '')}.png")
    print("DONE", flush=True)
