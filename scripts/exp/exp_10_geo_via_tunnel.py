#!/usr/bin/env python3
"""
exp_10_geo_via_tunnel.py — GEO-тест через туннель (xray для VLESS/Trojan/VMess)

Гипотеза: живые VLESS/Trojan/VMess-ноды могут проксировать HTTP-запросы
через полноценный xray-туннель.

Метод:
1. Берём alive-ноды из БД (status=alive, type in [vless, trojan, vmess])
2. Для каждой ноды генерируем xray-конфиг с SOCKS5-inbound (127.0.0.1:10808)
3. Запускаем xray локально (subprocess.Popen)
4. Ждём 3 секунды (поднятие туннеля)
5. Делаем HTTP-запрос к ip-api.com/json/8.8.8.8 через SOCKS5
6. Если ответ пришёл с валидным GEO → нода рабочая
7. Закрываем xray

Критерий успеха:
- ≥10% нод возвращают GEO (по ТЗ)
- Получаем реальный IP ноды (а не IP фронтенда/CloudFlare)

Ограничения:
- Требует установленного xray в PATH
- Время на ноду: 5-8 с
- Последовательно (для первого эксперимента)

Статус: эксперимент
Файл: scripts/exp/exp_10_geo_via_tunnel.py
"""

import sys
import os
import json
import time
import shutil
import subprocess
import random
from pathlib import Path

sys.path.insert(0, '/home/lin/Scripts/MH-CONTROL')

import requests
from core.db_proxy import load_master_db

# Пути и константы
XRAY_BIN = shutil.which('xray') or '/usr/local/bin/xray'
LOCAL_SOCKS_PORT = 10808
XRAY_STARTUP_TIME = 3  # секунд на поднятие
REQUEST_TIMEOUT = 10
GEO_URL = 'http://ip-api.com/json/8.8.8.8'

# Директория для временных конфигов
TMP_DIR = Path('/tmp/exp10_xray')
TMP_DIR.mkdir(exist_ok=True)


def generate_xray_config(node: dict, config_path: Path) -> Path:
    """Генерирует JSON-конфиг xray для конкретной ноды."""
    ntype = node.get('type')
    server = node.get('server')
    port = int(node.get('port', 0))
    
    # Inbound — локальный SOCKS5-прокси
    inbound = {
        "port": LOCAL_SOCKS_PORT,
        "listen": "127.0.0.1",
        "protocol": "socks",
        "settings": {"udp": True, "auth": "noauth"},
        "sniffing": {"enabled": True, "destOverride": ["http", "tls"]}
    }
    
    # Outbound — специфичный для типа протокола
    if ntype == 'vless':
        outbound = {
            "protocol": "vless",
            "settings": {
                "vnext": [{
                    "address": server,
                    "port": port,
                    "users": [{
                        "id": node.get('uuid', ''),
                        "encryption": "none",
                        "flow": node.get('flow', '')
                    }]
                }]
            }
        }
    elif ntype == 'trojan':
        outbound = {
            "protocol": "trojan",
            "settings": {
                "servers": [{
                    "address": server,
                    "port": port,
                    "password": node.get('password', '')
                }]
            }
        }
    elif ntype == 'vmess':
        outbound = {
            "protocol": "vmess",
            "settings": {
                "vnext": [{
                    "address": server,
                    "port": port,
                    "users": [{
                        "id": node.get('uuid', ''),
                        "alterId": int(node.get('alterId', 0)),
                        "security": node.get('cipher', 'auto')
                    }]
                }]
            }
        }
    else:
        return None
    
    # StreamSettings (транспорт)
    network = node.get('network', 'tcp')
    tls_enabled = bool(node.get('tls')) or ntype in ('vless', 'trojan')
    
    sni = node.get('sni') or server
    skip_verify = node.get('skip-cert-verify', False)
    
    stream = {
        "network": network,
        "security": "tls" if tls_enabled else "none"
    }
    
    if tls_enabled:
        stream["tlsSettings"] = {
            "serverName": sni,
            "allowInsecure": skip_verify
        }
        # ALPN
        alpn = node.get('alpn')
        if alpn:
            stream["tlsSettings"]["alpn"] = alpn
    
    # Настройки транспорта
    if network == 'ws':
        ws_opts = node.get('ws-opts', {})
        stream["wsSettings"] = {
            "path": ws_opts.get('path', '/'),
            "headers": ws_opts.get('headers', {})
        }
    elif network == 'grpc':
        grpc_opts = node.get('grpc-opts', {})
        stream["grpcSettings"] = {
            "serviceName": grpc_opts.get('grpc-service-name', '')
        }
    elif network == 'h2':
        h2_opts = node.get('h2-opts', {})
        stream["httpSettings"] = {
            "host": h2_opts.get('host', []),
            "path": h2_opts.get('path', '/')
        }
    elif network == 'tcp' and node.get('obfs') == 'http':
        stream["tcpSettings"] = {
            "header": {
                "type": "http",
                "request": {
                    "path": [node.get('obfs-path', '/')],
                    "headers": {"Host": [node.get('obfs-host', server)]}
                }
            }
        }
    # Для xhttp — сложный случай, пока пропускаем
    elif network == 'xhttp':
        print(f"    ⚠ Пропуск xhttp (пока не поддерживается)")
        return None
    
    outbound["streamSettings"] = stream
    
    # Собираем конфиг
    config = {
        "log": {"loglevel": "error"},
        "inbounds": [inbound],
        "outbounds": [outbound, {"protocol": "freedom", "tag": "direct"}]
    }
    
    config_path.write_text(json.dumps(config, ensure_ascii=False))
    return config_path


def test_single_node(slug: str, node: dict) -> dict:
    """Тестирует одну ноду через xray-туннель."""
    ntype = node.get('type', '?')
    server = node.get('server', '?')
    port = node.get('port', '?')
    
    config_path = TMP_DIR / f"{slug}_{ntype}.json"
    log_path = TMP_DIR / f"{slug}_{ntype}.log"
    
    # Генерируем конфиг
    if not generate_xray_config(node, config_path):
        return {"ok": False, "error": "config_generation_failed"}
    
    # Запускаем xray
    with open(log_path, 'w') as log_f:
        xray_proc = subprocess.Popen(
            [XRAY_BIN, '-config', str(config_path)],
            stdout=log_f,
            stderr=subprocess.STDOUT
        )
    
    time.sleep(XRAY_STARTUP_TIME)
    
    # Проверяем, что xray ещё жив
    if xray_proc.poll() is not None:
        xray_proc.terminate()
        return {"ok": False, "error": f"xray_died_early (rc={xray_proc.returncode})"}
    
    # Делаем запрос через локальный SOCKS5
    proxies = {
        'http': f'socks5h://127.0.0.1:{LOCAL_SOCKS_PORT}',
        'https': f'socks5h://127.0.0.1:{LOCAL_SOCKS_PORT}'
    }
    
    result = {"ok": False}
    try:
        r = requests.get(GEO_URL, proxies=proxies, timeout=REQUEST_TIMEOUT)
        if r.status_code == 200:
            data = r.json()
            if data.get('status') == 'success':
                result = {
                    "ok": True,
                    "geo": {
                        "country": data.get('country'),
                        "countryCode": data.get('countryCode'),
                        "region": data.get('regionName'),
                        "city": data.get('city'),
                        "isp": data.get('isp'),
                        "org": data.get('org'),
                        "as": data.get('as'),
                        "query": data.get('query')  # реальный IP ноды
                    }
                }
            else:
                result = {"ok": False, "error": f"geo_failed: {data.get('message')}"}
        else:
            result = {"ok": False, "error": f"http_{r.status_code}"}
    except requests.exceptions.Timeout:
        result = {"ok": False, "error": "timeout"}
    except requests.exceptions.ProxyError as e:
        result = {"ok": False, "error": f"proxy_error: {type(e).__name__}"}
    except Exception as e:
        result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    
    # Останавливаем xray
    xray_proc.terminate()
    try:
        xray_proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        xray_proc.kill()
    
    # Чистим файлы
    try:
        config_path.unlink()
        log_path.unlink()
    except Exception:
        pass
    
    return result


def main(sample_size=20):
    print("=" * 60)
    print("E10: GEO через туннель (xray для VLESS/Trojan/VMess)")
    print("=" * 60)
    
    # Проверка xray
    if not Path(XRAY_BIN).exists():
        print(f"❌ xray не найден: {XRAY_BIN}")
        return
    
    print(f"✅ xray: {XRAY_BIN}")
    
    # Загружаем БД
    db = load_master_db()
    alive = [
        (s, d) for s, d in db.items()
        if d.get('status') == 'alive'
        and d.get('type') in ('vless', 'trojan', 'vmess')
        and d.get('server')
        and d.get('port')
        # отсев заглушек
        and '.' in str(d.get('server', ''))
        and d.get('server') not in ('my-domain.com', 'example.com')
    ]
    
    print(f"📊 Всего alive VLESS/Trojan/VMess: {len(alive)}")
    
    if len(alive) > sample_size:
        random.shuffle(alive)
        alive = alive[:sample_size]
        print(f"🎲 Случайная выборка: {sample_size} нод")
    
    # Разбивка по типам
    types = {}
    for _, d in alive:
        t = d.get('type')
        types[t] = types.get(t, 0) + 1
    print(f"📋 Состав: {types}")
    print()
    
    # Запускаем тесты
    success = 0
    errors = {}
    results = []
    
    for i, (slug, node) in enumerate(alive, 1):
        ntype = node.get('type')
        server = node.get('server')
        port = node.get('port')
        sni = node.get('sni', server)
        
        print(f"[{i}/{len(alive)}] {slug}")
        print(f"    {ntype} @ {server}:{port} (sni={sni})")
        
        result = test_single_node(slug, node)
        results.append((slug, ntype, result))
        
        if result.get('ok'):
            geo = result['geo']
            print(f"    ✅ {geo.get('country')}/{geo.get('city')} "
                  f"(IP={geo.get('query')}, {geo.get('org', '')})")
            success += 1
        else:
            err = result.get('error', 'unknown')
            errors[err] = errors.get(err, 0) + 1
            print(f"    ❌ {err}")
    
    # Итоги
    print()
    print("=" * 60)
    print(f"📈 ИТОГО: {success}/{len(alive)} ({100*success/len(alive):.1f}%)")
    print(f"✅ Успех: {success}")
    print(f"❌ Ошибок: {len(alive) - success}")
    if errors:
        print("\n📋 Типы ошибок:")
        for err, count in sorted(errors.items(), key=lambda x: -x[1]):
            print(f"   • {err}: {count}")
    
    print("\n✅ Успешные ноды:")
    for slug, ntype, r in results:
        if r.get('ok'):
            geo = r['geo']
            print(f"   • {ntype} {slug}: {geo.get('country')}/{geo.get('city')} "
                  f"(IP={geo.get('query')})")
    print("=" * 60)


if __name__ == '__main__':
    main(20)  # тестируем 20 случайных нод
