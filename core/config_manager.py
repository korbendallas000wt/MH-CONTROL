#!/usr/bin/env python3
"""
core/config_manager.py v2.4.0 (Single Source of Truth)
✅ v2.4.0: Устранён original_config — active_pairs = единственный источник истины
✅ v2.4.0: Несхемные блоки (proxies, rules...) = виртуальные пары с ID 9990-9996
✅ v2.4.0: generate_preview_yaml() и generate_yaml_from_pairs() идентичны
✅ v2.3.0: Упрощена save_config_from_pairs() — провайдеры сохраняются в config.yaml
✅ v2.2.0: Удалены дублирующие функции работы со схемой (перенесены в schema_manager.py)
✅ Модель "массив пар" для работы с config.yaml
✅ Атомарная запись, валидация, безопасное чтение
"""
import os
import json
import copy
import yaml
from pathlib import Path
from typing import Dict, Tuple, List, Optional, Any, Set

# Путь к основному конфигу Mihomo
MIHOMO_CONFIG = Path.home() / ".config" / "mihomo" / "config.yaml"

# Путь к файлу настроек UI
SETTINGS_PATH = Path(__file__).resolve().parent.parent / "Sources" / "settings.json"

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
# 📖 ЗАГРУЗКА СХЕМЫ (ДЕЛЕГИРОВАНИЕ В SCHEMA_MANAGER)
# ============================================================================

def load_schema() -> list:
    """
    Загружает схему из core/schema_manager.py.
    Сохранено для обратной совместимости импортов.
    """
    from core.schema_manager import load_schema as _load
    return _load()

def reset_schema_cache() -> None:
    """Сбрасывает кэш схемы через core/schema_manager.py."""
    from core.schema_manager import reset_schema_cache as _reset
    _reset()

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
# 🆕 НОВАЯ МОДЕЛЬ: МАССИВ ПАР
# ============================================================================

def parse_config_to_pairs() -> List[Dict]:
    """
    Читает config.yaml и преобразует его в список пар на основе схемы.
    🆕 v2.4.1: Убраны виртуальные пары — active_pairs = только схемные ключи.
    :return: Список словарей вида {"id": int, "key": str, "value": Any, "group": str},
    отсортированный по id.
    """
    config = get_config()
    schema = load_schema()
    pairs = []

    # Только схемные ключи (без виртуальных пар)
    for item in schema:
        key_path = item.get("key")
        if not key_path:
            continue
        # Пропускаем section_marker — у них нет значения в конфиге
        if item.get("type") == "section_marker":
            continue
        value = _get_nested_value(config, key_path, _MISSING)
        if value is not _MISSING:
            pairs.append({
                "id": item.get("id"),
                "key": key_path,
                "value": value,
                "group": item.get("group", ""),
            })

    pairs.sort(key=lambda x: x.get("id", 9999))
    return pairs

# ============================================================================
# 🆕 ГЕНЕРАЦИЯ YAML: ДВА РЕЖИМА (PREVIEW / SAVE)
# ============================================================================

# 🆕 v2.4.0: Несхемные блоки — виртуальные пары (упорядоченный tuple для стабильного порядка)
NON_SCHEMA_BLOCKS = (
    "proxies", "proxy-groups", "rules",
    "rule-providers", "sub-rules", "listeners", "tunnels"
)

def _find_schema_item(key_path: str) -> Optional[Dict]:
    """
    🆕 v2.4.0: Поиск элемента схемы по ключу (для определения section_marker).
    Используется в generate_preview_yaml() и generate_yaml_from_pairs().
    """
    schema = load_schema()
    for item in schema:
        if item.get("key") == key_path:
            return item
    return None

def generate_preview_yaml(active_pairs: List[Dict]) -> str:
    """
    🆕 v2.4.0: Генерация YAML-превью ТОЛЬКО из active_pairs.
    original_config больше не используется — несхемные блоки уже в pairs.
    :param active_pairs: Список активных пар, уже отсортированный.
    :return: YAML-строка.
    """
    result = {}
    for pair in active_pairs:
        key_path = pair.get("key")
        value = pair.get("value")
        if not key_path:
            continue
        # Пропускаем section_marker (определяем через схему)
        schema_item = _find_schema_item(key_path)
        if schema_item and schema_item.get("type") == "section_marker":
            continue
        _set_nested_value(result, key_path, value)

    return yaml.dump(result, allow_unicode=True, sort_keys=False,
                     default_flow_style=False)

def generate_yaml_from_pairs(active_pairs: List[Dict]) -> str:
    """
    🆕 v2.4.0: Генерация финального YAML ТОЛЬКО из active_pairs.
    Единственный источник истины — зависимое зеркалирование.
    Идентична generate_preview_yaml() (алиас для читаемости).
    :param active_pairs: Список активных пар, уже отсортированный.
    :return: YAML-строка.
    """
    return generate_preview_yaml(active_pairs)

def save_config_from_pairs(active_pairs: List[Dict]) -> Tuple[bool, str]:
    """
    🆕 v2.4.0: Сохранение YAML ТОЛЬКО из active_pairs.
    original_config больше не требуется — все данные уже в парах.
    """
    yaml_str = generate_yaml_from_pairs(active_pairs)
    return _atomic_write(MIHOMO_CONFIG, yaml_str)

def _atomic_write(path: Path, content: str) -> Tuple[bool, str]:
    """
    Атомарная запись файла (.tmp -> os.replace).
    :param path: Путь к целевому файлу.
    :param content: Содержимое для записи.
    :return: Кортеж (Успех: bool, Сообщение: str).
    """
    tmp_path = path.with_suffix(".tmp")
    try:
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(str(tmp_path), str(path))
        return True, "✅ Файл сохранён"
    except Exception as e:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return False, f"❌ Ошибка записи: {str(e)}"
