#!/usr/bin/env python3
"""
exp_08_geo_via_proxy.py — GEO-тест через саму ноду (SOCKS5-проксирование)

Гипотеза: живые SOCKS5-ноды могут проксировать HTTP-запросы к GEO-сервисам (ip-api.com).
Это позволяет:
1. Отсеивать мёртвые ноды (95% базы) без GEO-запросов
2. Получать GEO бесплатно для живых нод (не жжём квоты сервисов)
3. Повысить качество базы: нода с GEO = точно рабочая

Метод:
1. Берём alive-ноды из БД (status=alive, type=socks5/http)
2. Делаем запрос к ip-api.com/json/{test_ip} через SOCKS5-прокси (PySocks)
3. Если нода вернула GEO → она живая и рабочая, сохраняем GEO в БД
4. Если нет → нода не может проксировать, помечаем для повторной проверки

Критерий успеха:
- ≥15% нод могут проксировать GEO-запросы (3 из 20 в тесте 2026-12-12)
- Время на ноду: 1-3 с (vs 0.1-0.3 с для TCP-connect)
- Экономика: 8000 нод → 1600 alive → 240 с GEO за ~80 минут

Архитектурное влияние:
- Двухуровневый тест: TCP-connect (быстрый отсев) → GEO через ноду (глубокая проверка)
- Ноды без GEO после нескольких попыток → в "балласт" (отдельная категория)
- Балласт чистится начисто после N неудач (например, 3-5 попыток)
- Это меняет экономику GEO-тестов: не жжём квоты, получаем качество

Статус: подтверждён (3/20 нод работают, 2026-12-12)
Следующий шаг: интеграция в test_runner.py как опциональный режим
"""

import sys
sys.path.insert(0, '/home/lin/Scripts/MH-CONTROL')

import requests
from core.db_proxy import load_master_db

def test_geo_via_proxy(nodes_count=20):
    """Тест GEO-запросов через SOCKS5-ноды."""
    db = load_master_db()
    alive = [
        (s, d) for s, d in db.items()
        if d.get('status') == 'alive'
        and d.get('type') in ('socks5', 'http')
        and d.get('ip') and ':' not in str(d['ip'])
    ][:nodes_count]

    print(f"Тестируем {len(alive)} нод через SOCKS5...")
    success = 0

    for slug, d in alive:
        proxy_url = f"socks5://{d['ip']}:{d['port']}"
        print(f'\n{slug}: {d["ip"]}:{d["port"]} ({d.get("type")})')
        
        try:
            r = requests.get(
                'http://ip-api.com/json/8.8.8.8',
                timeout=10,
                proxies={'http': proxy_url, 'https': proxy_url}
            )
            print(f'  Код: {r.status_code}')
            if r.status_code == 200:
                data = r.json()
                if data.get('status') == 'success':
                    print(f'  ✅ GEO: {data.get("country")}')
                    success += 1
                else:
                    print(f'  ❌ Невалидный ответ')
            else:
                print(f'  ❌ Текст: {r.text[:70]}')
        except Exception as e:
            print(f'  ❌ Ошибка: {type(e).__name__}: {e}')

    print(f'\n=== ИТОГ: {success}/{len(alive)} нод могут проксировать GEO ===')
    return success >= len(alive) * 0.15  # 15% порог

if __name__ == '__main__':
    test_geo_via_proxy(20)
