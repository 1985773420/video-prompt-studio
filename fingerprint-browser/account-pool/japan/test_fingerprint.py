#!/usr/bin/env python3
# DEPRECATED 2026-12-09 (Phase 4): superseded by the daemon's own
# fingerprint self-check at launch (see daemon.py status -> fingerprint).
# Do NOT run while a daemon holds the profile -- it opens Camoufox on the
# live profile and will hit the profile lock.
"""Fingerprint stability test: launch a slot's profile with its fixed preset
and print the in-page identity (UA / language / timezone / screen / WebGL).
Run twice for the same slot: all identity values must be identical.
Usage: test_fingerprint.py <slot> [output-json-path]
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool_common as pc

os.environ.setdefault("XDG_CACHE_HOME", os.path.join(pc.FB, "cache"))
os.environ.setdefault("TMPDIR", os.path.join(pc.FB, "tmp"))
from camoufox.sync_api import Camoufox

slot = int(sys.argv[1])
out_path = sys.argv[2] if len(sys.argv) > 2 else None
kwargs, meta = pc.camoufox_kwargs(slot)
print("LAUNCH META:", json.dumps(meta, ensure_ascii=False), flush=True)
with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{pc.slot_port(slot)}"},
              persistent_context=True, user_data_dir=pc.profile_dir(slot),
              **kwargs) as ctx:
    page = ctx.new_page()
    page.goto("about:blank")
    ok, report = pc.fingerprint_selfcheck(page, meta)
    print("SELFCHECK OK:", ok, flush=True)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    if out_path:
        json.dump(report, open(out_path, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
print("DONE", flush=True)
