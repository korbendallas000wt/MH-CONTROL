#!/usr/bin/env python3
"""
core/config_manager.py v2.0.2 (Preview/Save Separation)
Единый центр управления конфигурационными файлами MH-CONTROL.
✅ 🆕 Разделение режимов генерации YAML:
   - generate_preview_yaml() — чистое превью ТОЛЬКО из active_pairs (порядок id)
   - generate_yaml_from_pairs() — финальное сохранение с несхемными блоками
✅ Создание виртуальных пар с дефолтными значениями для отсутствующих, но активных ключей.
✅ Новая модель работы с конфигом: "массив пар" вместо сложного маппинга.
✅ Чтение config.yaml и преобразование в список пар {id, key, value, group}.
✅ Генерация YAML из активных пар с сохранением несхемных блоков (proxies, rules).
✅ Атомарная запись (.tmp -> os.replace).
✅ Валидация конфигурации для перехвата ошибок ручного редактирования.
✅ Безопасное чтение и атомарное обновление Sources/settings.json.
✅ Соблюдение SRP: полная изоляция файловой логики от UI.
"""
import os
import json
import copy
import yaml
from pathlib import Path
from typing import Dict, Tuple, List, Optional, Any, Set

# Путь к основному конфигу Mihomo
MIHOMO_CONFIG = Path.home() / ".config" / "mihomo" / "config.yaml"
# Путь к файлу схемы конфигурации
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "Sources" / "mihomo_schema.json"
# Путь к файлу настроек UI
SETTINGS_PATH = Path(__file__).resolve().parent.parent / "Sources" / "settings.json"

# Кэш для схемы, чтобы не читать файл при каждом вызове
_SCHEMA_CACHE: Optional[list] = None
# Sentinel-объект для различения "ключ отсутствует" и "ключ есть, но значение None"
_MISSING = object()


# ============================================================================
# 🛠️ ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ДЛЯ РАБОТЫ С ВЛОЖЕННЫМИ КЛЮЧАМИ
# ============================================================================

def _get_nested_value(d: dict, key_path: str, default: Any) -> Any:
    """
    Безопасно извлекает значение из вложенного словаря по точечному пути.
    Например: "tun.enable" -> d["tun"]["enable"].
    Возвращает default, если путь не существует.
    """
    keys = key_path.split('.')
    current = d
    for k in keys:
        if isinstance(current, dict) and k in current:
            current = current[k]
        else:
            return default
    return current


def _set_nested_value(d: dict, key_path: str, value: Any) -> None:
    """
    Рекурсивно устанавливает значение во вложенном словаре по точечному пути.
    Создаёт промежуточные словари при необходимости.
    """
    keys = key_path.split('.')
    current = d
    for k in keys[:-1]:
        if k not in current or not isinstance(current[k], dict):
            current[k] = {}
        current = current[k]
    current[keys[-1]] = value


def _remove_nested_key(d: dict, key_path: str) -> None:
    """
    Удаляет ключ из вложенного словаря по точечному пути.
    Если родительский словарь становится пустым — удаляет и его.
    """
    keys = key_path.split('.')
    current = d
    for k in keys[:-1]:
        if isinstance(current, dict) and k in current:
            current = current[k]
        else:
            return
    if isinstance(current, dict):
        current.pop(keys[-1], None)


# ============================================================================
# 📖 ЗАГРУЗКА СХЕМЫ И НАСТРОЕК UI
# ============================================================================

def load_schema() -> list:
    """
    Загружает и кэширует схему конфигурации из mihomo_schema.json.
    :return: Список словарей, описывающих поля конфигурации.
    """
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is not None:
        return _SCHEMA_CACHE
    if not SCHEMA_PATH.exists():
        return []
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            _SCHEMA_CACHE = json.load(f)
        return _SCHEMA_CACHE
    except Exception:
        return []


def get_ui_settings() -> Dict:
    """
    Безопасно читает настройки UI из settings.json.
    :return: Словарь настроек или дефолтный, если файл отсутствует/поврежден.
    """
    default_settings = {"active_setting_ids": []}
    if not SETTINGS_PATH.exists():
        return default_settings
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            settings = json.load(f)
        return settings if isinstance(settings, dict) else default_settings
    except Exception:
        return default_settings


def save_ui_settings(patch: Dict) -> bool:
    """
    Атомарно обновляет настройки UI в settings.json.
    :param patch: Словарь с обновляемыми ключами (например, {"active_setting_ids": [10, 11]}).
    :return: True при успехе, False при ошибке.
    """
    tmp_path = None
    try:
        current_settings = get_ui_settings()
        current_settings.update(patch)
        tmp_path = SETTINGS_PATH.with_suffix(".tmp")
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(current_settings, f, indent=2, ensure_ascii=False)
        os.replace(str(tmp_path), str(SETTINGS_PATH))
        return True
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return False


# ============================================================================
# 📖 ЧТЕНИЕ КОНФИГА
# ============================================================================

def get_config() -> Dict:
    """
    Читает текущий config.yaml.
    :return: Словарь конфигурации или пустой словарь, если файл отсутствует/поврежден.
    """
    if not MIHOMO_CONFIG.exists():
        return {}
    try:
        with open(MIHOMO_CONFIG, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


# ============================================================================
# 🛡️ ВАЛИДАЦИЯ КОНФИГА
# ============================================================================

def validate_config(config: Dict) -> Tuple[bool, List[str]]:
    """
    Валидирует ключевые поля конфигурации Mihomo на корректность типов и значений.
    Не падает при отсутствии ключей (использует .get()).
    :param config: Словарь конфигурации для проверки.
    :return: Кортеж (is_valid: bool, errors: List[str]).
    """
    errors = []

    mode = config.get("mode")
    if mode is not None:
        if not isinstance(mode, str) or mode not in ["rule", "global", "direct"]:
            errors.append(f"Неверное значение 'mode': '{mode}'. Ожидалось: 'rule', 'global' или 'direct'.")

    allow_lan = config.get("allow-lan")
    if allow_lan is not None and not isinstance(allow_lan, bool):
        errors.append(f"Поле 'allow-lan' должно быть типа bool, получено: {type(allow_lan).__name__}.")

    ipv6 = config.get("ipv6")
    if ipv6 is not None and not isinstance(ipv6, bool):
        errors.append(f"Поле 'ipv6' должно быть типа bool, получено: {type(ipv6).__name__}.")

    port = config.get("port")
    if port is not None:
        if not isinstance(port, int) or not (1 <= port <= 65535):
            errors.append(f"Неверное значение 'port': {port}. Ожидалось целое число от 1 до 65535.")

    mixed_port = config.get("mixed-port")
    if mixed_port is not None:
        if not isinstance(mixed_port, int) or not (1 <= mixed_port <= 65535):
            errors.append(f"Неверное значение 'mixed-port': {mixed_port}. Ожидалось целое число от 1 до 65535.")

    tun = config.get("tun")
    if tun is not None:
        if not isinstance(tun, dict):
            errors.append("Поле 'tun' должно быть словарём (dict).")
        else:
            tun_enable = tun.get("enable")
            if tun_enable is not None and not isinstance(tun_enable, bool):
                errors.append(f"Поле 'tun.enable' должно быть типа bool, получено: {type(tun_enable).__name__}.")
            tun_auto_route = tun.get("auto-route")
            if tun_auto_route is not None and not isinstance(tun_auto_route, bool):
                errors.append(f"Поле 'tun.auto-route' должно быть типа bool, получено: {type(tun_auto_route).__name__}.")
            tun_stack = tun.get("stack")
            if tun_stack is not None and tun_stack not in ["gvisor", "system", "mixed"]:
                errors.append(f"Неверное значение 'tun.stack': '{tun_stack}'. Ожидалось: 'gvisor', 'system' или 'mixed'.")

    dns = config.get("dns")
    if dns is not None:
        if not isinstance(dns, dict):
            errors.append("Поле 'dns' должно быть словарём (dict).")
        else:
            dns_enable = dns.get("enable")
            if dns_enable is not None and not isinstance(dns_enable, bool):
                errors.append(f"Поле 'dns.enable' должно быть типа bool, получено: {type(dns_enable).__name__}.")

    if errors:
        return False, errors
    return True, []


# ============================================================================
# 🔍 ПОЛУЧЕНИЕ КЛЮЧЕЙ ДЛЯ ГРУППЫ (для подсветки секции в UI)
# ============================================================================

def get_keys_for_group(group_name: str, schema: list) -> List[str]:
    """
    Возвращает список всех полей key (включая вложенные, напр. "tun.enable"),
    принадлежащих указанной группе UI.
    :param group_name: Название группы (например, "🛡️ TUN Адаптер").
    :param schema: Список словарей схемы (результат load_schema()).
    :return: Список строк с именами ключей.
    """
    return [item["key"] for item in schema if item.get("group") == group_name]


# ============================================================================
# 🆕 ВИРТУАЛЬНЫЕ ПАРЫ ДЛЯ ОТСУТСТВУЮЩИХ КЛЮЧЕЙ
# ============================================================================

def create_virtual_pairs_for_missing_keys(active_setting_ids: Set, all_pairs: List[Dict], schema: list) -> List[Dict]:
    """
    Создаёт виртуальные пары с дефолтными значениями для ключей из схемы, которые:
    1. Присутствуют в active_setting_ids (пользователь выбрал их в диалоге).
    2. Отсутствуют в all_pairs (их нет в реальном конфиге).
    :param active_setting_ids: Множество ID активных настроек.
    :param all_pairs: Список пар, извлечённых из текущего config.yaml.
    :param schema: Список словарей схемы.
    :return: Список виртуальных пар с дефолтными значениями.
    """
    existing_keys = {p["key"] for p in all_pairs if "key" in p}
    virtual_pairs = []

    for item in schema:
        item_id = item.get("id")
        item_key = item.get("key")
        if not item_id or not item_key:
            continue
        # Если ключ активен, но отсутствует в файле -> создаём виртуальную пару
        if item_id in active_setting_ids and item_key not in existing_keys:
            virtual_pairs.append({
                "id": item_id,
                "key": item_key,
                "value": item.get("default"),
                "group": item.get("group", "")
            })

    return virtual_pairs


# ============================================================================
# 🆕 НОВАЯ МОДЕЛЬ: МАССИВ ПАР
# ============================================================================

def parse_config_to_pairs() -> List[Dict]:
    """
    Читает config.yaml и преобразует его в список пар на основе схемы.
    Для каждого элемента схемы проверяет наличие ключа в конфиге
    (поддерживая точечную нотацию: "tun.enable" → config["tun"]["enable"]).
    :return: Список словарей вида {"id": int, "key": str, "value": Any, "group": str},
             отсортированный по id.
    """
    config = get_config()
    schema = load_schema()
    pairs = []

    for item in schema:
        key_path = item.get("key")
        if not key_path:
            continue
        value = _get_nested_value(config, key_path, _MISSING)
        if value is not _MISSING:
            pairs.append({
                "id": item.get("id"),
                "key": key_path,
                "value": value,
                "group": item.get("group", "")
            })

    # Сортировка по id для строгого порядка
    pairs.sort(key=lambda x: x.get("id", 9999))
    return pairs


# ============================================================================
# 🆕 ГЕНЕРАЦИЯ YAML: ДВА РЕЖИМА (PREVIEW / SAVE)
# ============================================================================

# Несхемные блоки, которые НЕ управляются через UI, но сохраняются из original_config
NON_SCHEMA_BLOCKS = {
    "proxies", "proxy-groups", "proxy-providers",
    "rules", "rule-providers", "sub-rules",
    "listeners", "tunnels"
}


def generate_preview_yaml(active_pairs: List[Dict]) -> str:
    """
    Превью СТРОГО из active_pairs в порядке их следования.
    Порядок определяется вызывающим кодом (обычно — по id).
    Полностью игнорирует original_config — никаких несхемных блоков.
    Пропускает section_marker (они не являются реальными ключами YAML).

    :param active_pairs: Список активных пар, уже отсортированный.
    :return: YAML-строка.
    """
    result = {}
    for pair in active_pairs:
        key_path = pair.get("key")
        value = pair.get("value")
        if not key_path:
            continue
        # Пропускаем маркеры секций — они не записываются в YAML
        if pair.get("_is_section_marker"):
            continue
        _set_nested_value(result, key_path, value)

    return yaml.dump(result, allow_unicode=True, sort_keys=False, default_flow_style=False)


def generate_yaml_from_pairs(active_pairs: List[Dict], original_config: Dict) -> str:
    """
    Сохранение: скаляры из active_pairs в порядке их следования,
    несхемные блоки из original_config в исходном порядке.

    :param active_pairs: Список активных пар, уже отсортированный.
    :param original_config: Полный словарь конфигурации из файла.
    :return: YAML-строка.
    """
    result = {}

    # 1. Скалярная часть из active_pairs
    for pair in active_pairs:
        key_path = pair.get("key")
        value = pair.get("value")
        if not key_path:
            continue
        if pair.get("_is_section_marker"):
            continue
        _set_nested_value(result, key_path, value)

    # 2. Несхемные блоки из original_config в исходном порядке
    for key, value in original_config.items():
        if key in NON_SCHEMA_BLOCKS:
            result[key] = value

    return yaml.dump(result, allow_unicode=True, sort_keys=False, default_flow_style=False)


def save_config_from_pairs(active_pairs: List[Dict], original_config: Dict) -> Tuple[bool, str]:
    """
    Сохраняет конфигурацию из списка активных пар в config.yaml.
    Выполняет атомарную запись (.tmp -> os.replace).

    :param active_pairs: Список активных пар.
    :param original_config: Полный словарь конфигурации из файла.
    :return: Кортеж (Успех: bool, Сообщение: str).
    """
    tmp_path = None
    try:
        yaml_str = generate_yaml_from_pairs(active_pairs, original_config)
        tmp_path = MIHOMO_CONFIG.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(yaml_str)
        os.replace(str(tmp_path), str(MIHOMO_CONFIG))
        return True, "✅ Успешно сохранено"
    except Exception as e:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return False, f"❌ Ошибка: {str(e)}"
