#!/usr/bin/env python3
"""Daemon manager (Phase 2, extended Phase 5A scheduler): start / stop /
status / restart / wake slot daemons.

Memory guard (hard): a daemon is only started when the host reports at
least MIN_FREE_MB available, otherwise it refuses with a clear error
instead of dragging the host down. Resident slots are 1 and 2; slot 3+
are on-demand (started with an idle timeout, never auto-restarted by the
watchdog).

Phase 5A scheduling rules (POOL_SCHEDULING_DESIGN.md §2.3):
- Wake (on-demand start) additionally requires MemAvailable >=
  WAKE_MIN_FREE_MB (600MB: one browser ~550MB + headroom) AND
  active daemons < MAX_ACTIVE, where MAX_ACTIVE adapts to current
  available memory: 2 + floor(max(0, avail-600)/600), capped at 6.
  When the wake is refused for memory, the caller QUEUES and retries
  (it is not a failure). If memory is short, wake() first tries LRU
  eviction of the least-recently-used warm-idle on-demand daemon
  (never a resident slot, never a slot holding a generation).
- `wake` is the only sanctioned way for a dispatch task to bring up a
  cold slot; `start` keeps the old direct behaviour for manual use.

Usage: daemon_manager.py start|stop|status|restart <slot|all> [--idle-timeout-mins N]
       daemon_manager.py wake <slot> [--idle-timeout-mins N]
       daemon_manager.py can-wake <slot> | max-active | evict-lru
"""
import json, os, signal, subprocess, sys, time

_STUDIO_HOME = os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio"))
JAPAN = os.path.join(_STUDIO_HOME, "fingerprint-browser/account-pool/japan")
RUN_DIR = os.path.join(JAPAN, "run")
os.makedirs(RUN_DIR, exist_ok=True)
VENV_PY = os.path.join(_STUDIO_HOME, "fingerprint-browser/venv/bin/python")
# One Camoufox instance measures ~340-430MB RSS on this host. The guard
# requires enough available memory for one more browser plus headroom.
# Available memory floats with the balloon (measured 965-1573MB on
# 2026-12-09); a refusal is transient -- the watchdog retries every 5 min.
MIN_FREE_MB = 500
RESIDENT_SLOTS = (1, 2)
# Phase 5A: scheduling-layer wake rules (on top of the 500MB hard guard).
WAKE_MIN_FREE_MB = 600   # one browser (~550MB) + headroom
MAX_ACTIVE_CAP = 6       # never more than 6 concurrent browsers
ON_DEMAND_IDLE_MINS = 30
KNOWN_SLOTS = (1, 2, 3, 4, 5, 6, 7, 8)


def mem_available_mb():
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    return 0


def port_listening(port):
    import socket
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=1)
        s.close()
        return True
    except Exception:
        return False


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def daemon_pid(slot):
    try:
        return int(open(os.path.join(RUN_DIR, f"daemon-jp-{slot}.pid")).read().strip())
    except Exception:
        return None


def client_status(slot, timeout=15):
    """status via socket; returns None if the daemon does not answer."""
    try:
        r = subprocess.run([VENV_PY, os.path.join(JAPAN, "daemon_client.py"),
                            str(slot), "status", "{}",
                            "--timeout", str(timeout)],
                           capture_output=True, text=True, timeout=timeout + 10)
        d = json.loads(r.stdout)
        return d if d.get("ok") else None
    except Exception:
        return None


def start(slot, idle_timeout_mins=0):
    if client_status(slot, timeout=5):
        print(f"slot {slot}: daemon already running")
        return True
    avail = mem_available_mb()
    if avail < MIN_FREE_MB:
        print(f"REFUSED slot {slot}: only {avail}MB available, need >={MIN_FREE_MB}MB "
              f"to start another browser daemon")
        return False
    port = 18200 + slot
    if not port_listening(port):
        print(f"slot {slot}: slot proxy 127.0.0.1:{port} is NOT listening; "
              f"start it first with dial_slot{slot}_*.py (needs a fresh "
              f"HTTPS_PROXY token in this session)")
        return False
    out = open(os.path.join(RUN_DIR, f"daemon-jp-{slot}.out"), "w")
    cmd = [VENV_PY, os.path.join(JAPAN, "daemon.py"), "--slot", str(slot)]
    if idle_timeout_mins:
        cmd += ["--idle-timeout-mins", str(idle_timeout_mins)]
    subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT,
                     start_new_session=True, cwd=JAPAN)
    for _ in range(60):
        st = client_status(slot, timeout=5)
        if st:
            print(f"slot {slot}: daemon up, rss={st['result'].get('rss_mb')}MB, "
                  f"session={st['result'].get('last_session')}")
            return True
        time.sleep(2)
    print(f"slot {slot}: daemon did NOT answer status within 120s; "
          f"see {RUN_DIR}/daemon-jp-{slot}.log")
    return False


def stop(slot):
    pid = daemon_pid(slot)
    st = client_status(slot, timeout=5)
    if st:
        subprocess.run([VENV_PY, os.path.join(JAPAN, "daemon_client.py"),
                        str(slot), "shutdown", "{}",
                        "--timeout", "30"], capture_output=True, timeout=45)
        for _ in range(15):
            if not pid_alive(pid or -1):
                break
            time.sleep(1)
    if pid and pid_alive(pid):
        print(f"slot {slot}: shutdown did not stop PID {pid}; SIGTERM the tree")
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
        for _ in range(10):
            if not pid_alive(pid):
                break
            time.sleep(0.5)
    if pid and pid_alive(pid):
        subprocess.run(["pkill", "-KILL", "-P", str(pid)], capture_output=True)
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass
    gone = not (pid and pid_alive(pid))
    print(f"slot {slot}: stopped={gone}")
    return gone


def status(slot):
    st = client_status(slot, timeout=10)
    pid = daemon_pid(slot)
    if st:
        r = st["result"]
        print(f"slot {slot}: RUNNING pid={pid} rss={r.get('rss_mb')}MB "
              f"uptime={r.get('uptime_secs')}s session={r.get('last_session')} "
              f"fp={bool(r.get('fingerprint'))}")
        return True
    print(f"slot {slot}: DOWN (pid file={pid}, alive={pid_alive(pid) if pid else False})")
    return False


def max_active(avail_mb=None):
    """Adaptive concurrent-browser cap (Phase 5A §2.3).

    MAX_ACTIVE = 2 + floor(max(0, avail-600)/600), capped at 6, floored
    at 2 (the residents). Formula is a design inference -- tune live;
    principle: rather queue than push the host into swap.
    """
    avail = mem_available_mb() if avail_mb is None else avail_mb
    extra = max(0, avail - WAKE_MIN_FREE_MB) // 600
    return max(2, min(MAX_ACTIVE_CAP, 2 + extra))


def active_slots():
    """Slots whose daemon answers status right now (socket truth)."""
    out = []
    for slot in KNOWN_SLOTS:
        if client_status(slot, timeout=5):
            out.append(slot)
    return out


def can_wake(slot, avail_mb=None):
    """Scheduling-layer wake check (does NOT start anything).

    Returns (ok, reason): ok requires MemAvailable >= 600MB and
    active daemons < MAX_ACTIVE. A refusal is a QUEUE signal, not a
    failure -- the caller retries later.
    """
    avail = mem_available_mb() if avail_mb is None else avail_mb
    if avail < WAKE_MIN_FREE_MB:
        return False, (f"memory: only {avail}MB available, need "
                       f">={WAKE_MIN_FREE_MB}MB to wake another browser")
    active = active_slots()
    cap = max_active(avail)
    if len(active) >= cap:
        return False, (f"at-cap: {len(active)} daemons active "
                       f"(slots {active}), MAX_ACTIVE={cap} at "
                       f"{avail}MB available")
    return True, (f"ok: {avail}MB available, {len(active)} active "
                  f"(slots {active}), MAX_ACTIVE={cap}")


def evict_lru(exclude=()):
    """Stop the least-recently-used warm-idle ON-DEMAND daemon.

    Only slots >= 3 are evictable, only when they hold no generation
    (a busy slot is never evicted) and are warm-idle. LRU = largest
    idle_secs from daemon status. Returns the evicted slot or None.
    Resident slots 1-2 are never evicted.
    """
    candidates = []
    for slot in KNOWN_SLOTS:
        if slot in RESIDENT_SLOTS or slot in exclude:
            continue
        st = client_status(slot, timeout=5)
        if not st:
            continue
        r = st["result"]
        gen = r.get("generation") or {}
        if gen.get("holder"):
            continue  # busy: generation hold active
        candidates.append((r.get("idle_secs", 0), slot))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    _, victim = candidates[0]
    print(f"evict-lru: stopping warm-idle slot {victim} "
          f"(idle {candidates[0][0]}s)")
    if stop(victim):
        return victim
    return None


def wake(slot, idle_timeout_mins=ON_DEMAND_IDLE_MINS):
    """Bring up a cold on-demand slot under the scheduling rules.

    Already running -> True. Otherwise: if can_wake refuses for
    memory, try ONE LRU eviction of a warm-idle on-demand daemon and
    re-check; if still refused, return False with the reason (caller
    queues and retries -- it must NOT mark the job failed).
    """
    if client_status(slot, timeout=5):
        print(f"slot {slot}: daemon already running")
        return True
    ok, reason = can_wake(slot)
    if not ok:
        # can_wake only refuses for memory / at-cap: try one LRU
        # eviction of a warm-idle on-demand daemon, then re-check.
        evicted = evict_lru(exclude=(slot,))
        if evicted is not None:
            time.sleep(1)
            ok, reason = can_wake(slot)
    print(f"wake slot {slot}: {reason}")
    if not ok:
        return False
    return start(slot, idle_timeout_mins=idle_timeout_mins)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    action = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else None
    idle = 0
    if "--idle-timeout-mins" in sys.argv:
        i = sys.argv.index("--idle-timeout-mins")
        idle = int(sys.argv[i + 1])
    if action == "max-active":
        print(f"MAX_ACTIVE={max_active()} (MemAvailable="
              f"{mem_available_mb()}MB, active={active_slots()})")
        return 0
    if action == "can-wake":
        if target is None:
            print("usage: daemon_manager.py can-wake <slot>")
            return 2
        ok, reason = can_wake(int(target))
        print(f"can-wake slot {target}: {'YES' if ok else 'NO'}: {reason}")
        return 0 if ok else 1
    if action == "evict-lru":
        evicted = evict_lru()
        print(f"evict-lru: {'evicted slot ' + str(evicted) if evicted else 'nothing evictable'}")
        return 0 if evicted else 1
    if action == "wake":
        if target is None:
            print("usage: daemon_manager.py wake <slot>")
            return 2
        it = idle or ON_DEMAND_IDLE_MINS
        return 0 if wake(int(target), idle_timeout_mins=it) else 1
    if target is None:
        print(__doc__)
        return 2
    slots = [1, 2, 3] if target == "all" else [int(target)]
    if action == "status" and target == "all":
        # Status covers every slot that has a profile or a pid file,
        # so cold on-demand slots 4-8 show up too.
        slots = [s for s in KNOWN_SLOTS
                 if os.path.isdir(os.path.join(JAPAN, f"profile-jp-{s}"))
                 or os.path.exists(os.path.join(RUN_DIR, f"daemon-jp-{s}.pid"))]
    ok = True
    for slot in slots:
        if action == "start":
            it = idle or (ON_DEMAND_IDLE_MINS if slot >= 3 else 0)
            ok &= start(slot, idle_timeout_mins=it)
        elif action == "stop":
            ok &= stop(slot)
        elif action == "status":
            ok &= status(slot)
        elif action == "restart":
            stop(slot)
            time.sleep(2)
            it = idle or (ON_DEMAND_IDLE_MINS if slot >= 3 else 0)
            ok &= start(slot, idle_timeout_mins=it)
        else:
            print(f"unknown action: {action}")
            return 2
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
