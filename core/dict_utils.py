#!/usr/bin/env python3
"""
core/dict_utils.py v1.0.0
Универсальные утилиты для работы с вложенными словарями.
✅ Перенесено из config_manager.py и gui_utils.py
✅ Единый источник истины для операций с точечными путями (key_path)
✅ Sentinel-объект для различения "ключ отсутствует" и "значение None"
"""
from typing import Any

# Sentinel-объект для различения "ключ отсутствует" и "ключ есть, но значение None"
_MISSING = object()


def get_nested_value(d: dict, key_path: str, default: Any) -> Any:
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


def set_nested_value(d: dict, key_path: str, value: Any) -> None:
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


def remove_nested_key(d: dict, key_path: str) -> None:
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


def key_exists(d: dict, key_path: str) -> bool:
    """
    Проверяет существование ключа по точечному пути.
    Обёртка над get_nested_value() с sentinel-объектом.
    """
    return get_nested_value(d, key_path, _MISSING) is not _MISSING
