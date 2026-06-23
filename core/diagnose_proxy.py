#!/usr/bin/env python3
"""
core/diagnose_proxy.py v1.0.0
CLI-инструмент для глубокой диагностики одиночного URI прокси.
✅ Показывает результат работы парсера.
✅ Генерирует YAML-фрагмент, идентичный логике proxy_exporter.py.
✅ Проверяет обязательные поля (особенно для VLESS).
✅ Выполняет базовую TCP-проверку доступности сервера.
"""
import sys
import argparse
import json
import yaml
import socket
from pathlib import Path

# 🔧 ФИКС: Добавляем корень проекта в sys.path для корректной работы при прямом запуске
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

from core.proxy_parsers import ParserFactory
from core.proxy_exporter import MIHOMO_EXPORT_FIELDS


def main():
    parser = argparse.ArgumentParser(description="Диагностика одиночного URI прокси")
    parser.add_argument("uri", help="Сырой URI прокси (например, vmess://..., vless://...)")
    args = parser.parse_args()

    uri = args.uri.strip()

    print("=" * 70)
    print("🔍 ДИАГНОСТИКА ПРОКСИ (MH-CONTROL CORE)")
    print("=" * 70)
    print(f"📥 Исходный URI:\n{uri}\n")

    # =========================================================================
    # ШАГ 1: Парсинг
    # =========================================================================
    parser_obj = ParserFactory.get_parser(uri)
    if not parser_obj:
        print("❌ ОШИБКА: Парсер не найден для данной схемы URI.")
        sys.exit(1)

    parsed_data = parser_obj.parse(uri)
    if not parsed_data:
        print("❌ ОШИБКА: Парсер вернул None. URI не распознан или не хватает обязательных полей (server/port).")
        sys.exit(1)

    # =========================================================================
    # ШАГ 2: Визуализация данных
    # =========================================================================
    print("-" * 70)
    print("📊 1. РАСПАРСЕННЫЕ ДАННЫЕ (Внутренний формат ядра)")
    print("-" * 70)
    print(json.dumps(parsed_data, indent=2, ensure_ascii=False))

    print("\n" + "-" * 70)
    print("📄 2. СГЕНЕРИРОВАННЫЙ YAML (Фрагмент для Mihomo)")
    print("-" * 70)

    # Логика идентична core.proxy_exporter.export_to_mihomo_yaml
    yaml_obj = {
        "name": parsed_data.get("name", "unnamed_proxy"),
        "type": parsed_data.get("type", "unknown"),
        "server": parsed_data.get("server") or parsed_data.get("ip") or "unknown",
        "port": parsed_data.get("port", 0)
    }

    for field in MIHOMO_EXPORT_FIELDS:
        if field in parsed_data and parsed_data[field] is not None:
            yaml_obj[field] = parsed_data[field]

    print(yaml.dump(yaml_obj, allow_unicode=True, sort_keys=False, default_flow_style=False))

    # =========================================================================
    # ШАГ 3: Валидация обязательных полей
    # =========================================================================
    print("-" * 70)
    print("⚠️  3. ВАЛИДАЦИЯ ОБЯЗАТЕЛЬНЫХ ПОЛЕЙ")
    print("-" * 70)

    proxy_type = parsed_data.get("type", "").lower()
    server = parsed_data.get("server") or parsed_data.get("ip")
    port = parsed_data.get("port")

    issues = []
    if not server:
        issues.append("Отсутствует поле 'server' (или 'ip')")
    if not port:
        issues.append("Отсутствует поле 'port'")

    # Специфичная проверка для VLESS, как указано в ТЗ
    if proxy_type == "vless":
        if not parsed_data.get("uuid"):
            issues.append("Для типа 'vless' обязательно наличие поля 'uuid'")

    if issues:
        print("🔴 Обнаружены проблемы:")
        for issue in issues:
            print(f"   • {issue}")
    else:
        print("🟢 Все обязательные поля присутствуют и валидны.")

    # =========================================================================
    # ШАГ 4: Базовая сетевая проверка
    # =========================================================================
    print("\n" + "-" * 70)
    print("🌐 4. СЕТЕВАЯ ПРОВЕРКА (TCP Connect)")
    print("-" * 70)

    if server and port:
        print(f"Попытка подключения к {server}:{port} (таймаут 3 сек)...")
        try:
            with socket.create_connection((str(server), int(port)), timeout=3) as _:
                print("🟢 TCP-порт открыт. Сервер физически доступен.")
        except socket.timeout:
            print("🔴 TCP-порт недоступен: Таймаут соединения (сервер игнорирует запросы или дропает пакеты).")
        except ConnectionRefusedError:
            print("🔴 TCP-порт недоступен: Соединение отклонено (Connection Refused).")
        except OSError as e:
            print(f"🔴 TCP-порт недоступен: Ошибка ОС ({e}).")
        except Exception as e:
            print(f"🔴 TCP-порт недоступен: Неизвестная ошибка ({e}).")
    else:
        print("⚠️  Пропуск сетевой проверки: не указан server или port в распарсенных данных.")

    print("=" * 70)


if __name__ == "__main__":
    main()
