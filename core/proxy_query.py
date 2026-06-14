#!/usr/bin/env python3
"""
core/proxy_query.py v1.0.2
Единый движок выборки нод (фильтрация, сортировка, пресеты).
✅ Исправлена сериализация set в JSON в микро-тесте (заменено на list)
✅ Поддержка 4 режимов входа: single_slug, slugs, filter_cfg, preset_name
✅ Быстрая фильтрация (O(N)) с устойчивостью к отсутствию ключей
✅ Загрузка пресетов из Sources/query_presets.json
✅ Сортировка и лимитирование результата
"""
import sys
from pathlib import Path

# 🔧 ФИКС: Добавляем корень проекта в sys.path для корректной работы при прямом запуске
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

import json
import time
from typing import List, Optional, Dict, Any, Set, Tuple
from core.db_proxy import load_master_db

# Путь к файлу пресетов
PRESETS_PATH = Path(__file__).resolve().parent.parent / "Sources" / "query_presets.json"


def _load_preset(preset_name: str) -> Optional[Dict[str, Any]]:
    """Загрузка конфигурации фильтрации из файла пресетов."""
    if not PRESETS_PATH.exists():
        return None
    try:
        presets = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
        return presets.get(preset_name)
    except Exception:
        return None


def get_candidates(
    slugs: Optional[List[str]] = None,
    single_slug: Optional[str] = None,
    filter_cfg: Optional[Dict[str, Any]] = None,
    preset_name: Optional[str] = None
) -> List[str]:
    """
    Универсальный селектор нод.

    :param slugs: Список slug'ов для фильтрации.
    :param single_slug: Один конкретный slug (возвращает [slug] или []).
    :param filter_cfg: Словарь с условиями фильтрации.
    :param preset_name: Имя пресета из query_presets.json (подменяет filter_cfg).
    :return: List[str] — список slug'ов, прошедших отбор.
    """
    # 1. Загрузка снапшота БД (работает с кэшем)
    db = load_master_db()

    # 2. Определение начального пула
    if single_slug:
        initial_slugs = [single_slug] if single_slug in db else []
    elif slugs:
        initial_slugs = [s for s in slugs if s in db]
    else:
        initial_slugs = list(db.keys())

    # 3. Загрузка пресета, если он указан и filter_cfg не передан явно
    if preset_name and not filter_cfg:
        filter_cfg = _load_preset(preset_name)

    if not filter_cfg:
        return initial_slugs

    # 4. Применение фильтрации (O(N))
    result = []

    # Извлекаем параметры фильтрации в локальные переменные для ускорения цикла
    f_status = filter_cfg.get("status")
    f_type = filter_cfg.get("type")
    f_provider = filter_cfg.get("provider")
    f_geo_country = filter_cfg.get("geo_country")
    f_latency_range = filter_cfg.get("latency_range")
    f_avg_latency_range = filter_cfg.get("avg_latency_range")
    f_flags = filter_cfg.get("flags")
    f_exclude = filter_cfg.get("exclude")

    for slug in initial_slugs:
        # Исключение (поддерживает и list, и set)
        if f_exclude and slug in f_exclude:
            continue

        meta = db.get(slug)
        if not meta:
            continue

        # Проверка status
        if f_status and meta.get("status") not in f_status:
            continue

        # Проверка type
        if f_type and meta.get("type") not in f_type:
            continue

        # Проверка provider
        if f_provider and meta.get("provider") not in f_provider:
            continue

        # Проверка geo_country
        if f_geo_country:
            geo = meta.get("geo") or {}
            if geo.get("country") not in f_geo_country:
                continue

        # Проверка latency_range
        if f_latency_range:
            lat = meta.get("latency")
            if lat is None:
                continue
            min_val, max_val = f_latency_range
            if min_val is not None and lat < min_val: continue
            if max_val is not None and lat > max_val: continue

        # Проверка avg_latency_range
        if f_avg_latency_range:
            avg = meta.get("latency_avg")
            if avg is None:
                continue
            min_val, max_val = f_avg_latency_range
            if min_val is not None and avg < min_val: continue
            if max_val is not None and avg > max_val: continue

        # Проверка flags (точное совпадение bool)
        if f_flags:
            match = True
            for flag_key, flag_val in f_flags.items():
                if meta.get(flag_key) != flag_val:
                    match = False
                    break
            if not match:
                continue

        result.append(slug)

    # 5. Сортировка
    sort_by = filter_cfg.get("sort_by")
    if sort_by:
        # Для числовых полей None считаем бесконечностью (уходят в конец при сортировке по возрастанию)
        def sort_key(s):
            val = db.get(s, {}).get(sort_by)
            if val is None:
                return float('inf')
            try:
                return float(val)
            except (ValueError, TypeError):
                return val

        result.sort(key=sort_key)

    # 6. Лимит
    limit = filter_cfg.get("limit")
    if limit:
        result = result[:limit]

    return result


# ============================================================================
# 🧪 МИКРО-ТЕСТ
# ============================================================================
if __name__ == "__main__":
    import random
    import core.db_proxy

    print("🧪 Генерация тестовой БД (30,000 записей)...")

    # Генерация тестовых данных
    test_db = {}
    countries = ["US", "RU", "DE", "SG", "JP"]
    types = ["vmess", "ss", "trojan"]
    statuses = ["alive", "dead"]

    for i in range(30000):
        slug = f"proxy_{i:05d}"
        test_db[slug] = {
            "ip": f"192.168.{random.randint(0, 255)}.{random.randint(1, 254)}",
            "port": random.choice([8080, 443, 1080]),
            "status": random.choice(statuses),
            "type": random.choice(types),
            "provider": f"provider_{random.randint(1, 5)}.com",
            "geo": {"country": random.choice(countries)},
            "latency": random.randint(50, 300) if random.random() > 0.1 else None,
            "latency_avg": random.randint(60, 250) if random.random() > 0.1 else None,
            "udp": random.choice([True, False]),
            "tfo": random.choice([True, False])
        }

    # Подмена кэша БД для теста
    core.db_proxy._DB_CACHE = test_db

    # Создание тестового пресета
    PRESETS_PATH.parent.mkdir(parents=True, exist_ok=True)

    # ✅ ИСПРАВЛЕНИЕ: Используем списки [...] вместо множеств {...} для JSON-сериализации
    test_preset = {
        "fast_us_alive": {
            "status": ["alive"],
            "geo_country": ["US"],
            "latency_range": [0, 100],
            "sort_by": "latency",
            "limit": 10
        }
    }
    PRESETS_PATH.write_text(json.dumps(test_preset, indent=2), encoding="utf-8")

    print("✅ Тестовая БД и пресет готовы.\n")

    # Тест 1: single_slug
    print("🔹 Тест 1: single_slug")
    start = time.time()
    res = get_candidates(single_slug="proxy_00001")
    print(f"   Результат: {res} | Время: {time.time() - start:.6f}s\n")

    # Тест 2: filter_cfg (сложная фильтрация)
    print("🔹 Тест 2: filter_cfg (alive, US, latency < 150, sort by latency)")
    cfg = {
        "status": ["alive"],
        "geo_country": ["US"],
        "latency_range": [0, 150],
        "sort_by": "latency",
        "limit": 5
    }
    start = time.time()
    res = get_candidates(filter_cfg=cfg)
    print(f"   Найдено: {len(res)} | Время: {time.time() - start:.4f}s")
    print(f"   Первые 5: {res}\n")

    # Тест 3: preset_name
    print("🔹 Тест 3: preset_name='fast_us_alive'")
    start = time.time()
    res = get_candidates(preset_name="fast_us_alive")
    print(f"   Найдено: {len(res)} | Время: {time.time() - start:.4f}s")
    print(f"   Результат: {res}\n")

    # Тест 4: Полный перебор без фильтров (замер скорости)
    print("🔹 Тест 4: Полный перебор (30k записей)")
    start = time.time()
    res = get_candidates()
    print(f"   Всего: {len(res)} | Время: {time.time() - start:.4f}s")

    # Очистка
    if PRESETS_PATH.exists():
        PRESETS_PATH.unlink()
    print("\n✅ Тесты завершены.")
