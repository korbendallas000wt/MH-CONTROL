#!/usr/bin/env python3
"""E9b: TLS-живые ноды → xray debug. Классификация: где рвётся — auth или транспорт."""
import socket, ssl, random, time, json, subprocess, re, sys
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, '/home/lin/Scripts/MH-CONTROL')
from core.db_proxy import load_master_db
import requests

XRAY = '/usr/local/bin/xray'
TMP = Path('/tmp/exp09b'); TMP.mkdir(exist_ok=True)

def is_cdn(ip):
    try: a, b = int(ip.split('.')[0]), int(ip.split('.')[1])
    except Exception: return False
    return ((a==104 and 16<=b<=31) or (a==172 and 64<=b<=71) or (a==188 and b==114)
            or (a==162 and b==159) or (a==141 and b==101) or (a==190 and b==93)
            or (a==173 and b==245) or (a==198 and b==41) or (a==151 and b==101)
            or (a==167 and b==82) or (a==199 and b==232) or (a==146 and b==75))

random.seed(42)
db = load_master_db()
nodes = [(s,d) for s,d in db.items()
         if d.get('type') in ('vless','trojan','vmess') and d.get('status')=='alive'
         and d.get('tls') and d.get('server') and d.get('port')]
random.shuffle(nodes)
sample = nodes[:40]

def tls_probe(item):
    s, d = item
    server, port = d['server'], int(d['port'])
    sni = d.get('sni') or server
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((server, port), timeout=4) as sock:
            try:
                with ctx.wrap_socket(sock, server_hostname=sni) as ss:
                    return s, d, 'TLS_OK', ss.cipher()[0]
            except ssl.SSLError as e:
                kind = 'TLS_ALERT' if 'alert' in str(e).lower() else 'TLS_ERR'
                return s, d, kind, str(e)[:70]
            except (ConnectionResetError, BrokenPipeError) as e:
                return s, d, 'TLS_RESET', type(e).__name__
            except (socket.timeout, TimeoutError):
                return s, d, 'TLS_FREEZE', 'timeout после ClientHello'
            except Exception as e:
                return s, d, 'TLS_OTHER', f'{type(e).__name__}: {str(e)[:50]}'
    except Exception as e:
        return s, d, 'TCP_FAIL', str(e)[:50]

print(f"TLS-проба: {len(sample)} нод (та же выборка, seed=42)")
results = []
with ThreadPoolExecutor(max_workers=12) as ex:
    for f in as_completed([ex.submit(tls_probe, it) for it in sample]):
        results.append(f.result())

stats = {'CDN': Counter(), 'BARE': Counter()}
tls_alive = []
for s, d, kind, info in results:
    g = 'CDN' if is_cdn(str(d.get('ip', d.get('server','')))) else 'BARE'
    stats[g][kind] += 1
    if kind == 'TLS_OK':
        tls_alive.append((s, d, g))

print("\n=== Классификация TLS-ошибок ===")
for g, cnt in stats.items():
    print(f"{g}: " + " | ".join(f"{k}={v}" for k, v in cnt.most_common()))
print("\nЧтение: TLS_ALERT=сервер ответил отказом (живой TLS, режет протокол/ключи)")
print("        TLS_RESET/TLS_FREEZE=молчаливый срез (почерк DPI или обманка)")

def make_cfg(slug, d, port=10808):
    t = d['type']; net = d.get('network','tcp')
    if net == 'xhttp': return None
    if net == 'raw': net = 'tcp'
    if t == 'vless':
        ob = {"protocol":"vless","settings":{"vnext":[{"address":d['server'],"port":int(d['port']),
              "users":[{"id":d.get('uuid',''),"encryption":"none","flow":d.get('flow','')}]}]}}
    elif t == 'trojan':
        ob = {"protocol":"trojan","settings":{"servers":[{"address":d['server'],"port":int(d['port']),
              "password":d.get('password','')}]}}
    else:
        ob = {"protocol":"vmess","settings":{"vnext":[{"address":d['server'],"port":int(d['port']),
              "users":[{"id":d.get('uuid',''),"alterId":int(d.get('alterId',0)),"security":d.get('cipher','auto')}]}]}}
    stream = {"network": net}
    reality = d.get('reality-opts') or {}
    if reality.get('public-key'):
        stream["security"] = "reality"
        stream["realitySettings"] = {"serverName": d.get('sni') or d['server'],
            "fingerprint": d.get('client-fingerprint') or "chrome",
            "publicKey": reality['public-key'], "shortId": reality.get('short-id','')}
    elif d.get('tls'):
        stream["security"] = "tls"
        ts = {"serverName": d.get('sni') or d['server']}
        if d.get('alpn'): ts["alpn"] = d['alpn']
        stream["tlsSettings"] = ts  # allowInsecure удалён в xray 26 — не пишем
    else:
        stream["security"] = "none"
    if net == 'ws':
        ws = d.get('ws-opts', {})
        stream["wsSettings"] = {"path": ws.get('path','/'), "headers": ws.get('headers', {})}
    elif net == 'grpc':
        stream["grpcSettings"] = {"serviceName": d.get('grpc-opts',{}).get('grpc-service-name','')}
    elif net == 'httpupgrade':
        hu = d.get('httpupgrade-opts', {})
        stream["httpupgradeSettings"] = {"path": hu.get('path','/'), "host": hu.get('host','')}
    ob["streamSettings"] = stream
    cfg = {"log":{"loglevel":"debug"},
           "inbounds":[{"port":port,"listen":"127.0.0.1","protocol":"socks","settings":{"udp":False,"auth":"noauth"}}],
           "outbounds":[ob]}
    p = TMP / f"{slug}.json"; p.write_text(json.dumps(cfg, ensure_ascii=False)); return p

print(f"\n=== XRAY DEBUG на TLS-живых: {len(tls_alive)} нод ===")
tls_alive.sort(key=lambda x: x[2])  # BARE первыми
verdicts = []
for s, d, g in tls_alive[:10]:
    reality = 'REALITY' if (d.get('reality-opts') or {}).get('public-key') else 'plainTLS'
    print(f"\n[{g}/{reality}] {s} — {d['type']} {d['server']}:{d['port']} sni={d.get('sni','')}")
    cfg = make_cfg(s, d)
    if not cfg:
        print("  ⏭ xhttp — пропуск"); continue
    logp = TMP / f"{s}.log"
    with open(logp, 'w') as lf:
        proc = subprocess.Popen([XRAY, '-config', str(cfg)], stdout=lf, stderr=subprocess.STDOUT)
    time.sleep(2.5)
    verdict = '?'
    if proc.poll() is not None:
        verdict = 'XRAY_DIED'
    else:
        px = {'http':'socks5h://127.0.0.1:10808','https':'socks5h://127.0.0.1:10808'}
        try:
            r = requests.get('http://ip-api.com/json/8.8.8.8', proxies=px, timeout=8)
            j = r.json()
            verdict = (f"✅ SUCCESS {j.get('country')}/{j.get('city')} exitIP={j.get('query')}"
                       if j.get('status')=='success' else f"HTTP_{r.status_code}")
        except Exception as e:
            verdict = type(e).__name__
        proc.terminate()
        try: proc.wait(2)
        except Exception: proc.kill()
    print(f"  Вердикт: {verdict}")
    verdicts.append((s, verdict))
    lines = logp.read_text().splitlines()
    interesting = [l for l in lines if re.search(
        r'rejected|invalid|fail|error|reset|EOF|refused|timeout|REALITY|handshake', l, re.I)]
    tail = interesting[-8:] if interesting else lines[-4:]
    for l in tail:
        print(f"    {l[:150]}")

print("\n=== ИТОГ ===")
for s, v in verdicts:
    print(f"  {s[:50]:50s} {v}")
