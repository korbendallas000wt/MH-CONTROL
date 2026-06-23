#!/usr/bin/env python3
"""
core/mihomo_api.py v1.4.1
Единый клиент для взаимодействия с API Mihomo.
✅ Добавлен метод update_config для горячей перезагрузки настроек через API.
✅ Добавлены методы для построения карты провайдеров и физического удаления нод из YAML.
✅ Поддержка GET, PUT, DELETE с retry-логикой и обработкой 5xx.
✅ Импорт IGNORE_NAMES для фильтрации служебных нод.
✅ ФИКС: Добавлена поддержка прямого запуска через python core/mihomo_api.py
"""
import sys
import os
import socket
import time
import yaml
import requests
from typing import Optional, Dict, List, Set, Tuple
from pathlib import Path
from PyQt6.QtCore import QThread

# 🔧 ФИКС: Добавляем корень проекта в sys.path для корректной работы при прямом запуске
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

from core.proxy_utils import IGNORE_NAMES
from core.path_manager import get as get_path


class MihomoClient:
    """Клиент для взаимодействия с локальным API Mihomo (порт 9090)."""
    API_BASE = "http://127.0.0.1:9090"
    HEADERS = {}  # Здесь позже можно добавить Bearer токен, если включена аутентификация

    @classmethod
    def _req(cls, method: str, ep: str, params: dict = None, json_data: dict = None, retries: int = 2, timeout: float = 3.0) -> Optional[requests.Response]:
        """
        Универсальный метод запроса с повторными попытками.
        """
        url = f"{cls.API_BASE}{ep}"
        proxies = {"http": None, "https": None}

        for i in range(retries + 1):
            try:
                if method == "GET":
                    r = requests.get(url, headers=cls.HEADERS, params=params, proxies=proxies, timeout=timeout)
                elif method == "PUT":
                    r = requests.put(url, headers=cls.HEADERS, json=json_data, proxies=proxies, timeout=timeout)
                elif method == "DELETE":
                    r = requests.delete(url, headers=cls.HEADERS, proxies=proxies, timeout=timeout)
                else:
                    raise ValueError(f"Unsupported HTTP method: {method}")

                # Для GET ожидаем 200, для PUT/DELETE допустимы 200 или 204 (No Content)
                success_codes = (200, 204) if method in ("PUT", "DELETE") else (200,)

                if r.status_code in success_codes:
                    return r

                # Обработка ошибок сервера (5xx) с повторной попыткой
                if 500 <= r.status_code < 600 and i < retries:
                    time.sleep(0.5)
                    continue

                return r
            except requests.RequestException:
                if i < retries:
                    time.sleep(0.5)
                    continue
                return None
        return None

    # --- 🆕 Методы управления провайдерами и файлами ---

    @classmethod
    def get_active_providers_map(cls) -> dict:
        """
        Строит обратный словарь маппинга: { "slug_1": ["provider_A", "provider_B"], ... }.
        Использует существующий get_providers() для обхода всех провайдеров и их нод.
        """
        providers_data = cls.get_providers()
        slug_map = {}

        if not providers_data:
            return slug_map

        for prov_name, prov_info in providers_data.items():
            # Прокси могут лежать в поле 'proxies' или 'all'
            proxies_list = prov_info.get("proxies") or prov_info.get("all") or []
            for p in proxies_list:
                if isinstance(p, dict):
                    slug = p.get("name")
                else:
                    slug = str(p)  # На случай, если в списке просто строки с именами

                if slug:
                    if slug not in slug_map:
                        slug_map[slug] = []
                    if prov_name not in slug_map[slug]:
                        slug_map[slug].append(prov_name)

        return slug_map

    @classmethod
    def remove_proxy_from_yaml(cls, provider_name: str, slug: str) -> bool:
        """
        Физическое удаление ноды из локального YAML-файла провайдера.
        Ищет {provider_name}.yaml или .yml в директории providers, фильтрует список proxies
        и атомарно сохраняет файл (.tmp -> os.replace).
        """
        try:
            providers_dir = get_path("providers_dir")
            if not providers_dir.is_dir():
                return False

            # Ищем файл с расширением .yaml или .yml
            yaml_path = providers_dir / f"{provider_name}.yaml"
            yml_path = providers_dir / f"{provider_name}.yml"

            target_path = None
            if yaml_path.exists():
                target_path = yaml_path
            elif yml_path.exists():
                target_path = yml_path
            else:
                return False  # Файл провайдера не найден

            # Чтение YAML
            with open(target_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)

            # Валидация структуры
            if not isinstance(data, dict) or "proxies" not in data or not isinstance(data["proxies"], list):
                return False

            original_len = len(data["proxies"])

            # Фильтрация: оставляем только те прокси, имя которых не совпадает с slug
            new_proxies = [
                p for p in data["proxies"]
                if isinstance(p, dict) and p.get("name") != slug
            ]

            # Если длина не изменилась, значит нода с таким именем не была найдена в файле
            if len(new_proxies) == original_len:
                return False

            data["proxies"] = new_proxies

            # Атомарная запись (сначала во временный файл, затем замена)
            tmp_path = target_path.with_suffix(".tmp")
            with open(tmp_path, 'w', encoding='utf-8') as f:
                yaml.dump(data, f, allow_unicode=True, sort_keys=False)

            os.replace(str(tmp_path), str(target_path))
            return True

        except Exception:
            return False

    # --- 🆕 Методы живых метрик и управления сессиями ---

    @classmethod
    def get_proxy_live_info(cls, slug: str) -> dict:
        """
        Получение живых метрик конкретной ноды.
        GET /proxies/{slug}
        Возвращает словарь с ключами: alive, type, provider, history (последние 5 задержек),
        udp, xudp, tfo, network, tls. При ошибке возвращает {"alive": False}.
        """
        r = cls._req("GET", f"/proxies/{slug}")
        if not r or r.status_code != 200:
            return {"alive": False}

        data = r.json()
        # Извлекаем последние 5 задержек из массива history
        history = data.get("history", [])
        last_5_delays = [h.get("delay", 0) for h in history[-5:]]

        return {
            "alive": data.get("alive", False),
            "type": data.get("type", ""),
            "provider": data.get("provider", ""),
            "history": last_5_delays,
            "udp": bool(data.get("udp", False)),
            "xudp": bool(data.get("xudp", False)),
            "tfo": bool(data.get("tfo", False)),
            "network": data.get("network", ""),
            "tls": bool(data.get("tls", False))
        }

    @classmethod
    def count_active_sessions(cls, slug: str) -> int:
        """
        Подсчёт активных сессий для конкретной ноды.
        GET /connections → считает, сколько раз slug встречается в chains[0].
        """
        conns = cls.get_connections()
        count = 0
        for c in conns:
            chains = c.get("chains", [])
            if chains and chains[0] == slug:
                count += 1
        return count

    @classmethod
    def reload_provider(cls, provider_name: str) -> bool:
        """
        Точечная перезагрузка провайдера прокси.
        PUT /providers/proxies/{provider_name}
        """
        r = cls._req("PUT", f"/providers/proxies/{provider_name}")
        return r is not None and r.status_code in (200, 204)

    @classmethod
    def close_connections_by_proxy(cls, slug: str) -> int:
        """
        Принудительное закрытие всех активных соединений, использующих указанную ноду.
        Возвращает количество успешно закрытых соединений.
        """
        conns = cls.get_connections()
        closed_count = 0
        for c in conns:
            chains = c.get("chains", [])
            if chains and chains[0] == slug:
                conn_id = c.get("id")
                if conn_id and cls.close_connection(conn_id):
                    closed_count += 1
        return closed_count

    # --- 🆕 Методы управления группами и соединениями ---

    @classmethod
    def get_proxy_group_members(cls, group_name: str) -> List[str]:
        """
        Получить список нод из группы Mihomo.
        GET /proxies/{group_name}
        Возвращает список имён нод из поля 'all' или 'now' (для URLTest/Fallback).
        """
        r = cls._req("GET", f"/proxies/{group_name}")
        if not r:
            return []
        data = r.json()
        # Для совместимых групп и selector'ов
        if "all" in data:
            return data["all"]
        if "now" in data:
            return [data["now"]] if data["now"] else []
        return []

    @classmethod
    def get_all_active_proxies(cls) -> Set[str]:
        """
        Собрать все уникальные прокси из активных соединений.
        GET /connections → извлечь chains[0] из каждого соединения.
        Исключить DIRECT, REJECT и служебные имена.
        """
        conns = cls.get_connections()
        proxies = set()
        for c in conns:
            chains = c.get("chains", [])
            if chains:
                proxy_name = chains[0]
                if proxy_name not in IGNORE_NAMES:
                    proxies.add(proxy_name)
        return proxies

    # --- ⚙️ Методы управления конфигурацией ---

    @classmethod
    def get_version(cls) -> Optional[dict]:
        """Получение версии Mihomo."""
        r = cls._req("GET", "/version")
        return r.json() if r else None

    @classmethod
    def get_config(cls) -> Optional[dict]:
        """Получение текущей конфигурации."""
        r = cls._req("GET", "/configs")
        return r.json() if r else None

    @classmethod
    def update_config(cls, payload: dict) -> Tuple[bool, str]:
        """
        Отправляет частичное обновление конфигурации в Mihomo через PUT /configs.
        :param payload: Словарь с обновляемыми ключами (например, {"mode": "global", "allow-lan": True}).
        :return: Кортеж (Успех: bool, Сообщение: str).
        """
        r = cls._req("PUT", "/configs", json_data=payload)
        if r is not None and r.status_code in (200, 204):
            return True, "✅ Настройки применены к Mihomo"
        elif r is not None:
            # Mihomo часто возвращает детали ошибки в теле ответа при 400 Bad Request
            err_msg = r.json().get("message", "Неизвестная ошибка API") if r.headers.get("content-type", "").startswith("application/json") else r.text
            return False, f"❌ Ошибка API Mihomo: {err_msg}"
        else:
            return False, "❌ Не удалось соединиться с API Mihomo (проверьте, запущен ли он)"

    @classmethod
    def set_mode(cls, mode: str) -> bool:
        """
        Установка режима проксирования.
        Допустимые mode: 'rule', 'global', 'direct'.
        """
        r = cls._req("PUT", "/configs", json_data={"mode": mode})
        return r is not None and r.status_code in (200, 204)

    @classmethod
    def close_connection(cls, conn_id: str) -> bool:
        """Принудительное закрытие активного соединения по ID."""
        r = cls._req("DELETE", f"/connections/{conn_id}")
        return r is not None and r.status_code in (200, 204)

    # --- 📊 Методы мониторинга и прокси ---

    @classmethod
    def get_connections(cls) -> list:
        """Получение списка активных соединений."""
        r = cls._req("GET", "/connections")
        return r.json().get("connections", []) if r else []

    @classmethod
    def get_proxy_info(cls, slug: str) -> dict:
        """Получение детальной информации о конкретном прокси."""
        r = cls._req("GET", f"/proxies/{slug}")
        return r.json() if r else {}

    @classmethod
    def get_delay(cls, slug: str, url: str = "http://cp.cloudflare.com", timeout: int = 3) -> int:
        """
        Запрос задержки (ping) через API Михомо.
        Возвращает задержку в мс или 0 при ошибке.
        """
        r = cls._req("GET", f"/proxies/{slug}/delay", params={"url": url, "timeout": timeout * 1000}, timeout=timeout + 2)
        return r.json().get("delay", 0) if r and r.status_code == 200 else 0

    @classmethod
    def get_providers(cls) -> dict:
        """Получение информации о всех провайдерах прокси."""
        r = cls._req("GET", "/providers/proxies")
        return r.json().get("providers", {}) if r else {}

    # --- 🌐 Сетевые утилиты ---

    @classmethod
    def check_tcp_alive(cls, ip: str, port: int, timeout: float = 1.5) -> bool:
        """Прямая проверка доступности TCP-порта (без участия API Михомо)."""
        try:
            with socket.create_connection((ip, int(port)), timeout=timeout) as _:
                return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            return False

    @classmethod
    def fetch_geo(cls, ip: str) -> dict:
        """Получение GEO-данных по IP через внешний сервис."""
        try:
            r = requests.get(f"http://ip-api.com/json/{ip}", timeout=5, proxies={"http": None, "https": None})
            return r.json() if r.status_code == 200 else {}
        except requests.RequestException:
            return {}

    # --- 🔮 Заглушка для будущего ---

    @classmethod
    def _ws_traffic_thread(cls) -> QThread:
        """
        Stub для будущего live-мониторинга трафика через websockets.
        Возвращает экземпляр QThread, который пока ничего не делает.
        """
        class _StubWsTrafficThread(QThread):
            def __init__(self, url: str = "ws://127.0.0.1:9090/traffic"):
                super().__init__()
                self.url = url

            def run(self):
                # TODO: Реализовать подключение через websockets (например, библиотеку websockets или qasync)
                # и эмиссию сигналов с данными о трафике.
                pass

        return _StubWsTrafficThread()


# ⚠️ ВРЕМЕННЫЙ АЛИАС для обратной совместимости.
# Позволяет старым модулям делать `from core.mihomo_api import APIClient` без изменений.
APIClient = MihomoClient


# ============================================================================
# 🧪 МИКРО-ТЕСТ (Опционально, для проверки импортов)
# ============================================================================
if __name__ == "__main__":
    print("✅ Модуль mihomo_api.py успешно импортирован и готов к работе.")
    print(f"📂 Проектная директория добавлена в sys.path: {Path(__file__).resolve().parent.parent}")
