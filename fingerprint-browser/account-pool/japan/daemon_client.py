#!/usr/bin/env python3
"""Short-lived client for a slot daemon (Phase 2).

Sends ONE JSON command to the daemon's Unix socket and prints the JSON
response. No browser is started here; no code is written to disk (the code
argument travels stdin -> socket -> daemon page only).

Usage:
  daemon_client.py <slot> <cmd> [json-args] [--timeout SECS]
  daemon_client.py 1 status
  daemon_client.py 3 send_code '{"email": "you@example.com"}'
  daemon_client.py 3 enter_code '{"code": "123456"}'   # code never logged
Exit code: 0 on ok=true, 2 otherwise.
"""
import json, os, socket, sys

_STUDIO_HOME = os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio"))
RUN_DIR = os.path.join(_STUDIO_HOME, "fingerprint-browser/account-pool/japan/run")


def main():
    args = sys.argv[1:]
    timeout = 200
    if "--timeout" in args:
        i = args.index("--timeout")
        timeout = int(args[i + 1])
        del args[i:i + 2]
    if len(args) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    slot, cmd = int(args[0]), args[1]
    cmd_args = json.loads(args[2]) if len(args) > 2 else {}
    sock_path = os.path.join(RUN_DIR, f"daemon-jp-{slot}.sock")
    req = {"id": f"cli-{os.getpid()}", "cmd": cmd, "args": cmd_args}
    # Never print a code to stdout/stderr.
    safe = {k: ("<code>" if k == "code" else v) for k, v in cmd_args.items()}
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect(sock_path)
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
        resp = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"client failed: {e} (cmd={cmd} args={safe})"},
                         ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(resp, ensure_ascii=False, indent=2))
    return 0 if resp.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
