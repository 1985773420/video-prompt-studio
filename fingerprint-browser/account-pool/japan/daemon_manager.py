#!/usr/bin/env python3
"""Daemon manager (Phase 2): start / stop / status / restart slot daemons.

Memory guard (hard): a daemon is only started when the host reports at
least MIN_FREE_MB available, otherwise it refuses with a clear error
instead of dragging the host down. Resident slots are 1 and 2; slot 3 is
on-demand (started with an idle timeout, never auto-restarted by the
watchdog).

Usage: daemon_manager.py start|stop|status|restart <slot|all> [--idle-timeout-mins N]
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


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    action, target = sys.argv[1], sys.argv[2]
    idle = 0
    if "--idle-timeout-mins" in sys.argv:
        i = sys.argv.index("--idle-timeout-mins")
        idle = int(sys.argv[i + 1])
    slots = [1, 2, 3] if target == "all" else [int(target)]
    ok = True
    for slot in slots:
        if action == "start":
            it = idle or (30 if slot == 3 else 0)
            ok &= start(slot, idle_timeout_mins=it)
        elif action == "stop":
            ok &= stop(slot)
        elif action == "status":
            ok &= status(slot)
        elif action == "restart":
            stop(slot)
            time.sleep(2)
            it = idle or (30 if slot == 3 else 0)
            ok &= start(slot, idle_timeout_mins=it)
        else:
            print(f"unknown action: {action}")
            return 2
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
