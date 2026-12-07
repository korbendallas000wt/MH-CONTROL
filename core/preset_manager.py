#!/usr/bin/env python3
"""
core/preset_manager.py v1.0.0 (Preset Manager)
✅ 🆕 v1.0.0: Универсальный менеджер пресетов для выборки нод из БД
✅ Пресет = JSON-файл в Sources/presets/, описывающий filter_cfg + row_range
✅ Интеграция с core/proxy_query.py для применения фильтров
✅ Атомарная запись (.tmp → os.replace)
✅ Валидация пресетов, защита от path traversal
✅ Генерация человекочитаемых имён файлов на основе фильтров
✅ Авто-создание директории Sources/presets/ при первом обращении
Используется в:
- proxy_selector.py (кнопка "📐 Пресет")
- future: settings_manager
"""
import os
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Optional, Any

# ============================================================================
# 📂 КОНСТАНТЫ И ПУТИ
# ============================================================================

# Директория для хранения пресетов
PRESETS_DIR = Path(__file__).resolve().parent.parent / "Sources" / "presets"

# ============================================================================
# 🛠️ ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================================

def _ensure_presets_dir() -> None:
    """
    Гарантирует существование директории Sources/presets/.
    Создаёт её при отсутствии.
    """
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)

def _validate_name(name: str) -> Tuple[bool, str]:
    """
    Валидирует имя пресета (защита от path traversal).
    :param name: Имя пресета (без расширения).
    :return: Кортеж (Валидно: bool, Сообщение: str).
    """
    if not name or not name.strip():
        return False, "❌ Имя пресета не может быть пустым"

    # Защита от path traversal
    if "/" in name or "\\" in name or ".." in name:
        return False, "❌ Некорректное имя пресета (запрещены / \\ ..)"

    # Проверка на недопустимые символы для имени файла
    if any(c in name for c in '<>:"|?*'):
        return False, "❌ Имя пресета содержит недопустимые символы"

    return True, "✅ Имя валидно"

# ============================================================================
# 📋 СПИСОК ПРЕСЕТОВ (МЕТАДАННЫЕ)
# ============================================================================

def list_presets() -> List[Dict]:
    """
    Сканирует Sources/presets/ и возвращает список метаданных пресетов.
    НЕ загружает filter_cfg (только метаданные для UI).

    :return: Список словарей вида:
        [{"name": "fast_us_alive", "file": Path(...), "meta": {...}}, ...]
        где meta = {"name", "description", "purpose", "created_at", "updated_at"}

    При ошибке чтения одного файла — пропускает его, не падает.
    """
    _ensure_presets_dir()

    result = []
    try:
        for file_path in sorted(PRESETS_DIR.iterdir()):
            if file_path.suffix.lower() == ".json" and file_path.is_file():
                try:
                    data = json.loads(file_path.read_text(encoding="utf-8"))

                    # Извлекаем только метаданные (без filter_cfg)
                    meta = {
                        "name": data.get("name", file_path.stem),
                        "description": data.get("description", ""),
                        "purpose": data.get("purpose", "selector"),
                        "created_at": data.get("created_at", ""),
                        "updated_at": data.get("updated_at", ""),
                    }

                    result.append({
                        "name": file_path.stem,
                        "file": file_path,
                        "meta": meta
                    })
                except Exception:
                    # Пропускаем битые файлы
                    continue
    except Exception:
        pass

    return result

# ============================================================================
# 📖 ЗАГРУЗКА ПРЕСЕТА
# ============================================================================

def load_preset(name: str) -> Optional[Dict]:
    """
    Загружает полный пресет по имени (без расширения).
    Валидирует обязательные поля через validate_preset().

    :param name: Имя пресета (без расширения .json).
    :return: Словарь пресета или None при отсутствии/невалидности.
    """
    # Валидация имени
    valid, _ = _validate_name(name)
    if not valid:
        return None

    _ensure_presets_dir()
    file_path = PRESETS_DIR / f"{name}.json"

    if not file_path.exists():
        return None

    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception:
        return None

    # Валидация структуры
    is_valid, errors = validate_preset(data)
    if not is_valid:
        return None

    return data

# ============================================================================
# 💾 СОХРАНЕНИЕ ПРЕСЕТА
# ============================================================================

def save_preset(preset: Dict) -> Tuple[bool, str]:
    """
    Сохраняет пресет в Sources/presets/{name}.json.
    Автоматически проставляет updated_at и created_at.
    Атомарная запись (.tmp → os.replace).

    :param preset: Словарь пресета (должен содержать "name").
    :return: Кортеж (Успех: bool, Сообщение: str).
    """
    # Проверка наличия имени
    name = preset.get("name")
    if not name:
        return False, "❌ Пресет должен содержать поле 'name'"

    # Валидация имени
    valid, msg = _validate_name(name)
    if not valid:
        return False, msg

    # Валидация структуры
    is_valid, errors = validate_preset(preset)
    if not is_valid:
        return False, f"❌ Ошибки валидации: {'; '.join(errors)}"

    _ensure_presets_dir()
    file_path = PRESETS_DIR / f"{name}.json"

    # Проставляем timestamps
    now_iso = datetime.now().isoformat(timespec="seconds")

    # Если файл уже существует — сохраняем created_at
    if file_path.exists():
        try:
            old_data = json.loads(file_path.read_text(encoding="utf-8"))
            preset["created_at"] = old_data.get("created_at", now_iso)
        except Exception:
            preset["created_at"] = now_iso
    else:
        preset.setdefault("created_at", now_iso)

    preset["updated_at"] = now_iso

    # Атомарная запись
    try:
        tmp_path = file_path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(preset, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        os.replace(str(tmp_path), str(file_path))
        return True, f"✅ Пресет '{name}' сохранён"
    except Exception as e:
        if 'tmp_path' in locals() and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return False, f"❌ Ошибка записи: {str(e)}"

# ============================================================================
# 🗑️ УДАЛЕНИЕ ПРЕСЕТА
# ============================================================================

def delete_preset(name: str) -> Tuple[bool, str]:
    """
    Удаляет файл пресета.
    Валидация имени, атомарное удаление.

    :param name: Имя пресета (без расширения).
    :return: Кортеж (Успех: bool, Сообщение: str).
    """
    # Валидация имени
    valid, msg = _validate_name(name)
    if not valid:
        return False, msg

    _ensure_presets_dir()
    file_path = PRESETS_DIR / f"{name}.json"

    if not file_path.exists():
        return False, f"❌ Пресет '{name}' не найден"

    try:
        file_path.unlink()
        return True, f"✅ Пресет '{name}' удалён"
    except Exception as e:
        return False, f"❌ Ошибка удаления: {str(e)}"

# ============================================================================
# 🎯 ПРИМЕНЕНИЕ ПРЕСЕТА (ВЫБОРКА НОД)
# ============================================================================

def apply_preset(preset_name: str) -> List[str]:
    """
    Загружает пресет и применяет его фильтры к БД.
    Использует core.proxy_query.get_candidates() для выборки.
    Применяет row_range как срез списка после сортировки.

    :param preset_name: Имя пресета (без расширения).
    :return: Список slug'ов, прошедших фильтрацию.

    Если пресет не найден или невалиден — возвращает [].
    Если row_range выходит за границы — берёт доступные строки (не падает).
    """
    preset = load_preset(preset_name)
    if not preset:
        return []

    filter_cfg = preset.get("filter_cfg", {})
    row_range = preset.get("row_range", [0, 10])

    # Убираем limit из filter_cfg (если есть) — лимит задаётся через row_range
    filter_cfg_copy = dict(filter_cfg)
    filter_cfg_copy.pop("limit", None)

    # Импорт здесь, чтобы избежать циклических зависимостей
    from core.proxy_query import get_candidates

    # Получаем полный отсортированный список (без лимита)
    candidates = get_candidates(filter_cfg=filter_cfg_copy)

    if not candidates:
        return []

    # Применяем row_range как срез
    try:
        start = int(row_range[0]) if len(row_range) > 0 else 0
        end = int(row_range[1]) if len(row_range) > 1 else len(candidates)

        # Защита от отрицательных значений
        start = max(0, start)
        end = max(start, end)

        # Применяем срез (Python slice semantics: [start:end])
        result = candidates[start:end]
        return result
    except Exception:
        # При ошибке — возвращаем весь список
        return candidates

# ============================================================================
# 🛡️ ВАЛИДАЦИЯ ПРЕСЕТА
# ============================================================================

def validate_preset(preset: Dict) -> Tuple[bool, List[str]]:
    """
    Проверяет обязательные поля и типы данных пресета.

    :param preset: Словарь пресета для проверки.
    :return: Кортеж (is_valid: bool, errors: List[str]).

    Обязательные поля:
    - name (str)
    - filter_cfg (dict)
    - row_range (list[int] из 2 элементов)

    Опциональные поля:
    - description (str)
    - created_at (str)
    - updated_at (str)
    - purpose (str: "provider" или "selector")
    - provider_options (dict)
    """
    errors = []

    # 1. Проверка name
    name = preset.get("name")
    if not name or not isinstance(name, str):
        errors.append("Отсутствует или невалидно поле 'name' (должно быть str)")
    else:
        valid, _ = _validate_name(name)
        if not valid:
            errors.append(f"Невалидное имя пресета: {name}")

    # 2. Проверка filter_cfg
    filter_cfg = preset.get("filter_cfg")
    if not filter_cfg or not isinstance(filter_cfg, dict):
        errors.append("Отсутствует или невалидно поле 'filter_cfg' (должно быть dict)")
    else:
        # Проверка совместимости с proxy_query.py
        valid_keys = {
            "status", "type", "provider", "geo_country",
            "latency_range", "avg_latency_range", "flags", "exclude",
            "sort_by", "limit"
        }
        invalid_keys = set(filter_cfg.keys()) - valid_keys
        if invalid_keys:
            errors.append(f"filter_cfg содержит неизвестные ключи: {', '.join(invalid_keys)}")

        # Проверка типов значений
        if "status" in filter_cfg and not isinstance(filter_cfg["status"], list):
            errors.append("filter_cfg.status должен быть list")
        if "type" in filter_cfg and not isinstance(filter_cfg["type"], list):
            errors.append("filter_cfg.type должен быть list")
        if "geo_country" in filter_cfg and not isinstance(filter_cfg["geo_country"], list):
            errors.append("filter_cfg.geo_country должен быть list")
        if "latency_range" in filter_cfg:
            lr = filter_cfg["latency_range"]
            if not isinstance(lr, list) or len(lr) != 2:
                errors.append("filter_cfg.latency_range должен быть list из 2 элементов")
        if "sort_by" in filter_cfg and not isinstance(filter_cfg["sort_by"], str):
            errors.append("filter_cfg.sort_by должен быть str")

    # 3. Проверка row_range
    row_range = preset.get("row_range")
    if not row_range or not isinstance(row_range, list):
        errors.append("Отсутствует или невалидно поле 'row_range' (должно быть list)")
    else:
        if len(row_range) != 2:
            errors.append("row_range должен содержать ровно 2 элемента [start, end]")
        else:
            try:
                start = int(row_range[0])
                end = int(row_range[1])
                if start < 0:
                    errors.append("row_range[0] (start) должен быть >= 0")
                if end < start:
                    errors.append("row_range[1] (end) должен быть >= row_range[0]")
            except (ValueError, TypeError):
                errors.append("row_range должен содержать целые числа")

    # 4. Проверка опциональных полей (если присутствуют)
    if "description" in preset and not isinstance(preset["description"], str):
        errors.append("description должен быть str")

    if "purpose" in preset:
        if preset["purpose"] not in ("provider", "selector"):
            errors.append("purpose должен быть 'provider' или 'selector'")

    if "provider_options" in preset and not isinstance(preset["provider_options"], dict):
        errors.append("provider_options должен быть dict")

    if errors:
        return False, errors
    return True, []

# ============================================================================
# 📝 ГЕНЕРАЦИЯ ИМЕНИ ФАЙЛА
# ============================================================================

def generate_preset_filename(filter_cfg: Dict) -> str:
    """
    Генерирует человекочитаемое имя файла на основе фильтров.
    Формат: {countries}_{types}_{opts}_YYYYMMDD

    :param filter_cfg: Словарь фильтров (совместим с proxy_query.py).
    :return: Строка БЕЗ расширения (например, "us_vmess_udp_20260628").

    Логика:
    - Страны (geo_country): если >3 → "multi", иначе объединяем через "_"
    - Типы (type): если >3 → "multi", иначе объединяем через "_"
    - Опции (flags + другие): если >3 → "multi", иначе объединяем через "_"
    - Если нет фильтров → "custom"
    - Добавляет дату: _YYYYMMDD
    """
    parts = []

    # 1. Страны
    countries = filter_cfg.get("geo_country", [])
    if countries:
        if len(countries) > 3:
            parts.append("multi")
        else:
            parts.extend([c.lower() for c in countries])

    # 2. Типы
    types = filter_cfg.get("type", [])
    if types:
        if len(types) > 3:
            parts.append("multi")
        else:
            parts.extend([t.lower() for t in types])

    # 3. Опции (flags + status + provider)
    opts = []

    # Flags (udp, tls, tfo и т.д.)
    flags = filter_cfg.get("flags", {})
    if isinstance(flags, dict):
        for key, val in flags.items():
            if val is True:
                opts.append(key.lower())

    # Status (alive, dead)
    status = filter_cfg.get("status", [])
    if status:
        if len(status) > 3:
            opts.append("multi_status")
        else:
            opts.extend([s.lower() for s in status])

    # Provider
    provider = filter_cfg.get("provider", [])
    if provider:
        if len(provider) > 3:
            opts.append("multi_provider")
        else:
            opts.extend([p.lower() for p in provider])

    if opts:
        if len(opts) > 3:
            parts.append("multi")
        else:
            parts.extend(opts)

    # Если частей нет — используем "custom"
    if not parts:
        parts.append("custom")

    # Добавляем дату
    date_str = datetime.now().strftime("%Y%m%d")
    parts.append(date_str)

    # Объединяем через "_"
    filename = "_".join(parts)

    # Ограничиваем длину (макс. 100 символов)
    if len(filename) > 100:
        filename = filename[:100]

    return filename

# ============================================================================
# 🧪 МИКРО-ТЕСТ
# ============================================================================

if __name__ == "__main__":
    print("🧪 Тест preset_manager.py")
    print("=" * 60)

    # 1. Создание тестового пресета
    test_preset = {
        "name": "test_us_vmess",
        "description": "Тестовый пресет для проверки",
        "filter_cfg": {
            "status": ["alive"],
            "geo_country": ["US"],
            "type": ["vmess"],
            "latency_range": [0, 100],
            "sort_by": "latency"
        },
        "row_range": [0, 10],
        "purpose": "selector"
    }

    # 2. Валидация
    is_valid, errors = validate_preset(test_preset)
    print(f"✅ Валидация: {is_valid}")
    if errors:
        print(f"   Ошибки: {errors}")

    # 3. Сохранение
    ok, msg = save_preset(test_preset)
    print(f"💾 Сохранение: {ok} — {msg}")

    # 4. Список пресетов
    presets = list_presets()
    print(f"📋 Найдено пресетов: {len(presets)}")
    for p in presets[:3]:
        print(f"   • {p['name']} — {p['meta'].get('description', '')}")

    # 5. Загрузка
    loaded = load_preset("test_us_vmess")
    print(f"📖 Загрузка: {'✅' if loaded else '❌'}")

    # 6. Применение (если есть данные в БД)
    slugs = apply_preset("test_us_vmess")
    print(f"🎯 Применение: найдено {len(slugs)} нод")
    if slugs:
        print(f"   Первые 3: {slugs[:3]}")

    # 7. Генерация имени
    filename = generate_preset_filename(test_preset["filter_cfg"])
    print(f"📝 Сгенерированное имя: {filename}")

    # 8. Удаление
    ok, msg = delete_preset("test_us_vmess")
    print(f"🗑️ Удаление: {ok} — {msg}")

    print("\n✅ Тест завершён")
