#!/usr/bin/env python3
"""
E15: Цепочка через Mihomo dialer-proxy (боевой механизм).
E14 не состоялся: xray 26 не принял цепочечный конфиг (XRAY_DIED на загрузке).
Фикс GEO: /json/ без IP возвращает IP самого запрашивающего = exit-IP.
Фикс SNI: пишем servername (каноническое поле Mihomo), не только sni.
"""
import socket, ssl, random, time, sys, yaml
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote
sys.path.insert(0, '/home/lin/Scripts/MH-CONTROL')
from core.db_proxy import load_master_db
import requests

API = 'http://127.0.0.1:9090'
PROV = Path.home() / '.config/mihomo/providers/non-RU-socks5.yaml'
SELF_GEO = 'http://ip-api.com/json/'

# --- 0. Полная ошибка xray из E14 ---
logs = sorted(Path('/tmp/exp14').glob('*.log'))
if logs:
    print("=== E14: полная ошибка xray (сохранённый лог) ===")
    print(logs[0].read_text()[-1200:])
    print("=" * 70)

db = load_master_db()

def socks_px(d):
    return {'http': f"socks5h://{d['ip']}:{d['port']}",
            'https': f"socks5h://{d['ip']}:{d['port']}"}

def probe_entry(s, d):
    try:
        j = requests.get(SELF_GEO, proxies=socks_px(d), timeout=8).json()
        if j.get('status') == 'success':
            return (s, d, j.get('query'), j.get('country'))
    except Exception:
        pass
    return None

# --- 1. Входы ---
print("\nШАГ 1: SOCKS5-входы (реальный exit-IP)")
entries = []
for s in ('43_156_199_142_1080', '223_254_131_51_10802'):
    d = db.get(s)
    if d:
        r = probe_entry(s, d)
        if r: entries.append(r)
if not entries:
    pool = [(s, d) for s, d in db.items()
            if d.get('type') == 'socks5' and d.get('status') == 'alive'
            and d.get('ip') and ':' not in str(d['ip']) and d.get('port')]
    random.seed(1); random.shuffle(pool)
    with ThreadPoolExecutor(max_workers=10) as ex:
        for f in as_completed([ex.submit(probe_entry, s, d) for s, d in pool[:60]]):
            r = f.result()
            if r:
                entries.append(r)
                if len(entries) >= 2: break
for s, d, ip, c in entries:
    print(f"  ✅ {s}: exitIP={ip} ({c})")
if not entries:
    print("❌ рабочих входов нет — цепочку не построить"); sys.exit(0)

# --- 2. Та же выборка seed=42 ---
def is_cdn(ip):
    try: a, b = int(ip.split('.')[0]), int(ip.split('.')[1])
    except Exception: return False
    return ((a==104 and 16<=b<=31) or (a==172 and 64<=b<=71) or (a==188 and b==114)
            or (a==162 and b==159) or (a==141 and b==101) or (a==190 and b==93)
            or (a==173 and b==245) or (a==198 and b==41) or (a==151 and b==101)
            or (a==167 and b==82) or (a==199 and b==232) or (a==146 and b==75))

random.seed(42)
nodes = [(s, d) for s, d in db.items()
         if d.get('type') in ('vless','trojan','vmess') and d.get('status')=='alive'
         and d.get('tls') and d.get('server') and d.get('port')]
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
                return s, d, 'FREEZE'
            except Exception:
                return s, d, 'OTHER'
    except Exception:
        return s, d, 'TCP_FAIL'

print(f"\nШАГ 2: TLS-проба {len(sample)} нод (seed=42)")
tls_ok, freeze = [], []
with ThreadPoolExecutor(max_workers=12) as ex:
    for f in as_completed([ex.submit(tls_probe, it) for it in sample]):
        s, d, kind = f.result()
        if d.get('network') == 'xhttp': continue
        if kind == 'TLS_OK': tls_ok.append((s, d, 'TLS_OK'))
        elif kind == 'FREEZE' and not is_cdn(str(d.get('ip') or d['server'])):
            freeze.append((s, d, 'FREEZE'))
testset = tls_ok[:7] + freeze[:3]
print(f"  TLS_OK: {len(tls_ok)}, FREEZE(BARE): {len(freeze)} → к тесту {len(testset)}")

# --- 3. Провайдер: входы + direct/CHAIN ---
KEEP = ('type','server','port','uuid','password','cipher','alterId','network','tls',
        'sni','skip-cert-verify','udp','flow','ws-opts','grpc-opts','reality-opts',
        'alpn','client-fingerprint','httpupgrade-opts','obfs','obfs-host','obfs-path')
proxies = []
for i, (s, d, ip, c) in enumerate(entries, 1):
    e = {'name': f'ENTRY-{i}', 'type': 'socks5', 'server': d['ip'],
         'port': int(d['port']), 'udp': True}
    if d.get('username'):
        e['username'] = d['username']; e['password'] = d.get('password', '')
    proxies.append(e)
for s, d, kind in testset:
    base = {k: v for k, v in d.items() if k in KEEP}
    if d.get('sni'): base['servername'] = d['sni']
    if (d.get('reality-opts') or {}).get('public-key'):
        base.setdefault('client-fingerprint', 'chrome')
    proxies.append(dict(base, name=s))
    proxies.append(dict(base, name=s + '-CHAIN', **{'dialer-proxy': 'ENTRY-1'}))
PROV.write_text(yaml.dump({'proxies': proxies}, allow_unicode=True, sort_keys=False))
print(f"\nШАГ 3: провайдер: {len(entries)} вход(а) + {len(testset)}×2 нод → {PROV.name}")

# --- 4. Перезагрузка ---
requests.put(f'{API}/providers/proxies/non-RU-socks5', timeout=5, proxies=None)
time.sleep(2)
names = set(requests.get(f'{API}/proxies', timeout=5, proxies=None).json().get('proxies', {}))
if 'ENTRY-1' not in names:
    requests.put(f'{API}/configs', json={'path': '', 'payload': ''}, timeout=5, proxies=None)
    time.sleep(2)
    names = set(requests.get(f'{API}/proxies', timeout=5, proxies=None).json().get('proxies', {}))
chain_names = [n for n in names if n.endswith('-CHAIN')]
print(f"ШАГ 4: ENTRY-1: {'да' if 'ENTRY-1' in names else 'НЕТ'}, CHAIN-нод: {len(chain_names)}")
if 'ENTRY-1' not in names or not chain_names:
    print("❌ провайдер не подхватился — стоп"); sys.exit(1)

# --- 5. Delay: direct vs chain ---
def delay(name, url, tms):
    try:
        r = requests.get(f'{API}/proxies/{quote(name, safe="")}/delay',
                         params={'url': url, 'timeout': tms},
                         timeout=tms/1000 + 3, proxies=None)
        if r.status_code == 200:
            return r.json().get('delay', 0)
    except Exception:
        pass
    return 0

print("\nШАГ 5: delay-тест")
for i in range(1, len(entries)+1):
    print(f"  вход ENTRY-{i}: {delay(f'ENTRY-{i}', 'http://cp.cloudflare.com/generate_204', 5000)} ms")

jobs = []
for s, d, kind in testset:
    jobs.append((s, 5000))
    jobs.append((s + '-CHAIN', 8000))
res = {}
with ThreadPoolExecutor(max_workers=8) as ex:
    futs = {ex.submit(delay, n, 'http://cp.cloudflare.com/generate_204', t): n for n, t in jobs}
    for f in as_completed(futs):
        res[futs[f]] = f.result()

retry = [s + '-CHAIN' for s, d, k in testset if res.get(s + '-CHAIN', 0) == 0]
if retry:
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(delay, n, 'http://www.gstatic.com/generate_204', 8000): n for n in retry}
        for f in as_completed(futs):
            v = f.result()
            if v: res[futs[f]] = v

print("\n" + "=" * 70)
revived = 0
for s, d, kind in testset:
    dr = res.get(s, 0); ch = res.get(s + '-CHAIN', 0)
    if ch and not dr:
        revived += 1; mark = '✅ ОЖИЛА ЧЕРЕЗ ЦЕПОЧКУ'
    elif dr:
        mark = '✅ жива и напрямую?!'
    else:
        mark = '❌ мертва в обоих вариантах'
    print(f"[{kind:6s}] {s[:42]:42s} direct={dr:5d} chain={ch:5d}  {mark}")

print("=" * 70)
print(f"📊 Ожило через цепочку: {revived}/{len(testset)}")
ctrl = probe_entry(entries[0][0], entries[0][1])
print(f"Контроль входа {entries[0][0]}: {'жив ✅' if ctrl else 'УМЕР во время теста ⚠'}")
if revived:
    print("\nДИАГНОЗ: ноды живы — режет НАШ участок (DPI/геоблок). Цепочки = решение.")
elif ctrl:
    print("\nДИАГНОЗ: через живой иностранный вход молчат → ключи/серверы мертвы.")
else:
    print("\n⚠ Вход умер во время теста — результат смазан, повторить.")
