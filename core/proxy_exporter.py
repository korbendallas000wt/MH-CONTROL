#!/usr/bin/env python3
"""
core/proxy_exporter.py v1.0.1
Модуль ядра для экспорта прокси в формат YAML, совместимый с Mihomo.
✅ Отсекает мусорные поля БД, оставляя только разрешенные MIHOMO_EXPORT_FIELDS.
✅ Гарантирует атомарную запись файла (.tmp -> os.replace).
✅ Не содержит UI-логики и не модифицирует БД.
✅ ФИКС: Добавлена поддержка прямого запуска через python core/proxy_exporter.py
"""
import sys
import os
import yaml
from pathlib import Path
from typing import List

# 🔧 ФИКС: Добавляем корень проекта в sys.path для корректной работы при прямом запуске
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

from core.db_proxy import load_master_db

# Разрешенные поля для экспорта в конфиг Mihomo (отсечение мусора БД)
MIHOMO_EXPORT_FIELDS = (
    "uuid", "password", "cipher", "network", "tls", "udp", "alterId",
    "flow", "sni", "alpn", "skip-cert-verify",
    "reality-opts", "ws-opts", "grpc-opts", "http-opts",
    "httpupgrade-opts", "xhttp-opts", "h2-opts",
    "obfs", "obfs-host", "obfs-path", "plugin", "plugin-opts"
)


def export_to_mihomo_yaml(slugs: List[str], output_path: str) -> bool:
    """
    Экспортирует список прокси в YAML-формат, совместимый с Mihomo.

    :param slugs: Список slug'ов для экспорта.
    :param output_path: Абсолютный или относительный путь к выходному YAML-файлу.
    :return: True при успешном экспорте, False если нет валидных прокси или произошла ошибка записи.
    """
    db = load_master_db()
    yaml_proxies = []

    for slug in slugs:
        p = db.get(slug)

        # Пропускаем отсутствующие записи или записи с неизвестным типом
        if not p or p.get("type") == "unknown":
            continue

        # Базовая структура прокси для Mihomo
        obj = {
            "name": slug,
            "type": p.get("type", "unknown")
        }

        # Установка сервера (приоритет: server -> ip -> fallback)
        obj["server"] = p.get("server") or p.get("ip") or "unknown"

        # Установка порта, если он присутствует
        if "port" in p:
            obj["port"] = p["port"]

        # Добавление только разрешенных полей, если они не None
        for field in MIHOMO_EXPORT_FIELDS:
            if field in p and p[field] is not None:
                obj[field] = p[field]

        yaml_proxies.append(obj)

    # Если после фильтрации не осталось ни одного валидного прокси
    if not yaml_proxies:
        return False

    try:
        path = Path(output_path)
        # Гарантируем существование родительской директории
        path.parent.mkdir(parents=True, exist_ok=True)

        # Атомарная запись: сначала во временный файл
        tmp_path = path.with_suffix(".tmp")
        yaml_content = yaml.dump(
            {"proxies": yaml_proxies},
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False
        )
        tmp_path.write_text(yaml_content, encoding="utf-8")

        # Атомарная замена целевого файла
        os.replace(str(tmp_path), str(path))
        return True

    except Exception:
        # Очистка временного файла в случае сбоя записи
        if 'tmp_path' in locals() and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return False


# ============================================================================
# 🧪 МИКРО-ТЕСТ (Опционально, для проверки импортов)
# ============================================================================
if __name__ == "__main__":
    print("✅ Модуль proxy_exporter.py успешно импортирован и готов к работе.")
    print(f"📂 Проектная директория добавлена в sys.path: {Path(__file__).resolve().parent.parent}")
