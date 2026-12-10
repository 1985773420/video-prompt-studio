#!/usr/bin/env python3
"""Pool status snapshot (Phase 5A scheduler, READ-ONLY).

Prints one JSON object: per-slot daemon/session state for slots 1-8,
plus host memory and the adaptive MAX_ACTIVE. Space dispatch tasks call
this to choose an account (filter offline/cooling/backed-off, prefer a
warm-idle slot, round-robin the rest) without guessing.

- Daemon state comes from the socket `status` command only: it opens NO
  page and launches NO browser. A slot whose daemon is down reports
  state "cold" without touching anything.
- Session truth is the daemon's last_session (from its own
  check_session/heartbeat), NOT a fresh probe -- this call must stay
  cheap and side-effect free.
- No prompt text, no codes, no credentials are printed.

Usage: pool_status.py [--slots 1,2,3,4,5]
Exit: 0 always (a slot that is down is data, not an error).
"""
import argparse, json, os, subprocess, sys, time

_STUDIO_HOME = os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio"))
JAPAN = os.path.join(_STUDIO_HOME, "fingerprint-browser/account-pool/japan")
RUN_DIR = os.path.join(JAPAN, "run")
VENV_PY = os.path.join(_STUDIO_HOME, "fingerprint-browser/venv/bin/python")

sys.path.insert(0, JAPAN)
from daemon_manager import (KNOWN_SLOTS, RESIDENT_SLOTS, max_active,
                            mem_available_mb)

POOL_PATH = os.path.join(JAPAN, "pool.json")


def pool_rows():
    try:
        rows = json.load(open(POOL_PATH, encoding="utf-8"))
        return {int(r["slot"]): r for r in rows}
    except Exception:
        return {}


def daemon_status(slot):
    try:
        r = subprocess.run(
            [VENV_PY, os.path.join(JAPAN, "daemon_client.py"),
             str(slot), "status", "{}", "--timeout", "10"],
            capture_output=True, text=True, timeout=20)
        d = json.loads(r.stdout)
        return d.get("result") if d.get("ok") else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slots", default="",
                    help="comma list, default all known slots 1-8")
    a = ap.parse_args()
    slots = ([int(x) for x in a.slots.split(",") if x.strip()]
             if a.slots else list(KNOWN_SLOTS))
    rows = pool_rows()
    avail = mem_available_mb()
    out = {"at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "mem_available_mb": avail,
           "max_active": max_active(avail),
           "slots": []}
    active = 0
    for slot in slots:
        row = rows.get(slot, {})
        st = daemon_status(slot)
        profile = os.path.isdir(os.path.join(JAPAN, f"profile-jp-{slot}"))
        if st:
            active += 1
            gen = st.get("generation") or {}
            sess = st.get("last_session") or {}
            state = ("busy" if gen.get("holder") else
                     "online" if slot in RESIDENT_SLOTS else "warm-idle")
            item = {"slot": slot,
                    "resident": slot in RESIDENT_SLOTS,
                    "state": state,
                    "node": row.get("node_name"),
                    "account_assigned": bool(row.get("account")),
                    "profile_exists": profile,
                    "logged_in": sess.get("logged_in"),
                    "session_checked_at": sess.get("checked_at"),
                    "idle_secs": st.get("idle_secs"),
                    "idle_timeout_mins": st.get("idle_timeout_mins"),
                    "generation_holder": gen.get("holder"),
                    "uptime_secs": st.get("uptime_secs")}
        else:
            item = {"slot": slot,
                    "resident": slot in RESIDENT_SLOTS,
                    "state": "cold" if profile else "unbuilt",
                    "node": row.get("node_name"),
                    "account_assigned": bool(row.get("account")),
                    "profile_exists": profile,
                    "logged_in": None,
                    "session_checked_at": None,
                    "idle_secs": None,
                    "idle_timeout_mins": None,
                    "generation_holder": None,
                    "uptime_secs": None}
        out["slots"].append(item)
    out["active_daemons"] = active
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
