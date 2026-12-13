#!/usr/bin/env python3
"""
E14: Цепочка SOCKS5-вход -> сложная нода. Решающий тест диагноза.
Прямой путь: мы -> нода             (TLS ок, данные рвутся)
Цепочка:     мы -> SOCKS5 -> нода   (рукопожатие вне зоны DPI)
Через цепочку работает -> режет наш участок (DPI/геоблок).
И через цепочку молчит -> ключи/серверы мертвы, нужны новые источники.
"""
import socket, ssl, random, time, json, subprocess, sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, '/home/lin/Scripts/MH-CONTROL')
from core.db_proxy import load_master_db
import requests

XRAY = '/usr/local/bin/xray'
TMP = Path('/tmp/exp14'); TMP.mkdir(exist_ok=True)
GEO = 'http://ip-api.com/json/8.8.8.8'
db = load_master_db()

def is_cdn(ip):
    try: a, b = int(ip.split('.')[0]), int(ip.split('.')[1])
    except Exception: return False
    return ((a==104 and 16<=b<=31) or (a==172 and 64<=b<=71) or (a==188 and b==114)
            or (a==162 and b==159) or (a==141 and b==101) or (a==190 and b==93)
            or (a==173 and b==245) or (a==198 and b==41) or (a==151 and b==101)
            or (a==167 and b==82) or (a==199 and b==232) or (a==146 and b==75))

# ---------- ШАГ 1: рабочие SOCKS5-входы (E8) ----------
socks = []
for s, d in db.items():
    if d.get('type') != 'socks5' or d.get('status') != 'alive':
        continue
    ip = str(d.get('ip') or '')
    if not ip or ':' in ip or not d.get('port'):
        continue
    socks.append((s, d))
random.seed(1)
random.shuffle(socks)
candidates = socks[:80]
print(f"ШАГ 1: ищу рабочие SOCKS5-входы среди {len(candidates)} alive...")

def probe_socks(item):
    s, d = item
    px = {'http': f"socks5h://{d['ip']}:{d['port']}",
          'https': f"socks5h://{d['ip']}:{d['port']}"}
    t0 = time.time()
    try:
        r = requests.get(GEO, proxies=px, timeout=6)
        j = r.json()
        if j.get('status') == 'success':
            return (s, d, j.get('query'), j.get('country'), time.time() - t0)
    except Exception:
        pass
    return None

entries = []
with ThreadPoolExecutor(max_workers=10) as ex:
    for f in as_completed([ex.submit(probe_socks, it) for it in candidates]):
        r = f.result()
        if r:
            entries.append(r)
            print(f"  ✅ вход: {r[0]}  exitIP={r[2]} ({r[3]}) {r[4]:.1f}s")
            if len(entries) >= 3:
                break

if not entries:
    print("\n❌ Рабочих SOCKS5-входов не найдено. Цепочку не построить.")
    print("   Альтернатива: раздать интернет с телефона и повторить exp_09b.")
    sys.exit(0)

entries.sort(key=lambda x: (x[3] == 'Russia', x[4]))  # не-РФ и быстрые — первыми
print(f"Входов найдено: {len(entries)}, основной: {entries[0][0]} ({entries[0][3]})")

# ---------- ШАГ 2: та же выборка (seed=42), TLS-классификация ----------
random.seed(42)
nodes = []
for s, d in db.items():
    if d.get('type') in ('vless', 'trojan', 'vmess') and d.get('status') == 'alive' \
       and d.get('tls') and d.get('server') and d.get('port'):
        nodes.append((s, d))
random.shuffle(nodes)
sample = nodes[:40]

def tls_probe(item):
    s, d = item
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((d['server'], int(d['port'])), timeout=4) as sock:
            try:
                with ctx.wrap_socket(sock, server_hostname=d.get('sni') or d['server']):
                    return s, d, 'TLS_OK'
            except (socket.timeout, TimeoutError):
                return s, d, 'TLS_FREEZE'
            except Exception:
                return s, d, 'TLS_OTHER'
    except Exception:
        return s, d, 'TCP_FAIL'

print(f"\nШАГ 2: TLS-проба {len(sample)} нод (та же выборка)...")
tls_ok, freeze_bare = [], []
with ThreadPoolExecutor(max_workers=12) as ex:
    for f in as_completed([ex.submit(tls_probe, it) for it in sample]):
        s, d, kind = f.result()
        if kind == 'TLS_OK' and d.get('network') != 'xhttp':
            tls_ok.append((s, d, 'TLS_OK'))
        elif kind == 'TLS_FREEZE' and not is_cdn(str(d.get('ip') or d.get('server',''))):
            freeze_bare.append((s, d, 'FREEZE'))

testset = tls_ok[:7] + freeze_bare[:3]
print(f"К тесту через цепочку: {len(tls_ok[:7])} TLS_OK + {len(freeze_bare[:3])} FREEZE")

# ---------- ШАГ 3: цепочка ----------
def make_chain_cfg(slug, d, entry, port=10808):
    t = d['type']; net = d.get('network', 'tcp')
    if net == 'xhttp': return None
    if net == 'raw': net = 'tcp'
    if t == 'vless':
        ob = {"protocol":"vless","tag":"exit","settings":{"vnext":[{"address":d['server'],
              "port":int(d['port']),"users":[{"id":d.get('uuid',''),"encryption":"none",
              "flow":d.get('flow','')}]}]}}
    elif t == 'trojan':
        ob = {"protocol":"trojan","tag":"exit","settings":{"servers":[{"address":d['server'],
              "port":int(d['port']),"password":d.get('password','')}]}}
    else:
        ob = {"protocol":"vmess","tag":"exit","settings":{"vnext":[{"address":d['server'],
              "port":int(d['port']),"users":[{"id":d.get('uuid',''),
              "alterId":int(d.get('alterId',0)),"security":d.get('cipher','auto')}]}]}}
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
        stream["tlsSettings"] = ts
    else:
        stream["security"] = "none"
    if net == 'ws':
        ws = d.get('ws-opts', {})
        stream["wsSettings"] = {"path": ws.get('path','/'), "headers": ws.get('headers',{})}
    elif net == 'grpc':
        stream["grpcSettings"] = {"serviceName": d.get('grpc-opts',{}).get('grpc-service-name','')}
    elif net == 'httpupgrade':
        hu = d.get('httpupgrade-opts', {})
        stream["httpupgradeSettings"] = {"path": hu.get('path','/'), "host": hu.get('host','')}
    ob["streamSettings"] = stream
    ob["proxySettings"] = {"tag": "entry"}   # <-- ЦЕПОЧКА: dial через вход
    es = {"servers": [{"address": entry['ip'], "port": int(entry['port'])}]}
    if entry.get('username'):
        es["servers"][0]["users"] = [{"user": entry['username'], "pass": entry.get('password','')}]
    entry_ob = {"tag":"entry","protocol":"socks","settings":es}
    cfg = {"log":{"loglevel":"info"},
           "inbounds":[{"port":port,"listen":"127.0.0.1","protocol":"socks",
                        "settings":{"udp":False,"auth":"noauth"}}],
           "outbounds":[ob, entry_ob]}
    p = TMP / f"{slug}.json"; p.write_text(json.dumps(cfg, ensure_ascii=False)); return p

def run_chain(slug, d, entry):
    cfg = make_chain_cfg(slug, d, entry)
    if cfg is None: return 'SKIP_XHTTP'
    logp = TMP / f"{slug}.log"
    with open(logp, 'w') as lf:
        proc = subprocess.Popen([XRAY,'-config',str(cfg)], stdout=lf, stderr=subprocess.STDOUT)
    time.sleep(2.5)
    verdict = '?'
    if proc.poll() is not None:
        verdict = 'XRAY_DIED'
    else:
        px = {'http':'socks5h://127.0.0.1:10808','https':'socks5h://127.0.0.1:10808'}
        try:
            r = requests.get(GEO, proxies=px, timeout=12)
            j = r.json()
            if j.get('status') == 'success':
                verdict = f"SUCCESS|{j.get('query')}|{j.get('country')}/{j.get('city')}"
            else:
                verdict = 'GEO_FAIL'
        except Exception as e:
            verdict = type(e).__name__
        proc.terminate()
        try: proc.wait(2)
        except Exception: proc.kill()
    return verdict

print(f"\nШАГ 3: цепочки (вход → нода), до 2 входов на ноду")
print("=" * 74)
successes = []
for s, d, kind in testset:
    try: node_ip = socket.gethostbyname(str(d['server']))
    except Exception: node_ip = str(d['server'])
    print(f"\n[{kind}] {s} — {d['type']} {d['server']}:{d['port']}")
    ok = False
    for ei, (es, ed, eip, ec, edt) in enumerate(entries[:2], 1):
        v = run_chain(s, d, ed)
        if v == 'SKIP_XHTTP':
            print("  ⏭ xhttp"); break
        if v.startswith('SUCCESS'):
            _, exit_ip, loc = v.split('|')
            mark = 'IP ноды ✔' if exit_ip == node_ip else f'IP отличается (нода={node_ip})'
            print(f"  ✅ ЧЕРЕЗ ВХОД #{ei}: exitIP={exit_ip} {mark} — {loc}")
            successes.append((s, d, kind, exit_ip))
            ok = True
            break
        print(f"  ❌ вход#{ei}: {v}")
    if not ok:
        logp = TMP / f"{s}.log"
        if logp.exists():
            tail = logp.read_text().splitlines()[-3:]
            for l in tail: print(f"     {l[:130]}")

# ---------- Итог ----------
print("\n" + "=" * 74)
print(f"📊 ЧЕРЕЗ ЦЕПОЧКУ ОЖИЛО: {len(successes)}/{len(testset)}")
for s, d, kind, ip in successes:
    print(f"  ✅ [{kind}] {s} exitIP={ip}")
if successes:
    print("\nДИАГНОЗ: ноды живы, режет НАШ участок (DPI/геоблок).")
    print("ЛЕЧЕНИЕ: цепочки dialer-proxy в экспортёре. Это путь.")
else:
    print("\nДИАГНОЗ: и через иностранный вход молчат → ключи/серверы мертвы.")
    print("Цепочка не лечит. Нужны источники со свежими конфигами.")
# контроль: вход ещё жив?
r = probe_socks((entries[0][0], entries[0][1]))
print(f"\nКонтроль входа {entries[0][0]}: {'жив ✅' if r else 'УМЕР во время теста ⚠ (результат смазан)'}")
