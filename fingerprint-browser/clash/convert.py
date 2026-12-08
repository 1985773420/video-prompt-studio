#!/usr/bin/env python3
import urllib.parse, sys, json

def parse_name(u):
    frag = u.split('#', 1)[1] if '#' in u else ''
    return urllib.parse.unquote(frag)

def parse_vless(line):
    # vless://uuid@server:port?query#name
    rest = line[len('vless://'):]
    main, _, frag = rest.partition('#')
    name = urllib.parse.unquote(frag)
    userinfo, _, hostport_query = main.partition('@')
    uuid = userinfo
    hostport, _, query = hostport_query.partition('?')
    server, _, port = hostport.rpartition(':')
    q = urllib.parse.parse_qs(query)
    def g(k, d=''):
        return q.get(k, [d])[0]
    p = {
        'name': name,
        'type': 'vless',
        'server': server,
        'port': int(port),
        'uuid': uuid,
        'network': g('type', 'tcp'),
        'tls': True,
    }
    if g('flow'):
        p['flow'] = g('flow')
    fp = g('fp')
    if fp:
        p['fingerprint'] = fp
    sni = g('sni')
    if sni:
        p['servername'] = sni
    sec = g('security')
    if sec == 'reality':
        p['reality-opts'] = {}
        if g('pbk'):
            p['reality-opts']['public-key'] = g('pbk')
        if g('sid'):
            p['reality-opts']['short-id'] = g('sid')
    if p['network'] == 'ws':
        p['ws-opts'] = {'path': urllib.parse.unquote(g('path', '/'))}
        host = g('host')
        if host:
            p['ws-opts']['headers'] = {'Host': host}
    return p

def parse_hy2(line):
    rest = line[len('hysteria2://'):]
    main, _, frag = rest.partition('#')
    name = urllib.parse.unquote(frag)
    userinfo, _, hostport_query = main.partition('@')
    password = userinfo
    hostport, _, query = hostport_query.partition('?')
    # strip trailing / in hostport
    hostport = hostport.rstrip('/')
    server, _, port = hostport.rpartition(':')
    q = urllib.parse.parse_qs(query)
    def g(k, d=''):
        return q.get(k, [d])[0]
    p = {
        'name': name,
        'type': 'hysteria2',
        'server': server,
        'port': int(port),
        'password': password,
    }
    if g('sni'):
        p['sni'] = g('sni')
    if g('pinSHA256'):
        p['pin-sha256'] = g('pinSHA256')
    if g('insecure') == 'false':
        p['skip-cert-verify'] = False
    return p

def yaml_str(s):
    # minimal yaml quoting
    s = str(s)
    if any(c in s for c in ':#{}[]&*!|>\'"%@`') or s.strip() != s or not s:
        return json.dumps(s, ensure_ascii=False)
    return s

def dump_proxy(p, out):
    out.append(f"  - name: {yaml_str(p['name'])}")
    out.append(f"    type: {p['type']}")
    out.append(f"    server: {yaml_str(p['server'])}")
    out.append(f"    port: {p['port']}")
    if p['type'] == 'vless':
        out.append(f"    uuid: {yaml_str(p['uuid'])}")
        out.append(f"    network: {p['network']}")
        out.append(f"    tls: true")
        if 'servername' in p:
            out.append(f"    servername: {yaml_str(p['servername'])}")
        if 'fingerprint' in p:
            out.append(f"    client-fingerprint: {yaml_str(p['fingerprint'])}")
        if 'flow' in p:
            out.append(f"    flow: {yaml_str(p['flow'])}")
        if 'reality-opts' in p:
            out.append(f"    reality-opts:")
            for k, v in p['reality-opts'].items():
                out.append(f"      {k}: {yaml_str(v)}")
        if 'ws-opts' in p:
            out.append(f"    ws-opts:")
            out.append(f"      path: {yaml_str(p['ws-opts']['path'])}")
            if 'headers' in p['ws-opts']:
                out.append(f"      headers:")
                for k, v in p['ws-opts']['headers'].items():
                    out.append(f"        {k}: {yaml_str(v)}")
    else:
        out.append(f"    password: {yaml_str(p['password'])}")
        if 'sni' in p:
            out.append(f"    sni: {yaml_str(p['sni'])}")
        if 'pin-sha256' in p:
            out.append(f"    pin-sha256: {yaml_str(p['pin-sha256'])}")
        out.append(f"    skip-cert-verify: false")

import os
lines = [l.strip() for l in open(sys.argv[1], encoding='utf-8') if l.strip()]
proxies = []
# Egress HTTP proxy (CONNECT) - read from env, never print the password
_eg = urllib.parse.urlparse(os.environ.get("HTTPS_PROXY", ""))
EGRESS = None
if _eg.hostname:
    EGRESS = {
        'name': 'egress',
        'type': 'http',
        'server': _eg.hostname,
        'port': _eg.port or 3128,
        'username': _eg.username or '',
        'password': _eg.password or '',
    }
for line in lines:
    try:
        if line.startswith('vless://'):
            proxies.append(parse_vless(line))
        elif line.startswith('hysteria2://'):
            proxies.append(parse_hy2(line))
    except Exception as e:
        print(f"SKIP {line[:80]}: {e}", file=sys.stderr)

names = [p['name'] for p in proxies]
out = []
out.append("mixed-port: 18090")
out.append("external-controller: 127.0.0.1:19090")
out.append("allow-lan: false")
out.append("mode: rule")
out.append("log-level: warning")
out.append("proxies:")
if EGRESS:
    out.append(f"  - name: {yaml_str(EGRESS['name'])}")
    out.append(f"    type: http")
    out.append(f"    server: {yaml_str(EGRESS['server'])}")
    out.append(f"    port: {EGRESS['port']}")
    out.append(f"    username: {yaml_str(EGRESS['username'])}")
    out.append(f"    password: {yaml_str(EGRESS['password'])}")
for p in proxies:
    dump_proxy(p, out)
    if EGRESS:
        out.append(f"    dialer-proxy: egress")
out.append("proxy-groups:")
out.append("  - name: all-nodes")
out.append("    type: url-test")
out.append("    url: http://www.gstatic.com/generate_204")
out.append("    interval: 300")
out.append("    tolerance: 50")
out.append("    proxies:")
for n in names:
    out.append(f"      - {yaml_str(n)}")
out.append("rules:")
out.append("  - MATCH,all-nodes")
open(sys.argv[2], 'w', encoding='utf-8').write("\n".join(out) + "\n")
print(f"wrote {len(proxies)} proxies to {sys.argv[2]}")
for n in names:
    print(n)
