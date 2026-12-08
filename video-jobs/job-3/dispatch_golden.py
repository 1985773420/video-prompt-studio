#!/usr/bin/env python3
"""dispatch_golden.py <slot> <prompt_file> <prefix>
Parameterized dispatch for job-3 golden retriever snow video.
slot: 1 or 2 ; prompt_file: path to prompt txt ; prefix: e.g. clip1
Writes screenshots + log under logs/
"""
import os, sys, time
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
os.environ.setdefault("XDG_CACHE_HOME", _FB + "/cache")
os.environ.setdefault("TMPDIR", _FB + "/tmp")
from camoufox.sync_api import Camoufox

slot = sys.argv[1]
prompt_file = sys.argv[2]
prefix = sys.argv[3]
port = 18200 + int(slot)
profile_dir = f_FB + "/account-pool/japan/profile-jp-{slot}"
logdir = _JOB3 + "/logs"
os.makedirs(logdir, exist_ok=True)
prompt = open(prompt_file, encoding="utf-8").read().strip()
print(f"SLOT={slot} PORT={port} PROFILE={profile_dir} PREFIX={prefix} PROMPT_LEN={len(prompt)}", flush=True)

with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{port}"}, persistent_context=True, user_data_dir=profile_dir, geoip=True) as ctx:
    page = ctx.new_page()
    page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    print("URL:", page.url, flush=True)
    body0 = page.inner_text("body")
    print("BODY_HEAD:", body0[:800], flush=True)
    page.screenshot(path=f"{logdir}/{prefix}-start.png")
    box = page.locator("textarea, [contenteditable='true']").first
    print("INPUT FOUND:", box.count(), flush=True)
    box.click()
    box.fill(prompt)
    page.wait_for_timeout(1000)
    page.keyboard.press("Enter")
    print("MESSAGE SENT", flush=True)
    video_seen = False
    for i in range(10):
        page.wait_for_timeout(60000)
        body = page.inner_text("body")
        nvid = page.locator("video").count()
        print(f"--- t+{i+1}min video_tags={nvid} ---", flush=True)
        print(body[-1500:], flush=True)
        page.screenshot(path=f"{logdir}/{prefix}-t{i+1}.png")
        if nvid > 0:
            video_seen = True
            print("VIDEO TAG PRESENT", flush=True)
        if nvid > 0 and (".mp4" in body or "下载" in body):
            print("POSSIBLE VIDEO RESULT", flush=True)
    print("DONE POLLING video_seen=", video_seen, flush=True)
