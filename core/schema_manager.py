#!/usr/bin/env python3
"""
core/schema_manager.py v1.1.0 (Schema Manager + Provider Management)
✅ 🆕 v1.1.0: Миграция из provider_manager.py — list_providers(), load_provider_schema()
✅ 🆕 v1.0.0: Единый центр управления локальной схемой mihomo_schema.json
✅ ensure_local_schema() — создание/миграция локальной схемы из шаблона
✅ append_provider_section() — дописывание ключей провайдера в схему
✅ remove_provider_section() — удаление ключей провайдера из схемы
✅ sync_with_filesystem() — синхронизация схемы с providers/ и config.yaml
✅ allocate_provider_id() — поиск свободного блока ID для нового провайдера
✅ load_schema() — загрузка схемы с кэшированием
✅ reset_schema_cache() — принудительный сброс кэша
✅ Атомарная запись (.tmp → os.replace) везде
✅ Соблюдение SRP: полная изоляция управления схемой от UI и конфигов

Используется в:
- settings_manager.py (загрузка схемы для UI-фабрики)
- proxy_selector.py (интеграция с провайдерами)
- main_window.py (инициализация при старте)
"""
import os
import json
from pathlib import Path
from typing import Dict, Tuple, List, Optional, Any
from core.path_manager import get as get_path  # 🆕 v1.1.0

# ============================================================================
# 📂 КОНСТАНТЫ И ПУТИ
# ============================================================================

# Путь к локальной схеме (рабочий файл)
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "Sources" / "mihomo_schema.json"

# Путь к шаблону схемы (эталонный файл в git)
SCHEMA_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "Sources" / "mihomo_schema_template.json"

# Директория провайдеров Mihomo
PROVIDERS_DIR = Path.home() / ".config" / "mihomo" / "providers"

# Путь к основному конфигу Mihomo
MIHOMO_CONFIG = Path.home() / ".config" / "mihomo" / "config.yaml"

# Кэш для схемы, чтобы не читать файл при каждом вызове
_SCHEMA_CACHE: Optional[list] = None

# 🆕 v1.1.0: Путь к шаблону схемы провайдера (мигрировано из provider_manager.py)
PROVIDER_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "Sources" / "provider_schema.json"

# 🆕 v1.1.0: Кэш для схемы провайдера
_PROVIDER_SCHEMA_CACHE: Optional[list] = None

# ============================================================================
# 🛠️ ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================================

def _atomic_write_json(path: Path, data: Any) -> bool:
    """
    Атомарная запись JSON-файла (.tmp → os.replace).

    :param path: Путь к целевому файлу.
    :param data: Данные для записи (должны быть сериализуемы в JSON).
    :return: True при успехе, False при ошибке.
    """
    tmp_path = path.with_suffix(".tmp")
    try:
        tmp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        os.replace(str(tmp_path), str(path))
        return True
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return False

# ============================================================================
# 📖 ЗАГРУЗКА СХЕМЫ С КЭШИРОВАНИЕМ
# ============================================================================

def load_schema() -> list:
    """
    Загружает и кэширует схему настроек из локального mihomo_schema.json.

    Логика работы:
    1. Проверяет кэш _SCHEMA_CACHE
    2. Если кэш пуст → вызывает ensure_local_schema() для гарантии наличия файла
    3. Читает mihomo_schema.json
    4. Кэширует результат
    5. Возвращает список словарей

    :return: Список словарей схемы.
    """
    global _SCHEMA_CACHE

    if _SCHEMA_CACHE is not None:
        return _SCHEMA_CACHE

    # Гарантируем наличие локальной схемы перед чтением
    ensure_local_schema()

    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            _SCHEMA_CACHE = json.load(f)
    except Exception:
        _SCHEMA_CACHE = []

    return _SCHEMA_CACHE

def reset_schema_cache() -> None:
    """
    Принудительный сброс кэша схемы.
    Вызывается после записи в mihomo_schema.json.
    """
    global _SCHEMA_CACHE
    _SCHEMA_CACHE = None

# ============================================================================
# 🆕 v1.1.0: УПРАВЛЕНИЕ СПИСКОМ ПРОВАЙДЕРОВ (МИГРАЦИЯ ИЗ provider_manager.py)
# ============================================================================

def list_providers() -> List[Dict]:
    """
    🆕 v1.1.0: Сканирует providers/ и возвращает список провайдеров.
    Мигрировано из provider_manager.py.

    :return: Список словарей вида [{"name": str, "file": Path}].
    Возвращает [] при ошибке или отсутствии директории.
    """
    providers_dir = get_path("providers_dir")
    if not providers_dir or not providers_dir.is_dir():
        return []
    result = []
    try:
        for file_path in sorted(providers_dir.iterdir()):
            if file_path.suffix.lower() in (".yaml", ".yml") and file_path.is_file():
                result.append({"name": file_path.stem, "file": file_path})
    except Exception:
        return []
    return result

def list_provider_names() -> List[str]:
    """
    🆕 v1.1.0: Возвращает только имена провайдеров (без расширений).
    Мигрировано из provider_manager.py.

    :return: Список строк.
    """
    return [p["name"] for p in list_providers()]

def load_provider_schema() -> list:
    """
    🆕 v1.1.0: Загружает и кэширует шаблон схемы провайдера из provider_schema.json.
    Мигрировано из provider_manager.py.

    :return: Список словарей схемы.
    """
    global _PROVIDER_SCHEMA_CACHE
    if _PROVIDER_SCHEMA_CACHE is not None:
        return _PROVIDER_SCHEMA_CACHE
    if not PROVIDER_SCHEMA_PATH.exists():
        return []
    try:
        _PROVIDER_SCHEMA_CACHE = json.loads(PROVIDER_SCHEMA_PATH.read_text(encoding="utf-8"))
        return _PROVIDER_SCHEMA_CACHE
    except Exception:
        return []

def reset_provider_schema_cache() -> None:
    """
    🆕 v1.1.0: Принудительный сброс кэша схемы провайдера.
    Мигрировано из provider_manager.py.
    """
    global _PROVIDER_SCHEMA_CACHE
    _PROVIDER_SCHEMA_CACHE = None

# ============================================================================
# 🆕 ЛОКАЛЬНАЯ СХЕМА — СОЗДАНИЕ И МИГРАЦИЯ
# ============================================================================

def ensure_local_schema() -> bool:
    """
    Гарантирует наличие локальной схемы mihomo_schema.json.

    Логика работы:
    1. Если mihomo_schema.json отсутствует → копирует из mihomo_schema_template.json
    2. Если mihomo_schema.json существует → сравнивает с шаблоном, добавляет новые ключи (миграция)
    3. Ключи из локального файла, которых нет в шаблоне (провайдеры/кастом), сохраняются
    4. Ключи из шаблона, которых нет в локальном файле (новые настройки), добавляются
    5. Существующие записи в локальном файле не изменяются (сохраняются пользовательские метаданные)

    :return: True при успехе, False при ошибке.
    """
    # Если локальный файл уже существует — выполняем миграцию
    if SCHEMA_PATH.exists():
        return _migrate_local_schema()

    # Локальный файл отсутствует — создаём из шаблона
    if not SCHEMA_TEMPLATE_PATH.exists():
        return False

    try:
        # Копируем шаблон в локальный файл
        template_data = json.loads(SCHEMA_TEMPLATE_PATH.read_text(encoding="utf-8"))
        if not isinstance(template_data, list):
            return False

        # Атомарная запись
        return _atomic_write_json(SCHEMA_PATH, template_data)
    except Exception:
        return False

def _migrate_local_schema() -> bool:
    """
    Миграция локальной схемы — добавление новых ключей из шаблона.

    :return: True при успехе (или если миграция не нужна), False при ошибке.
    """
    if not SCHEMA_TEMPLATE_PATH.exists():
        return True  # Шаблона нет — нечего мигрировать

    try:
        # Читаем локальный файл и шаблон
        local_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        template_schema = json.loads(SCHEMA_TEMPLATE_PATH.read_text(encoding="utf-8"))

        if not isinstance(local_schema, list) or not isinstance(template_schema, list):
            return False

        # Создаём множество существующих ключей в локальном файле
        local_keys = {item.get("key") for item in local_schema if item.get("key")}

        # Находим ключи из шаблона, которых нет в локальном файле
        new_items = [
            item for item in template_schema
            if item.get("key") and item["key"] not in local_keys
        ]

        # Если новых ключей нет — миграция не нужна
        if not new_items:
            return True

        # Добавляем новые ключи в локальный файл
        local_schema.extend(new_items)

        # Сортировка по id для сохранения порядка
        local_schema.sort(key=lambda x: x.get("id", 9999))

        # Атомарная запись
        return _atomic_write_json(SCHEMA_PATH, local_schema)
    except Exception:
        return False

# ============================================================================
# 🆕 УПРАВЛЕНИЕ СЕКЦИЯМИ ПРОВАЙДЕРОВ
# ============================================================================

def append_provider_section(provider_name: str, base_id: int) -> Tuple[bool, str]:
    """
    Добавляет ключи провайдера в локальную схему mihomo_schema.json.

    :param provider_name: Имя провайдера (без расширения).
    :param base_id: Базовый ID для ключей провайдера (должен быть >= 10000).
    :return: Кортеж (Успех: bool, Сообщение: str).

    Логика работы:
    1. Проверяет, нет ли уже провайдера с таким именем в схеме (по полю group)
    2. Проверяет, нет ли конфликтов ID в диапазоне [base_id, base_id+100)
    3. Читает шаблон провайдера из provider_schema.json
    4. Подставляет provider_name вместо {name} в key, label, group, tooltip
    5. Присваивает ID: base_id + item["id"] для каждого ключа
    6. Дописывает ключи в локальную схему
    7. Атомарная запись (.tmp → os.replace)
    8. Сбрасывает кэш схемы
    """
    # Валидация входных данных
    if not provider_name or "/" in provider_name or "\\" in provider_name or ".." in provider_name:
        return False, "❌ Некорректное имя провайдера"

    if base_id < 201:
        return False, "❌ base_id должен быть >= 201"

    # Проверяем наличие локальной схемы
    if not SCHEMA_PATH.exists():
        if not ensure_local_schema():
            return False, "❌ Не удалось создать локальную схему"

    try:
        # Читаем локальную схему
        local_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        if not isinstance(local_schema, list):
            return False, "❌ Локальная схема повреждена"

        # Проверяем, нет ли уже провайдера с таким именем
        provider_group = f"📦 {provider_name}"
        for item in local_schema:
            if item.get("group") == provider_group:
                return False, f"⚠️ Провайдер '{provider_name}' уже есть в схеме"

        # Проверяем конфликты ID
        existing_ids = {item.get("id") for item in local_schema if item.get("id")}
        for offset in range(10):  # 🆕 v1.2.0: Резервируем 10 ID на провайдера
            check_id = base_id + offset
            if check_id in existing_ids:
                return False, f"❌ Конфликт ID: {check_id} уже используется"

        # Загружаем шаблон провайдера
        # 🆕 v1.1.0: load_provider_schema() теперь локальная функция
        provider_template = load_provider_schema()
        if not provider_template:
            return False, "❌ Шаблон провайдера не найден"

        # Генерируем ключи провайдера
        new_items = []
        for item in provider_template:
            new_item = item.copy()

            # Подставляем имя провайдера
            new_item["id"] = base_id + item.get("id", 0)
            new_item["key"] = item.get("key", "").replace("{name}", provider_name)
            new_item["label"] = item.get("label", "").replace("{name}", provider_name)
            new_item["group"] = provider_group

            if "tooltip" in new_item:
                new_item["tooltip"] = new_item["tooltip"].replace("{name}", provider_name)

            new_items.append(new_item)

        # Добавляем ключи в локальную схему
        local_schema.extend(new_items)

        # Сортировка по id
        local_schema.sort(key=lambda x: x.get("id", 9999))

        # Атомарная запись
        if not _atomic_write_json(SCHEMA_PATH, local_schema):
            return False, "❌ Ошибка записи локальной схемы"

        # Сброс кэша
        reset_schema_cache()

        return True, f"✅ Провайдер '{provider_name}' добавлен в схему (ID: {base_id}-{base_id+9})"
    except Exception as e:
        return False, f"❌ Ошибка добавления провайдера: {str(e)}"

def remove_provider_section(provider_name: str) -> Tuple[bool, str]:
    """
    Удаляет ключи провайдера из локальной схемы mihomo_schema.json.

    :param provider_name: Имя провайдера (без расширения).
    :return: Кортеж (Успех: bool, Сообщение: str).

    Логика работы:
    1. Читает локальную схему
    2. Находит все ключи с group == f"📦 {provider_name}"
    3. Удаляет их из схемы
    4. Атомарная запись
    5. Сбрасывает кэш
    """
    # Валидация имени
    if not provider_name or "/" in provider_name or "\\" in provider_name or ".." in provider_name:
        return False, "❌ Некорректное имя провайдера"

    if not SCHEMA_PATH.exists():
        return False, "❌ Локальная схема не найдена"

    try:
        # Читаем локальную схему
        local_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        if not isinstance(local_schema, list):
            return False, "❌ Локальная схема повреждена"

        # Находим все ключи провайдера
        provider_group = f"📦 {provider_name}"
        original_count = len(local_schema)

        # Фильтруем: оставляем только те, у которых group != provider_group
        local_schema = [
            item for item in local_schema
            if item.get("group") != provider_group
        ]

        removed_count = original_count - len(local_schema)
        if removed_count == 0:
            return False, f"⚠️ Провайдер '{provider_name}' не найден в схеме"

        # Атомарная запись
        if not _atomic_write_json(SCHEMA_PATH, local_schema):
            return False, "❌ Ошибка записи локальной схемы"

        # Сброс кэша
        reset_schema_cache()

        return True, f"✅ Провайдер '{provider_name}' удалён из схемы ({removed_count} ключей)"
    except Exception as e:
        return False, f"❌ Ошибка удаления провайдера: {str(e)}"

# ============================================================================
# 🆕 АВТОМАТИЧЕСКОЕ РАСПРЕДЕЛЕНИЕ ID
# ============================================================================

def allocate_provider_id() -> int:
    """
    Находит свободный блок ID для нового провайдера.
    :return: int — базовый ID для нового провайдера (>= 201, кратный 10).
    🆕 v1.2.0: Новый диапазон — 201+, шаг 10 (по 10 ID на провайдера).
    Плоские ключи занимают 10-199, провайдеры стартуют с 201.
    """
    schema = load_schema()
    occupied_bases = set()
    for item in schema:
        item_id = item.get("id")
        if item_id is not None and item_id >= 201:
            # 🆕 ФИКС: Правильная формула для вычисления начала блока
            # 201-210 → 201, 211-220 → 211, 221-230 → 221
            base = ((item_id - 1) // 10) * 10 + 1
            occupied_bases.add(base)
    candidate = 201
    while candidate in occupied_bases:
        candidate += 10
    return candidate

# ============================================================================
# 🆕 СИНХРОНИЗАЦИЯ С ФАЙЛОВОЙ СИСТЕМОЙ
# ============================================================================

def sync_with_filesystem() -> Dict[str, List[str]]:
    """
    Синхронизирует локальную схему с файловой системой провайдеров.

    :return: Словарь с отчётом: {"added": [...], "removed": [...], "unchanged": [...]}

    Логика работы:
    1. Читает список YAML из providers/ (через локальную list_providers())
    2. Читает proxy-providers из config.yaml (через config_manager.get_config()))
    3. Читает текущие секции провайдеров из схемы (по полю group)
    4. Для каждого провайдера без секции в схеме:
       - Вызывает allocate_provider_id() для получения свободного блока
       - Вызывает append_provider_section() для дописывания
        (блок ID: 201+, по 10 на провайдера)
    5. Возвращает отчёт о синхронизации
    """
    report = {"added": [], "removed": [], "unchanged": []}

    try:
        # 1. Получаем список провайдеров из файловой системы
        # 🆕 v1.1.0: list_providers() теперь локальная функция
        fs_providers = {p["name"] for p in list_providers()}

        # 2. Получаем список провайдеров из config.yaml
        from core.config_manager import get_config
        config = get_config()
        config_providers = set()
        proxy_providers = config.get("proxy-providers", {})
        if isinstance(proxy_providers, dict):
            config_providers = set(proxy_providers.keys())

        # 3. Получаем список провайдеров из схемы
        schema = load_schema()
        schema_providers = set()
        for item in schema:
            group = item.get("group", "")
            if group.startswith("📦 "):
                provider_name = group[3:]  # Убираем "📦 "
                schema_providers.add(provider_name)

        # 4. Объединяем списки из FS и config (источник истины — их объединение)
        all_providers = fs_providers | config_providers

        # 5. Добавляем недостающих провайдеров в схему
        for provider_name in sorted(all_providers):
            if provider_name not in schema_providers:
                base_id = allocate_provider_id()
                success, msg = append_provider_section(provider_name, base_id)
                if success:
                    report["added"].append(provider_name)
                else:
                    # Логируем ошибку, но не прерываем синхронизацию
                    pass

        # 6. Фиксируем неизменных провайдеров
        for provider_name in sorted(schema_providers):
            if provider_name in all_providers:
                report["unchanged"].append(provider_name)

        # 7. Удаляем провайдеров из схемы, которых нет в FS и config
        # (Опционально — можно закомментировать, если не нужно автоматическое удаление)
        for provider_name in sorted(schema_providers):
            if provider_name not in all_providers:
                success, msg = remove_provider_section(provider_name)
                if success:
                    report["removed"].append(provider_name)

        return report
    except Exception as e:
        return {"added": [], "removed": [], "unchanged": [], "error": str(e)}

# ============================================================================
# 🧪 МИКРО-ТЕСТ
# ============================================================================

if __name__ == "__main__":
    print("🧪 Тест schema_manager.py")
    print("=" * 60)

    # 1. Загрузка схемы
    schema = load_schema()
    print(f"📖 Загружено ключей схемы: {len(schema)}")

    # 2. Проверка ensure_local_schema
    ok = ensure_local_schema()
    print(f"✅ ensure_local_schema(): {ok}")

    # 3. Распределение ID
    base_id = allocate_provider_id()
    print(f"🔢 Свободный блок ID: {base_id}")

    # 4. Синхронизация с файловой системой
    report = sync_with_filesystem()
    print(f"🔄 Синхронизация:")
    print(f"   Добавлено: {report.get('added', [])}")
    print(f"   Удалено: {report.get('removed', [])}")
    print(f"   Неизменных: {len(report.get('unchanged', []))}")

    if "error" in report:
        print(f"   ⚠️ Ошибка: {report['error']}")

    # 5. Проверка кэша
    schema_after = load_schema()
    print(f"📖 Ключей после синхронизации: {len(schema_after)}")

    print("\n✅ Тест завершён")
