#!/usr/bin/env python3
"""
core/content_extractor.py v1.0.1
Умный детектор форматов. Извлекает сырые данные о прокси из текста.
✅ Анализ первых 500 символов на предмет HTML/base64-мусора.
✅ Извлечение URI-ссылок через Regex.
✅ Попытка парсинга YAML.
✅ 🆕 Поддержка формата master_proxy_db.json (словарь slug -> dict).
✅ Fallback на поиск IP:PORT и URI в обычном тексте.
"""
import re
import yaml
from typing import Union, List

# Скомпилированные Regex для максимальной скорости
# Ищет URI, начиная с поддерживаемых схем, до пробела, тега или кавычки
URI_RE = re.compile(r'(?:vmess|ss|vless|trojan|hysteria2|hysteria|hy2)://[^\s<>\'"]+', re.IGNORECASE)
# Ищет паттерны IP:PORT (как в старом IP_PORT_RE)
IP_PORT_RE = re.compile(r'(\d{1,3}(?:\.\d{1,3}){3})[:\s]+(\d{2,5})')


def extract_proxies(content: str) -> Union[List[str], List[dict]]:
    """
    Принимает сырой текст и возвращает извлеченные данные о прокси.
    :param content: Сырой текст (содержимое файла или URL).
    :return: List[str] (URI/IP:PORT) или List[dict] (распарсенный YAML/DB).
    """
    if not content:
        return []

    # Шаг А: Анализ первых 500 символов (в нижнем регистре)
    stripped_head = content.lstrip()[:500].lower()

    # Шаг Б: Проверка на HTML или base64-мусор
    # Примечание: теги base64 приведены к нижнему регистру, т.к. stripped_head уже lower()
    is_garbage = any(
        stripped_head.startswith(tag) or tag in stripped_head[:50]
        for tag in ('<!doctype', '<html', '<meta', 'dm1lc3m', 'c3m6ly', 'dhjvamfu')
    )
    # Дополнительная проверка на JSON-массив (как в оригинальном proxy_sources.py)
    if not is_garbage and stripped_head.lstrip().startswith('[') and ']' in stripped_head[:100]:
        is_garbage = True

    if is_garbage:
        # Извлекаем только URI-ссылки, игнорируя HTML-теги и прочий текст
        return URI_RE.findall(content)

    # Шаг В: Попытка парсинга YAML/JSON
    try:
        cfg = yaml.safe_load(content)
        proxy_list = []

        if isinstance(cfg, list):
            proxy_list = cfg
        elif isinstance(cfg, dict):
            p = cfg.get('proxies')
            if isinstance(p, list):
                proxy_list = p
            elif len(cfg) == 1:
                # Fallback для YAML, где прокси лежат в первом значении словаря
                val = list(cfg.values())[0]
                if isinstance(val, list):
                    proxy_list = val
            else:
                # 🆕 Поддержка формата master_proxy_db.json: { "slug": {"ip": "...", "port": 8080, ...} }
                # Проверяем первые значения: если это словари с 'ip' или 'server', считаем это базой прокси
                sample_vals = [v for v in list(cfg.values())[:10] if isinstance(v, dict)]
                if sample_vals and all('ip' in v or 'server' in v for v in sample_vals):
                    proxy_list = []
                    for slug, data in cfg.items():
                        d = data.copy()
                        if "name" not in d:
                            d["name"] = slug
                        # Обеспечиваем совместимость: если есть 'ip', но нет 'server', копируем его
                        if "server" not in d and "ip" in d:
                            d["server"] = d["ip"]
                        proxy_list.append(d)

        # Возвращаем только если это действительно список словарей
        if proxy_list and all(isinstance(p, dict) for p in proxy_list):
            return proxy_list

    except Exception:
        pass

    # Шаг Г: Fallback (обычный текстовый файл)
    results = set()

    # Поиск URI-схем
    for m in URI_RE.finditer(content):
        results.add(m.group(0))

    # Поиск паттернов IP:PORT
    for m in IP_PORT_RE.finditer(content):
        results.add(f"{m.group(1)}:{m.group(2)}")

    return list(results)
