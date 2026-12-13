#!/usr/bin/env python3
"""
E16: Ночной валидатор SOCKS5 (боевой инструмент на базе E8, подтверждён 2x).
Метод: GET http://ip-api.com/json/ ЧЕРЕЗ ноду (БЕЗ IP в URL — фикс E8!).
200 + success => нода рабочая; query = реальный exit-IP; geo = гео ноды.
Выход: generated/validated-socks5.yaml -> подмена провайдера non-RU-socks5,
патчи в БД (geo, socks_valid, geo_status/attempts/last_attempt), лог.
Запуск: --limit N (смоук), без аргументов = все alive socks5/http.
"""
import sys, time, argparse
from pathlib import Path
from datetime import datetime
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, '/home/lin/Scripts/MH-CONTROL')
import requests
import yaml
from core.db_proxy import load_master_db, batch_update_proxy

ROOT = Path('/home/lin/Scripts/MH-CONTROL')
OUT_YAML = ROOT / 'generated/validated-socks5.yaml'
PROVIDER = Path.home() / '.config/mihomo/providers/non-RU-socks5.yaml'
GEO_URL = 'http://ip-api.com/json/'
WORKERS = 12
TIMEOUT = (5, 8)

def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)

def check_node(slug, d):
    auth = ''
    if d.get('username'):
        auth = f"{d['username']}:{d.get('password', '')}@"
    px_url = f"socks5h://{auth}{d['ip']}:{d['port']}"
    px = {'http': px_url, 'https': px_url}
    for attempt in (1, 2):
        try:
            r = requests.get(GEO_URL, proxies=px, timeout=TIMEOUT)
            if r.status_code == 429 and attempt == 1:
                time.sleep(60)
                continue
            if r.status_code == 200:
                j = r.json()
                if j.get('status') == 'success':
                    asn = str(j.get('as', '')).split()[0].replace('AS', '') if j.get('as') else None
                    geo = {'country': j.get('country'), 'code': j.get('countryCode'),
                           'region': j.get('regionName'), 'city': j.get('city'),
                           'org': j.get('org') or j.get('isp'),
                           'asn': int(asn) if asn and asn.isdigit() else None,
                           'exit_ip': j.get('query')}
                    return slug, True, geo
            return slug, False, None
        except Exception:
            return slug, False, None
    return slug, False, None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--smoke', action='store_true', help='не трогать провайдер')
    ap.add_argument('--shuffle', action='store_true', help='случайная выборка')
    args = ap.parse_args()

    db = load_master_db()
    nodes = [(s, d) for s, d in db.items()
             if d.get('type') in ('socks5', 'http') and d.get('status') == 'alive'
             and d.get('ip') and ':' not in str(d['ip']) and d.get('port')]
    if args.shuffle:
        import random
        random.shuffle(nodes)
    if args.limit:
        nodes = nodes[:args.limit]
    log(f"СТАРТ: {len(nodes)} alive socks5/http, потоков {WORKERS}, метод E8+фикс exit-IP")

    patches, valid = {}, []
    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(check_node, s, d): (s, d) for s, d in nodes}
        for f in as_completed(futs):
            slug, ok, geo = f.result()
            s, d = futs[f]
            done += 1
            attempts = int(d.get('geo_attempts', 0)) + 1
            now = datetime.now().isoformat(timespec='seconds')
            if ok:
                valid.append((slug, d, geo))
                patches[slug] = {'geo': geo, 'socks_valid': True, 'socks_exit_ip': geo['exit_ip'],
                                 'geo_status': 'ok', 'geo_attempts': attempts, 'geo_last_attempt': now}
                log(f"✅ {slug} -> {geo['exit_ip']} {geo['country']}/{geo['city']}")
            else:
                patches[slug] = {'socks_valid': False, 'geo_status': 'failed',
                                 'geo_attempts': attempts, 'geo_last_attempt': now}
            if done % 50 == 0:
                log(f"... {done}/{len(nodes)}, валидных {len(valid)}")

    # 1. Подписка (главный продукт) — до записи в БД
    proxies = []
    for slug, d, geo in valid:
        p = {'name': slug, 'type': d['type'], 'server': d['ip'], 'port': int(d['port']), 'udp': True}
        if d.get('username'):
            p['username'] = d['username']; p['password'] = d.get('password', '')
        proxies.append(p)
    OUT_YAML.parent.mkdir(exist_ok=True)
    OUT_YAML.write_text(yaml.dump({'proxies': proxies}, allow_unicode=True, sort_keys=False))
    log(f"Подписка: {OUT_YAML} ({len(proxies)} нод)")

    # 2. Патчи в БД
    try:
        batch_update_proxy(patches)
        log(f"БД: {len(patches)} патчей записано")
    except Exception as e:
        log(f"⚠ БД не записана ({type(e).__name__}: {e}) — подписка не пострадала")

    # 3. Подмена провайдера + reload
    if not args.smoke and len(proxies) >= 3:
        PROVIDER.write_text(OUT_YAML.read_text())
        try:
            requests.put('http://127.0.0.1:9090/providers/proxies/non-RU-socks5', timeout=5, proxies=None)
            log("Провайдер non-RU-socks5 заменён и перезагружен")
        except Exception:
            log("Mihomo не запущен — файл готов, подхватит при старте")
    elif args.smoke:
        log("Смоук: провайдер не тронут")

    # 4. Сводка
    countries = Counter(g['country'] for _, _, g in valid)
    log(f"ИТОГ: {len(valid)}/{len(nodes)} валидных ({100*len(valid)/max(len(nodes),1):.1f}%)")
    for c, n in countries.most_common(7):
        log(f"  {c}: {n}")
    log("ГОТОВО")

if __name__ == '__main__':
    main()
