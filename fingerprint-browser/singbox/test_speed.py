#!/usr/bin/env python3
import json, subprocess, time, os, sys, urllib.request, signal
import os
import os
_FB = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "fingerprint-browser")
_JOB3 = os.path.join(os.environ.get("VIDEO_PROMPT_STUDIO_HOME", os.path.expanduser("~/video-prompt-studio")), "video-jobs", "job-3")
SB=_FB + "/singbox/sing-box"
BASE=_FB + "/singbox"
nodes=json.load(open(f"{BASE}/nodes.json",encoding="utf-8"))
# Egress proxy auth rotates per session - always read fresh from env
import urllib.parse as _up
_eg=_up.urlparse(os.environ.get("HTTPS_PROXY",""))
EGRESS = {"type":"http","tag":"egress","server":_eg.hostname,"server_port":_eg.port or 3128,"username":_eg.username,"password":_eg.password} if _eg.hostname else None
print(f"egress proxy: {'yes' if EGRESS else 'no (direct dial)'}", flush=True)

def make_config(node, port):
    node = dict(node)
    if EGRESS:
        node["detour"] = "egress"
    cfg={
        "log":{"level":"warning"},
        "inbounds":[{"type":"mixed","tag":"mixed-in","listen":"127.0.0.1","listen_port":port}],
        "outbounds":([EGRESS] if EGRESS else []) + [node, {"type":"direct","tag":"direct"}],
        "route":{"rules":[{"outbound":"direct","domain_suffix":["localhost"]}],"final":node["tag"]}
    }
    path=f"{BASE}/run_config.json"
    json.dump(cfg, open(path,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
    return path

def curl_via(port, url, timeout=15):
    env=dict(os.environ)
    # ensure curl does NOT use host egress proxy for the mixed inbound test; use -x explicitly and --noproxy
    cmd=["curl","-s","--max-time",str(timeout),"-x",f"http://127.0.0.1:{port}","-o","/dev/null","-w","%{http_code} %{time_total}",url]
    try:
        r=subprocess.run(cmd, capture_output=True, text=True, timeout=timeout+5)
        return r.stdout.strip(), r.stderr.strip()[:200]
    except Exception as e:
        return "", str(e)

results=[]
port=18191
for i, node in enumerate(nodes):
    name=node["tag"]
    cfg=make_config(node, port)
    # validate
    v=subprocess.run([SB,"check","-c",cfg], capture_output=True, text=True)
    if v.returncode!=0:
        print(f"FAIL config {name}: {v.stderr[:300]}", flush=True)
        results.append({"name":name,"type":node["type"],"delay_ms":None,"error":"config: "+v.stderr[:200]})
        continue
    proc=subprocess.Popen([SB,"run","-c",cfg], stdout=subprocess.DEVNULL, stderr=open(f"{BASE}/run.log","w"))
    time.sleep(1.5)
    # test generate_204 via node, and ifconfig for exit IP
    out, err = curl_via(port, "http://www.gstatic.com/generate_204", timeout=12)
    delay=None
    exit_ip=""
    if out.startswith("204"):
        try: delay=float(out.split()[1])*1000
        except Exception: pass
    # exit ip test (only if delay worked, to save time)
    if delay is not None:
        out2,_=curl_via(port, "https://ifconfig.me/ip", timeout=12)
        # curl -o /dev/null discards body, so use a separate call with body
        cmd=["curl","-s","--max-time","12","-x",f"http://127.0.0.1:{port}","https://ifconfig.me/ip"]
        try:
            r=subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            exit_ip=r.stdout.strip()[:64]
        except Exception as e:
            exit_ip=str(e)[:64]
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
    print(f"{int(delay) if delay else 'FAIL'} ms  {name}  exit={exit_ip}  {out} {err}", flush=True)
    results.append({"name":name,"type":node["type"],"delay_ms":int(delay) if delay else None,"exit_ip":exit_ip,"raw":out})
    time.sleep(0.3)

json.dump(results, open(f"{BASE}/speed_results.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
ok=[r for r in results if r["delay_ms"] is not None]
print(f"\nOK {len(ok)}/{len(results)}")
for r in sorted(ok, key=lambda x: x["delay_ms"]):
    print(r["delay_ms"], r["name"], r.get("exit_ip",""))
