#!/usr/bin/env python3
"""
core/source_worker.py v1.0.3
Фоновый воркер для скачивания, извлечения, парсинга и записи прокси в БД.
✅ Полная замена SearchWorker из proxy_sources.py.
✅ Делегирование извлечения в core.content_extractor.
✅ Делегирование парсинга URI в core.proxy_parsers.ParserFactory.
✅ Инкрементальное обогащение БД с защитой PROTECTED полей.
✅ ФИКС: Исправлено завышение счётчика "new" при дубликатах внутри одного источника.
✅ ФИКС: Добавлена поддержка прямого запуска через python core/source_worker.py
✅ ФИКС: Добавлено "stack_valid" в PROTECTED для защиты от перезаписи при обогащении.
"""
import sys
import re
import threading
import requests
from pathlib import Path
from typing import List, Dict, Any
from datetime import datetime
from urllib.parse import urlparse

from PyQt6.QtCore import QThread, pyqtSignal

# 🔧 ФИКС: Добавляем корень проекта в sys.path для корректной работы при прямом запуске
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

from core.db_proxy import load_master_db, batch_update_proxy
from core.content_extractor import extract_proxies, IP_PORT_RE
from core.proxy_parsers import ParserFactory


# ============================================================================
# 🛠️ ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================================
def _make_slug(raw: str) -> str:
    """Генерация уникального slug из строки IP:PORT или URI."""
    m = IP_PORT_RE.match(raw)
    if m:
        return f"{m.group(1).replace('.', '_')}_{m.group(2)}"
    return f"uri_{re.sub(r'[^a-zA-Z0-9\-_]', '_', raw[:24])}"


def _extract_provider(src: str, is_url: bool) -> str:
    """Извлечение имени провайдера из URL или пути к файлу."""
    if is_url:
        netloc = urlparse(src).netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        return netloc or "unknown"

    stem = Path(src).stem
    suffix = Path(src).suffix.lstrip('.')
    return f"{stem}.{suffix}" if suffix else stem


# ============================================================================
# ⚙️ WORKER
# ============================================================================
class SourceWorker(QThread):
    """
    Воркер обработки источников (URL или файлы).
    Отвечает только за сетевые запросы, парсинг и запись в БД.
    """
    row_done = pyqtSignal(int, int, int, int, int)  # idx, new, dup, blk, dead
    progress = pyqtSignal(str)
    finished = pyqtSignal(dict)  # {"tasks": [{"src": src, "new": n, ...}, ...]}

    def __init__(self, tasks: list, black: set, dead: set, stop_flag: threading.Event):
        super().__init__()
        self.tasks = tasks
        self.black = black.copy()
        self.dead = dead.copy()
        self.stop_flag = stop_flag

    def run(self):
        PROTECTED = {
            "status", "alive", "delay", "latency", "lat_avg", "lat_min", "lat_max",
            "ping_samples", "history", "geo", "last_check", "score",
            "udp", "xudp", "tfo", "tls", "source", "created_at", "stack_valid"
        }

        stats = []
        db = load_master_db()

        for idx, (src, is_url) in enumerate(self.tasks):
            if self.stop_flag.is_set():
                break

            new, dup, blk, dead_s = 0, 0, 0, 0
            batch = {}

            try:
                # 1. Скачивание / Чтение
                if is_url:
                    content = requests.get(src, headers={"User-Agent": "Mozilla/5.0"}, timeout=12).text
                else:
                    content = Path(src).read_text(encoding="utf-8")

                # 2. Извлечение сырых данных (HTML, YAML, текст)
                raw_data = extract_proxies(content)

                # 3. Парсинг и сборка батча
                for element in raw_data:
                    patch = None
                    slug = None

                    if isinstance(element, dict):
                        # Данные из YAML
                        server = element.get("server")
                        port = element.get("port")
                        if not server or not port:
                            continue
                        slug = _make_slug(f"{server}:{port}")
                        patch = element.copy()

                    elif isinstance(element, str):
                        str_element = element.strip()
                        if not str_element:
                            continue

                        # Извлечение IP:PORT для проверки черных/мертвых списков
                        m = IP_PORT_RE.search(str_element)
                        check_str = f"{m.group(1)}:{m.group(2)}" if m else str_element

                        if check_str in self.black:
                            blk += 1
                            continue
                        if check_str in self.dead:
                            dead_s += 1
                            continue

                        # Парсинг URI через фабрику
                        parser = ParserFactory.get_parser(str_element)
                        if parser:
                            patch = parser.parse(str_element)
                            if not patch or not patch.get("server") or not patch.get("port"):
                                continue
                            slug = _make_slug(f"{patch['server']}:{patch['port']}")

                            # Повторная проверка после парсинга (на случай, если IP изменился)
                            check_str2 = f"{patch['server']}:{patch['port']}"
                            if check_str2 in self.black:
                                blk += 1
                                continue
                            if check_str2 in self.dead:
                                dead_s += 1
                                continue
                        else:
                            # Fallback для сырых IP:PORT без URI-схемы
                            if m:
                                slug = _make_slug(check_str)
                                patch = {
                                    "type": "unknown",
                                    "status": "pending",
                                    "score": 0,
                                    "server": m.group(1),
                                    "ip": m.group(1),
                                    "port": int(m.group(2))
                                }
                            else:
                                continue

                    if not patch or not slug:
                        continue

                    # Добавление метаданных источника
                    patch["provider"] = _extract_provider(src, is_url)
                    patch["source"] = src
                    patch["last_check"] = datetime.now().isoformat()

                    # Обратная совместимость: маппинг server -> ip
                    if "ip" not in patch and "server" in patch:
                        patch["ip"] = patch["server"]

                    # Логика слияния с БД
                    if slug not in db:
                        if slug not in batch:
                            patch["created_at"] = datetime.now().isoformat()
                            patch.setdefault("status", "pending")
                            patch.setdefault("score", 0)
                            batch[slug] = patch
                            new += 1
                        else:
                            dup += 1  # Дубликат внутри текущего обрабатываемого источника
                    else:
                        existing = db[slug]
                        enrich = {}
                        for k, v in patch.items():
                            if k in PROTECTED:
                                continue
                            # Защита типа: не перезаписываем, если он уже конкретен
                            if k == "type" and existing.get("type") not in (None, "", "-"):
                                continue
                            if v is not None and v != "-":
                                curr = existing.get(k)
                                if curr is None or curr == "" or curr == "-":
                                    enrich[k] = v
                        if enrich:
                            batch[slug] = enrich
                            dup += 1

                # 4. Пакетная запись в БД
                if batch:
                    batch_update_proxy(batch)

                stats.append({"src": src, "new": new, "dup": dup, "blk": blk, "dead": dead_s})
                self.row_done.emit(idx, new, dup, blk, dead_s)
                self.progress.emit(f"✅ {Path(src).name if not is_url else src.split('/')[-1][:30]}")

            except Exception as e:
                self.progress.emit(f"❌ {str(e)[:50]}")
                stats.append({"src": src, "new": 0, "dup": 0, "blk": 0, "dead": 0})

        self.finished.emit({"tasks": stats})


# ============================================================================
# 🧪 МИКРО-ТЕСТ (Опционально, для проверки импортов)
# ============================================================================
if __name__ == "__main__":
    print("✅ Модуль source_worker.py успешно импортирован и готов к работе.")
    print(f"📂 Проектная директория добавлена в sys.path: {Path(__file__).resolve().parent.parent}")
