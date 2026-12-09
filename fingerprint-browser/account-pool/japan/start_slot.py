#!/usr/bin/env python3
# DEPRECATED 2026-12-09: superseded by the per-slot fresh-token dial
# scripts dial_slot1_vg07.py / dial_slot2_vg37.py / dial_slot3_vg41.py.
# This version also checks the exit IP via ifconfig.me with an exact-IP
# match, which is known-bad (exit IPs rotate inside the provider pool;
# ifconfig.me returns empty through a working proxy). Do NOT run.
import json, subprocess, time, os, sys, urllib.parse
import os
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
BASE=_FB + ""
pool=json.load(open(f"{BASE}/account-pool/japan/pool.json"))
nodes=json.load(open(f"{BASE}/singbox/nodes.json"))
slot=int(sys.argv[1])
p=[x for x in pool if x["slot"]==slot][0]
node=[n for n in nodes if n["tag"]==p["node_name"]][0]
eg=urllib.parse.urlparse(os.environ.get("HTTPS_PROXY",""))
egress={"type":"http","tag":"egress","server":eg.hostname,"server_port":eg.port or 3128,"username":eg.username,"password":eg.password} if eg.hostname else None
node=dict(node)
if egress: node["detour"]="egress"
port=p["singbox_port"]
cfg={"log":{"level":"warning"},"inbounds":[{"type":"mixed","tag":"mixed-in","listen":"127.0.0.1","listen_port":port}],"outbounds":([egress] if egress else []) + [node, {"type":"direct","tag":"direct"}],"route":{"final":node["tag"]}}
cfg_path=f"{BASE}/account-pool/japan/slot{slot}.json"
json.dump(cfg, open(cfg_path,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
# kill old sing-box on this port if any
subprocess.run(["pkill","-f",f"slot{slot}.json"], capture_output=True)
time.sleep(1)
proc=subprocess.Popen([f"{BASE}/singbox/sing-box","run","-c",cfg_path], stdout=open(f"{BASE}/account-pool/japan/slot{slot}.log","w"), stderr=subprocess.STDOUT, start_new_session=True)
time.sleep(3)
# test exit IP via mixed port
r=subprocess.run(["curl","-s","--max-time","15","-x",f"http://127.0.0.1:{port}",f"https://ifconfig.me/ip"], capture_output=True, text=True, timeout=20)
print(f"slot {slot} account={p['account']} node={p['node_name']} port={port} pid={proc.pid} exit_ip={r.stdout.strip()} expected={p['exit_ip']} match={r.stdout.strip()==p['exit_ip']}")
print(f"config={cfg_path} log={BASE}/account-pool/japan/slot{slot}.log")
