#!/usr/bin/env python3
# DEPRECATED 2026-12-09 (Phase 4): do NOT run while a daemon holds the
# profile -- it launches Camoufox on the live profile and will hit the
# profile lock. Snapshot only after stopping that slot's daemon with
# daemon_manager.py stop N (backups are in profile-backups/). The
# restore-verify step launches a TEMP copy only and is safe.
"""Profile snapshot + session export (Phase 1).

For each logged-in slot (default 1,2,3):
  1. tar the whole profile dir to profile-backups/jp-N-<UTC timestamp>.tar.gz
     (mode 600). Refuses to run while a browser holds that profile.
  2. Launch the profile ONCE with its fixed fingerprint and export
     storage_state (cookies + localStorage) to
     profile-backups/jp-N-storage-state.json (mode 600).
  3. Verify the snapshot by restoring it into a TEMP copy, launching the
     copy, and opening muse.ai: the chat shell must appear (logged-in).
     The temp copy is deleted afterwards; the live profile is never touched
     by the restore test.

Backups contain live session cookies: local only, mode 600, NEVER commit to
Git, NEVER upload, NEVER send anywhere. Restore is for a damaged profile,
never for sharing a session.

Usage: snapshot_profiles.py [slot ...]   (default: 1 2 3)
"""
import json, os, shutil, subprocess, sys, tarfile, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool_common as pc

os.environ.setdefault("XDG_CACHE_HOME", os.path.join(pc.FB, "cache"))
os.environ.setdefault("TMPDIR", os.path.join(pc.FB, "tmp"))
from camoufox.sync_api import Camoufox

BACKUP_DIR = os.path.join(pc.JAPAN, "profile-backups")
os.makedirs(BACKUP_DIR, exist_ok=True)
readme = os.path.join(BACKUP_DIR, "README.md")
if not os.path.exists(readme):
    open(readme, "w", encoding="utf-8").write(
        "# Profile backups -- CREDENTIALS\n\n"
        "These archives contain live Muse session cookies (hatch_sess, ~13 months).\n"
        "Local only. Mode 600. NEVER commit to Git, NEVER upload, NEVER send.\n"
        "Restore only a damaged profile of the SAME account; never share a session.\n")
    os.chmod(readme, 0o600)


def profile_in_use(slot):
    try:
        out = subprocess.run(["ps", "-eo", "args"], capture_output=True,
                             text=True, timeout=10).stdout
        return f"profile-jp-{slot}" in out
    except Exception:
        return True  # fail safe


def tar_profile(slot, stamp):
    src = pc.profile_dir(slot)
    dst = os.path.join(BACKUP_DIR, f"jp-{slot}-{stamp}.tar.gz")
    with tarfile.open(dst, "w:gz") as tf:
        tf.add(src, arcname=f"profile-jp-{slot}")
    os.chmod(dst, 0o600)
    return dst


def export_and_check(slot):
    """Launch once with the fixed fingerprint, export storage_state, and
    confirm the live profile is still logged in. Returns result dict."""
    kwargs, meta = pc.camoufox_kwargs(slot)
    state_path = os.path.join(BACKUP_DIR, f"jp-{slot}-storage-state.json")
    res = {"slot": slot, "launch_meta": meta}
    with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{pc.slot_port(slot)}"},
                  persistent_context=True, user_data_dir=pc.profile_dir(slot),
                  **kwargs) as ctx:
        ctx.storage_state(path=state_path)
        os.chmod(state_path, 0o600)
        st = json.load(open(state_path, encoding="utf-8"))
        cookies = [c for c in st.get("cookies", [])
                   if c.get("domain") in (".muse.ai", "muse.ai")]
        res["storage_state_cookies_muse_ai"] = len(cookies)
        res["storage_state_has_hatch_sess"] = any(
            c.get("name") == "hatch_sess" for c in cookies)
        page = ctx.new_page()
        page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
        for _ in range(20):
            if pc.looks_logged_in(page.inner_text("body")):
                res["live_profile_logged_in"] = True
                break
            time.sleep(0.5)
        else:
            res["live_profile_logged_in"] = False
        fp_ok, fp_report = pc.fingerprint_selfcheck(page, meta)
        res["fingerprint_selfcheck_ok"] = fp_ok
        res["fingerprint"] = {k: fp_report.get(k) for k in
                              ("userAgent", "language", "timezone", "screen")}
    res["storage_state_path"] = state_path
    return res


def verify_restore(slot, tar_path):
    """Restore the tar into a TEMP dir, launch the copy, open muse.ai.
    Returns True iff the restored copy lands logged in. Temp dir removed."""
    tmp = f"/tmp/restore-jp-{slot}"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    try:
        with tarfile.open(tar_path, "r:gz") as tf:
            tf.extractall(tmp)
        copy_dir = os.path.join(tmp, f"profile-jp-{slot}")
        kwargs, meta = pc.camoufox_kwargs(slot)
        with Camoufox(headless=True, proxy={"server": f"http://127.0.0.1:{pc.slot_port(slot)}"},
                      persistent_context=True, user_data_dir=copy_dir,
                      **kwargs) as ctx:
            page = ctx.new_page()
            page.goto("https://muse.ai/", timeout=60000, wait_until="domcontentloaded")
            for _ in range(20):
                if pc.looks_logged_in(page.inner_text("body")):
                    return True
                time.sleep(0.5)
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    slots = [int(a) for a in sys.argv[1:]] or [1, 2, 3]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    report = {}
    for slot in slots:
        print(f"== slot {slot} ==", flush=True)
        if profile_in_use(slot):
            print(f"SKIP slot {slot}: a browser currently holds profile-jp-{slot}",
                  flush=True)
            report[slot] = {"error": "profile in use"}
            continue
        tar_path = tar_profile(slot, stamp)
        print(f"tar backup: {tar_path}", flush=True)
        res = export_and_check(slot)
        res["tar_path"] = tar_path
        print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)
        ok = verify_restore(slot, tar_path)
        res["restore_verified_logged_in"] = ok
        print(f"restore verification slot {slot}: logged_in={ok}", flush=True)
        report[slot] = res
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    bad = [s for s, r in report.items()
           if r.get("error") or not r.get("live_profile_logged_in")
           or not r.get("storage_state_has_hatch_sess")
           or not r.get("restore_verified_logged_in")]
    if bad:
        print(f"SNAPSHOT FAILED for slots: {bad}", flush=True)
        sys.exit(2)
    print("SNAPSHOT OK for all slots", flush=True)


if __name__ == "__main__":
    main()
