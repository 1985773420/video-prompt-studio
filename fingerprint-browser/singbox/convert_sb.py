#!/usr/bin/env python3
import urllib.parse, json, os, sys
def parse_name(u):
    return urllib.parse.unquote(u.split('#',1)[1]) if '#' in u else ''
def parse_vless(line):
    rest=line[len('vless://'):]
    main,_,frag=rest.partition('#')
    name=urllib.parse.unquote(frag)
    uuid,_,hq=main.partition('@')
    hp,_,q=hq.partition('?')
    server,_,port=hp.rpartition(':')
    qq=urllib.parse.parse_qs(q)
    g=lambda k,d='': qq.get(k,[d])[0]
    o={"type":"vless","tag":name,"server":server,"server_port":int(port),"uuid":uuid,"tls":{"enabled":True,"server_name":g('sni') or server,"utls":{"enabled":True,"fingerprint":g('fp','chrome')}}}
    if g('flow'): o['flow']=g('flow')
    if g('security')=='reality':
        o['tls']['reality']={"enabled":True,"public_key":g('pbk'),"short_id":g('sid')}
    if g('type')=='ws':
        o['transport']={"type":"ws","path":urllib.parse.unquote(g('path','/')),"headers":{"Host":g('host')} if g('host') else {}}
    return o
def parse_hy2(line):
    rest=line[len('hysteria2://'):]
    main,_,frag=rest.partition('#')
    name=urllib.parse.unquote(frag)
    pw,_,hq=main.partition('@')
    hp,_,q=hq.partition('?')
    hp=hp.rstrip('/')
    server,_,port=hp.rpartition(':')
    qq=urllib.parse.parse_qs(q)
    g=lambda k,d='': qq.get(k,[d])[0]
    o={"type":"hysteria2","tag":name,"server":server,"server_port":int(port),"password":pw,"tls":{"enabled":True,"server_name":g('sni') or server}}
    return o

lines=[l.strip() for l in open(sys.argv[1],encoding='utf-8') if l.strip()]
nodes=[]
for line in lines:
    if line.startswith('vless://'): nodes.append(parse_vless(line))
    elif line.startswith('hysteria2://'): nodes.append(parse_hy2(line))
# egress proxy from env
eg=urllib.parse.urlparse(os.environ.get("HTTPS_PROXY",""))
if eg.hostname:
    egress={"type":"http","tag":"egress","server":eg.hostname,"server_port":eg.port or 3128,"username":eg.username,"password":eg.password}
    for n in nodes:
        n['detour']="egress"
    json.dump(egress, open(sys.argv[3],'w',encoding='utf-8'), ensure_ascii=False, indent=2)
json.dump(nodes, open(sys.argv[2],'w',encoding='utf-8'), ensure_ascii=False, indent=2)
print(f"{len(nodes)} nodes")
