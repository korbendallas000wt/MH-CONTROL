#!/usr/bin/env python3
"""
core/db_proxy.py v0.1.0
Единый слой доступа к master_proxy_db.json
✅ Потокобезопасный кэш + атомарная запись (.tmp → os.replace)
✅ Инкрементальные патчи без полной перезаписи объектов
✅ Fallback при повреждении/отсутствии файла
"""
import json
import os
import threading
from pathlib import Path
from typing import Dict, Optional, Any
from datetime import datetime

# 🔒 Глобальный лок для защиты кэша и дисковых операций от гонок в QThreads
_DB_LOCK = threading.Lock()
_DB_CACHE: Optional[Dict[str, Any]] = None

# 📁 Разрешение пути: от core/ → ../proxy/master_proxy_db.json
_DB_PATH = Path(__file__).resolve().parent.parent / "proxy" / "master_proxy_db.json"

def _ensure_dir():
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)

def _load_raw() -> Dict[str, Any]:
    """Низкоуровневая загрузка без кэша."""
    if not _DB_PATH.exists():
        return {}
    try:
        text = _DB_PATH.read_text(encoding="utf-8")
        return json.loads(text) if text.strip() else {}
    except (json.JSONDecodeError, OSError):
        # Fallback: битый JSON → пустая БД (можно расширить до восстановления из бэкапа)
        return {}

def load_master_db() -> Dict[str, Any]:
    """Загрузка БД с кэшированием. Возвращает копию для безопасной работы в UI."""
    global _DB_CACHE
    with _DB_LOCK:
        if _DB_CACHE is None:
            _DB_CACHE = _load_raw()
        return dict(_DB_CACHE)

def _atomic_write(data: Dict[str, Any]) -> None:
    """Атомарная запись через временный файл + os.replace()."""
    tmp_path = _DB_PATH.with_suffix(".tmp")
    try:
        tmp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        os.replace(str(tmp_path), str(_DB_PATH))
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

def update_proxy(slug: str, patch: Dict[str, Any]) -> bool:
    """
    Инкрементальное обновление одной записи.
    Не затирает существующие поля, только добавляет/перезаписывает из patch.
    Автоматически проставляет last_check.
    """
    global _DB_CACHE
    with _DB_LOCK:
        if _DB_CACHE is None:
            _DB_CACHE = _load_raw()

        if slug not in _DB_CACHE:
            _DB_CACHE[slug] = {}

        _DB_CACHE[slug].update(patch)
        _DB_CACHE[slug]["last_check"] = datetime.now().isoformat()

        try:
            _atomic_write(_DB_CACHE)
            return True
        except Exception:
            return False

def batch_update_proxy(updates: Dict[str, Dict[str, Any]]) -> bool:
    """
    Пакетное обновление (оптимизация для VerificationWorker).
    Сливает все патчи в одну атомарную транзакцию.
    """
    global _DB_CACHE
    with _DB_LOCK:
        if _DB_CACHE is None:
            _DB_CACHE = _load_raw()

        now = datetime.now().isoformat()
        for slug, patch in updates.items():
            if slug not in _DB_CACHE:
                _DB_CACHE[slug] = {}
            _DB_CACHE[slug].update(patch)
            _DB_CACHE[slug]["last_check"] = now

        try:
            _atomic_write(_DB_CACHE)
            return True
        except Exception:
            return False

def get_proxy(slug: str) -> Optional[Dict[str, Any]]:
    """Быстрое чтение одной записи без загрузки всей БД в UI-поток."""
    with _DB_LOCK:
        if _DB_CACHE is None:
            _DB_CACHE = _load_raw()
        data = _DB_CACHE.get(slug)
        return dict(data) if data else None

def reset_cache():
    """Сброс кэша (например, после ручного редактирования JSON)."""
    global _DB_CACHE
    with _DB_LOCK:
        _DB_CACHE = None

# 🧪 Standalone test
if __name__ == "__main__":
    _ensure_dir()
    print(f"📂 Путь к БД: {_DB_PATH}")

    update_proxy("test_proxy_1", {"ip": "127.0.0.1", "port": 8080, "status": "pending"})
    print("✅ Записан test_proxy_1")

    batch_update_proxy({
        "test_proxy_2": {"ip": "10.0.0.1", "status": "alive", "latency": 45},
        "test_proxy_1": {"status": "alive", "network": "tcp"}
    })
    print("✅ Пакетное обновление завершено")

    db = load_master_db()
    print(f"📊 В БД записей: {len(db)}")
    print(f"🔍 test_proxy_1: {get_proxy('test_proxy_1')}")
