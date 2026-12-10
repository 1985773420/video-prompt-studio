#!/usr/bin/env python3
"""Fresh dial for slot 5 / future account 5 via 🇯🇵日本高速05|BGP|CUCM vless node.

TEMPLATE — fill in YOUR OWN node's parameters below (server / uuid /
reality key). This file ships with placeholders only; the real dial
script is local-only and must never be committed. Reads the CURRENT session
HTTPS_PROXY env for the egress token, generates a fresh sing-box config
for this run only, starts sing-box, verifies exit IP (country is
recorded as-is; exits rotate inside the provider pool, so a non-JP exit
is a WARNING, not a dial failure -- only a missing exit IP fails).
"""
import json, subprocess, time, os, sys, urllib.parse

BASE = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
JAPAN = os.path.join(BASE, "account-pool/japan")
PORT = 18205
CFG_PATH = os.path.join(JAPAN, "slot5-login-20261209.json")
LOG_PATH = os.path.join(JAPAN, "slot5-login-20261209.log")

eg = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
if not eg.hostname or not eg.password:
    print("FATAL: no usable HTTPS_PROXY env in this session (no egress token)")
    sys.exit(3)
egress = {"type": "http", "tag": "egress", "server": eg.hostname,
          "server_port": eg.port or 3128, "username": eg.username,
          "password": eg.password}
node = json.loads('{"type": "vless", "tag": "🇯🇵日本高速05|BGP|CUCM", "server": "YOUR_NODE_SERVER", "server_port": 443, "uuid": "YOUR_NODE_UUID", "tls": {"enabled": true, "server_name": "YOUR_TLS_SERVER_NAME", "utls": {"enabled": true, "fingerprint": "safari"}, "reality": {"enabled": true, "public_key": "YOUR_REALITY_PUBLIC_KEY", "short_id": "YOUR_REALITY_SHORT_ID"}}, "flow": "xtls-rprx-vision", "detour": "egress"}')
cfg = {"log": {"level": "warning"},
       "inbounds": [{"type": "mixed", "tag": "mixed-in", "listen": "127.0.0.1",
                     "listen_port": PORT}],
       "outbounds": [egress, node, {"type": "direct", "tag": "direct"}],
       "route": {"final": node["tag"]}}
json.dump(cfg, open(CFG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

subprocess.run(["pkill", "-f", "slot5-login-20261209.json"], capture_output=True)
time.sleep(1)
logf = open(LOG_PATH, "w")
proc = subprocess.Popen([f"{BASE}/singbox/sing-box", "run", "-c", CFG_PATH],
                        stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
time.sleep(3)

def curl_via_proxy(url, timeout=20):
    r = subprocess.run(["curl", "-s", "--max-time", str(timeout), "-x",
                        f"http://127.0.0.1:{PORT}", url],
                       capture_output=True, text=True, timeout=timeout + 5)
    return r.stdout.strip()

exit_ip, cc = "", None
for attempt in range(2):
    info = curl_via_proxy("http://ip-api.com/json/?fields=status,query,countryCode,country")
    try:
        d = json.loads(info)
        if d.get("status") == "success" and d.get("query"):
            exit_ip, cc = d["query"], d.get("countryCode")
            break
    except Exception:
        pass
    print(f"dial attempt {attempt+1}: empty exit IP, retrying", flush=True)
    time.sleep(2)

print(f"sing-box pid={proc.pid} exit_ip={exit_ip or '(EMPTY)'} country={cc}")
if not exit_ip:
    print("DIAL FAILED: exit IP empty. Likely cause: host egress proxy token "
          "rotated with the session and the stored sing-box config is stale; "
          "a fresh token/config is needed. This is NOT evidence the "
          "subscription nodes failed collectively.")
    sys.exit(2)
print(f"country={cc} expected=JP (rotation is normal; only a missing exit IP fails the dial)")
print(f"RESULT exit_ip={exit_ip} country={cc} pid={proc.pid}")
pool_path = os.path.join(JAPAN, "pool.json")
pool = json.load(open(pool_path))
for s in pool:
    if s.get("slot") == 5:
        s["exit_ip"] = exit_ip
json.dump(pool, open(pool_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("pool.json updated with this run's exit IP (last-seen)")
