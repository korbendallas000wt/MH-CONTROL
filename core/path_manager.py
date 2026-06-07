#!/usr/bin/env python3
"""
core/path_manager.py v1.0.0
Автопоиск Mihomo, валидация структуры, кэш путей. Настройки: Sources/settings.json
"""
import json, shutil
from pathlib import Path
from typing import Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = PROJECT_ROOT / "Sources" / "settings.json"
SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)

_DEFAULTS = {
    "mihomo_config_dir": str(Path.home() / ".config" / "mihomo"),
    "mihomo_bin": shutil.which("mihomo") or "/usr/bin/mihomo",
    "providers_dir": "",
    "db_path": str(PROJECT_ROOT / "proxy" / "master_proxy_db.json"),
    "flags_dir": str(PROJECT_ROOT / "assets" / "flags"),
    "initialized": False
}

_cache: Optional[Dict] = None

def _save(cfg: Dict):
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(SETTINGS_PATH)

def resolve() -> Dict:
    """Запуск при старте приложения. Автопоиск + валидация."""
    global _cache
    cfg = _DEFAULTS.copy()
    if SETTINGS_PATH.exists():
        try: cfg.update(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")))
        except: pass

    # 1. Бинарник
    if not Path(cfg["mihomo_bin"]).is_file():
        cfg["mihomo_bin"] = shutil.which("mihomo") or "/usr/bin/mihomo"

    # 2. Конфиг-директория (скан стандартных локаций)
    conf_dir = Path(cfg["mihomo_config_dir"])
    if not (conf_dir / "config.yaml").is_file():
        for p in [Path.home() / ".config" / "mihomo", Path("/etc/mihomo"), Path.home() / ".local" / "share" / "mihomo"]:
            if (p / "config.yaml").is_file():
                conf_dir = p; break
    cfg["mihomo_config_dir"] = str(conf_dir)

    # 3. providers/ (обязательно создаём)
    prov_dir = conf_dir / "providers"
    prov_dir.mkdir(parents=True, exist_ok=True)
    cfg["providers_dir"] = str(prov_dir)

    # 4. Сохраняем и кэшируем
    cfg["initialized"] = True
    _save(cfg)
    _cache = cfg
    return cfg

def get(key: str) -> Path:
    """Мгновенный доступ к валидированному пути."""
    global _cache
    if _cache is None: resolve()
    return Path(_cache.get(key, ""))
