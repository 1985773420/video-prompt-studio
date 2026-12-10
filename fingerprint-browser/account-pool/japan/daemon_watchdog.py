#!/usr/bin/env python3
"""Daemon watchdog (Phase 2): ensure RESIDENT slot daemons (1, 2) are alive.

Run by a Muse cron every 5 minutes (the durable recovery path: the guest
systemd has no user bus, and /etc units do not survive VM replacement).
For each resident slot: if the daemon does not answer `status` on its
socket within 10s, (re)start it via daemon_manager (which enforces the
memory guard). After 3 consecutive failed restarts for a slot, stop trying
and leave run/watchdog-blocked-jp-N (cleared by a manual start) so the
watchdog does not hammer a broken slot forever.

Post-restart auto re-dial (added 2026-12-09, VM restarted twice that day):
daemon_manager refuses to start a slot whose proxy port is not
listening, and after a VM restart all sing-box proxies are gone while
their egress token is stale -- so a plain restart attempt always failed
and recovery needed a manual re-dial. When a resident slot is DOWN and
its proxy port is not listening, the watchdog now re-dials that slot
first (its dial_slotN_*.py, which fetches the current session's egress
token and verifies exit country + muse.ai 200), then attempts the
manager start as usual. Re-dial is attempted at most once per 30 min
per slot and never touches a slot whose daemon is up or whose proxy is
already listening, so a dead node cannot cause a dial loop.

Slot 3 is on-demand and is NEVER auto-restarted here.

Usage: daemon_watchdog.py
Exit: 0 if all resident daemons are up (or were restarted), 1 if any
resident daemon is down after the restart attempt.
State: run/watchdog-state.json ; log: run/watchdog.log
"""
import json, os, socket, subprocess, sys, time
from datetime import datetime, timezone

_STUDIO_HOME = os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio"))
JAPAN = os.path.join(_STUDIO_HOME, "fingerprint-browser/account-pool/japan")
RUN_DIR = os.path.join(JAPAN, "run")
VENV_PY = os.path.join(_STUDIO_HOME, "fingerprint-browser/venv/bin/python")
RESIDENT_SLOTS = (1, 2)
MAX_CONSEC_FAILURES = 3
REDIAL_COOLDOWN_SECS = 30 * 60  # at most one re-dial per slot per 30 min
SLOT_PORT = {1: 18201, 2: 18202}
SLOT_DIAL = {1: "dial_slot1_vg07.py", 2: "dial_slot2_ctcu02.py"}
STATE_PATH = os.path.join(RUN_DIR, "watchdog-state.json")
LOG_PATH = os.path.join(RUN_DIR, "watchdog.log")


def log(msg):
    line = (f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}Z "
            f"watchdog {msg}")
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_state():
    try:
        return json.load(open(STATE_PATH, encoding="utf-8"))
    except Exception:
        return {}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    json.dump(state, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_PATH)


def daemon_answers(slot):
    try:
        r = subprocess.run(
            [VENV_PY, os.path.join(JAPAN, "daemon_client.py"),
             str(slot), "status", "{}", "--timeout", "10"],
            capture_output=True, text=True, timeout=25)
        return json.loads(r.stdout).get("ok") is True
    except Exception:
        return False


def port_listening(port):
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=1)
        s.close()
        return True
    except Exception:
        return False


def redial(slot, state):
    """Re-dial a resident slot's proxy (post-VM-restart recovery).

    Only called when the slot's daemon is DOWN and its proxy port is not
    listening. Cooldown-guarded (30 min) so a dead node is not dialled
    every tick. Returns True if the proxy port is listening afterwards.
    Never raises: a dial failure must not break the restart attempt
    that follows, and the dial script itself never prints the token.
    """
    now = time.time()
    entry = state.get(str(slot), {})
    last = entry.get("last_redial", 0)
    if now - last < REDIAL_COOLDOWN_SECS:
        log(f"slot {slot}: re-dial skipped, last attempt "
            f"{int(now - last)}s ago (cooldown {REDIAL_COOLDOWN_SECS}s)")
        return False
    entry["last_redial"] = now
    state[str(slot)] = entry
    save_state(state)
    script = os.path.join(JAPAN, SLOT_DIAL[slot])
    log(f"slot {slot}: proxy 127.0.0.1:{SLOT_PORT[slot]} not listening, "
        f"re-dialling via {SLOT_DIAL[slot]}")
    try:
        r = subprocess.run(
            [VENV_PY, script], capture_output=True, text=True, timeout=120)
        tail = (r.stdout + r.stderr).strip().splitlines()[-3:]
        log(f"slot {slot}: re-dial exit={r.returncode}: "
            f"{' | '.join(tail)[:300]}")
    except Exception as e:
        log(f"slot {slot}: re-dial error: {e}")
        return False
    ok = port_listening(SLOT_PORT[slot])
    log(f"slot {slot}: proxy listening after re-dial: {ok}")
    return ok


def main():
    os.makedirs(RUN_DIR, exist_ok=True)
    state = load_state()
    # Boolean only, never the value: whether this run's environment
    # carries a fresh egress token determines if re-dial can work.
    log(f"egress token present: "
        f"{'yes' if os.environ.get('HTTPS_PROXY') else 'no'}")
    overall_ok = True
    for slot in RESIDENT_SLOTS:
        blocked_path = os.path.join(RUN_DIR, f"watchdog-blocked-jp-{slot}")
        if daemon_answers(slot):
            state[str(slot)] = {"consec_failures": 0,
                                "last_ok": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
            if os.path.exists(blocked_path):
                os.remove(blocked_path)
            log(f"slot {slot}: up")
            continue
        if os.path.exists(blocked_path):
            log(f"slot {slot}: DOWN but blocked after repeated failures; "
                f"manual start required (remove {blocked_path} after fixing)")
            overall_ok = False
            continue
        if not port_listening(SLOT_PORT[slot]):
            # VM restart (or proxy crash): the manager start would
            # refuse with "proxy not listening", so re-dial first.
            redial(slot, state)
        log(f"slot {slot}: DOWN, attempting restart via daemon_manager")
        r = subprocess.run(
            [VENV_PY, os.path.join(JAPAN, "daemon_manager.py"),
             "start", str(slot)],
            capture_output=True, text=True, timeout=180)
        ok = daemon_answers(slot)
        entry = state.get(str(slot), {"consec_failures": 0})
        if ok:
            entry = {"consec_failures": 0,
                     "last_ok": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
            log(f"slot {slot}: restarted OK")
        else:
            entry["consec_failures"] = entry.get("consec_failures", 0) + 1
            entry["last_fail"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            entry["manager_output"] = (r.stdout + r.stderr)[-500:]
            log(f"slot {slot}: restart FAILED "
                f"(consec={entry['consec_failures']}): {(r.stdout + r.stderr)[-300:]}")
            overall_ok = False
            if entry["consec_failures"] >= MAX_CONSEC_FAILURES:
                open(blocked_path, "w").write(
                    f"blocked after {entry['consec_failures']} failed restarts\n")
                log(f"slot {slot}: BLOCKED after {MAX_CONSEC_FAILURES} failures")
        state[str(slot)] = entry
    save_state(state)
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())
