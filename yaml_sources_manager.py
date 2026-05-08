#!/usr/bin/env python3
"""
yaml_sources_manager.py v2.6.0 (Registry Path Fixed + Safe YAML + No Pre-Check)
✅ Реестр в Sources/ | ✅ Блокировка валидации убрана | ✅ Фильтр None перед YAML
✅ Combo-история | ✅ Удаление файлов кэша | ✅ Статические интервалы | ✅ Чистый UI
"""
import sys, json, yaml, requests, shutil
from pathlib import Path
from typing import Dict, Optional
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QDialog,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
                             QLabel, QHeaderView, QAbstractItemView, QMessageBox,
                             QComboBox, QInputDialog, QSizePolicy)
from PyQt6.QtCore import QThread, pyqtSignal, Qt

# === 📁 ПУТИ ===
BASE_DIR = Path(__file__).resolve().parent
REGISTRY_FILE = BASE_DIR / "Sources" / "providers_registry.json"
MIHOMO_CONFIG = Path.home() / ".config" / "mihomo" / "config.yaml"
MIHOMO_PROVIDERS_DIR = Path.home() / ".config" / "mihomo" / "providers"
API_HOST = "http://127.0.0.1:9090"
HOME_DIR = Path.home()

# === 🛠️ УТИЛИТЫ ===
def format_interval(seconds: int) -> str:
    s = max(0, int(seconds))
    h, m = divmod(s // 60, 60)
    if h and m: return f"{h} ч {m} м"
    if h:       return f"{h} ч"
    return f"{m} м"

def display_source(raw: str) -> str:
    if not raw: return ""
    if raw.startswith(("http://", "https://")): return raw
    if raw.startswith("./"):
        return str(HOME_DIR / ".config" / "mihomo" / raw[2:])
    p = Path(raw)
    if p.is_absolute() and str(p).startswith(str(HOME_DIR)):
        return str(p).replace(str(HOME_DIR), "~", 1)
    return raw

def load_registry() -> dict:
    if REGISTRY_FILE.exists():
        try: return json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
        except: pass
    return {"providers": {}}

def save_registry(reg: dict):
    REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REGISTRY_FILE)

def normalize_provider_path(raw_path: str, p_type: str) -> str:
    if p_type == "http": return raw_path.strip()
    p = Path(raw_path.strip()).expanduser()
    if not p.exists(): raise FileNotFoundError(f"Файл не найден: {p}")
    if p.suffix.lower() not in ('.yaml', '.yml'): p = p.with_suffix('.yaml')
    dest = MIHOMO_PROVIDERS_DIR / p.name
    if p.resolve() == dest.resolve(): return f"./providers/{dest.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(p), str(dest))
    return f"./providers/{dest.name}"

def load_mihomo_config() -> dict:
    if not MIHOMO_CONFIG.exists(): return {"proxy-providers": {}, "proxy-groups": [], "rules": []}
    try:
        with open(MIHOMO_CONFIG, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
            return cfg if isinstance(cfg, dict) else {"proxy-providers": {}, "proxy-groups": [], "rules": []}
    except: return {"proxy-providers": {}, "proxy-groups": [], "rules": []}

def validate_rules(cfg: dict) -> list:
    issues = []
    groups = {g.get("name") for g in cfg.get("proxy-groups", [])}
    proxies = {p.get("name") for p in cfg.get("proxies", [])}
    valid_targets = groups | proxies | {"DIRECT", "REJECT"}
    for i, rule in enumerate(cfg.get("rules", [])):
        if isinstance(rule, str) and "," in rule:
            parts = [p.strip() for p in rule.split(",")]
            if len(parts) >= 2 and parts[1] not in valid_targets:
                issues.append(f"Правило #{i}: `{rule}` → цель `{parts[1]}` не найдена")
    return issues

def save_config_atomic(data: dict):
    # ✅ Фильтрация None перед записью, чтобы избежать url: null / path: null
    clean_providers = {}
    for name, cfg in data.get("proxy-providers", {}).items():
        clean_providers[name] = {k: v for k, v in cfg.items() if v is not None}
    data["proxy-providers"] = clean_providers

    MIHOMO_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    backup = MIHOMO_CONFIG.with_suffix(".bak")
    if MIHOMO_CONFIG.exists(): MIHOMO_CONFIG.replace(backup)
    tmp = MIHOMO_CONFIG.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
    tmp.replace(MIHOMO_CONFIG)

def api_request(method: str, endpoint: str, json_data: dict = None, secret: str = ""):
    url = f"{API_HOST}{endpoint}"
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    try:
        r = requests.request(method, url, headers=headers, json=json_data, timeout=5)
        r.raise_for_status()
        return r.json() if r.text.strip() else {}
    except requests.exceptions.HTTPError as e:
        try: return {"error": e.response.json().get("message", str(e))}
        except: return {"error": str(e)}
    except Exception as e:
        return {"error": str(e)}

# === ⚙️ WORKER ===
class ConfigWorker(QThread):
    finished = pyqtSignal(bool, str)
    def __init__(self, config: dict, secret: str):
        super().__init__()
        self.config, self.secret = config, secret
    def run(self):
        try:
            save_config_atomic(self.config)
            res = api_request("PUT", "/configs?force=true", json_data=self.config, secret=self.secret)
            if isinstance(res, dict) and "error" in res: raise Exception(res["error"])
            self.finished.emit(True, "Конфиг сохранён и применён")
        except Exception as e:
            self.finished.emit(False, f"Ошибка: {str(e)}")

# === 🖥️ GUI ===
class SourcesManagerWidget(QWidget):
    def __init__(self):
        super().__init__()
        REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
        self.config = load_mihomo_config()
        self.registry = load_registry()
        self.providers: Dict[str, dict] = self.config.get("proxy-providers", {})
        self.registry_providers = self.registry.get("providers", {})

        # Синхронизация при первом запуске
        for name, cfg in self.providers.items():
            if name not in self.registry_providers:
                self.registry_providers[name] = {
                    "type": cfg.get("type", "file"),
                    "source": cfg.get("url") or cfg.get("path", ""),
                    "interval": cfg.get("interval", 300),
                    "added_at": datetime.now().isoformat()
                }
        self.registry["providers"] = self.registry_providers
        save_registry(self.registry)

        self.btn_save: Optional[QPushButton] = None
        self.worker: Optional[ConfigWorker] = None
        self._init_ui()
        self._refresh_table()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.secret_input = QLineEdit()
        self.secret_input.setPlaceholderText("API Secret (если есть)")
        self.secret_input.setFixedWidth(200)
        top.addWidget(QLabel("🔑"))
        top.addWidget(self.secret_input)
        top.addStretch()
        layout.addLayout(top)
        layout.addWidget(QLabel("📋 Источники сохраняются в реестре. Файлы автоматически → ./providers/"))

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Имя", "Тип", "Источник", "⏱️ Интервал", "⚙️"])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 160)
        self.table.setColumnWidth(1, 60)
        self.table.setColumnWidth(3, 100)
        self.table.setColumnWidth(4, 50)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        layout.addWidget(self.table)

        bottom = QHBoxLayout()
        btn_add = QPushButton("➕ Добавить провайдер")
        btn_remove = QPushButton("🗑️ Удалить выбранные")
        btn_update = QPushButton("⟳ Обновить выбранные")
        self.btn_save = QPushButton("💾 Сохранить и применить")
        for btn in [btn_add, btn_remove, btn_update, self.btn_save]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_save.clicked.connect(self._save_and_apply)
        btn_add.clicked.connect(self._add_provider)
        btn_remove.clicked.connect(self._remove_provider)
        btn_update.clicked.connect(self._force_update_selected)
        bottom.addWidget(btn_add); bottom.addWidget(btn_remove)
        bottom.addWidget(btn_update); bottom.addWidget(self.btn_save)
        layout.addLayout(bottom)

        self.status_lbl = QLabel("Готово.")
        self.status_lbl.setStyleSheet("color: #888; padding: 4px 0;")
        layout.addWidget(self.status_lbl)

    def _show_add_dialog(self):
        d = QDialog(self)
        d.setWindowTitle("Добавить провайдер")
        d.setFixedWidth(400)
        lay = QVBoxLayout(d)

        lay.addWidget(QLabel("Имя:"))
        inp_name = QLineEdit()
        lay.addWidget(inp_name)

        lay.addWidget(QLabel("Источник (URL или путь):"))
        combo_src = QComboBox()
        combo_src.setEditable(True)
        history = [r["source"] for r in self.registry_providers.values() if r.get("source")]
        for src in sorted(set(history), key=history.index):
            combo_src.addItem(src)
        combo_src.setCurrentText("")
        lay.addWidget(combo_src)

        lay.addWidget(QLabel("Интервал (минуты):"))
        inp_int = QLineEdit("5")
        lay.addWidget(inp_int)

        btn_box = QHBoxLayout()
        btn_ok = QPushButton("✅ Добавить")
        btn_ok.clicked.connect(d.accept)
        btn_cancel = QPushButton("❌ Отмена")
        btn_cancel.clicked.connect(d.reject)
        btn_box.addWidget(btn_ok); btn_box.addWidget(btn_cancel)
        lay.addLayout(btn_box)

        if d.exec() != QDialog.DialogCode.Accepted: return None
        name = inp_name.text().strip()
        source = combo_src.currentText().strip()
        try: interval = max(1, int(inp_int.text()))
        except: interval = 5
        if not name or not source: return None
        return name, source, interval

    def _refresh_table(self):
        self.table.setRowCount(0)
        for name, cfg in self.providers.items():
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setItem(r, 0, QTableWidgetItem(name))
            self.table.setItem(r, 1, QTableWidgetItem(cfg.get("type", "file")))
            src = cfg.get("url") or cfg.get("path", "")
            self.table.setItem(r, 2, QTableWidgetItem(display_source(src)))
            self.table.setItem(r, 3, QTableWidgetItem(format_interval(cfg.get("interval", 300))))
            btn = QPushButton("⟳")
            btn.clicked.connect(lambda checked, n=name: self._force_update_single(n))
            self.table.setCellWidget(r, 4, btn)

    def _on_cell_double_clicked(self, row: int, col: int):
        if col != 3: return
        name_item = self.table.item(row, 0)
        if not name_item: return
        name = name_item.text()
        current_min = max(1, self.providers[name].get("interval", 300) // 60)
        new_min, ok = QInputDialog.getInt(self, "Изменить интервал", "Минуты (1-1440):", current_min, 1, 1440)
        if not ok: return
        self.providers[name]["interval"] = new_min * 60
        if name in self.registry_providers:
            self.registry_providers[name]["interval"] = new_min * 60
            save_registry(self.registry)
        self.table.setItem(row, 3, QTableWidgetItem(format_interval(new_min * 60)))
        self.status_lbl.setText(f"⏱️ {name}: интервал → {format_interval(new_min * 60)}")

    def _add_provider(self):
        res = self._show_add_dialog()
        if not res: return
        name, raw_input, interval = res
        if name in self.providers:
            self.status_lbl.setText(f"⚠️ Провайдер '{name}' уже существует"); return

        p_type = "http" if raw_input.startswith(("http://", "https://")) else "file"
        interval_sec = interval * 60

        try: safe_path = normalize_provider_path(raw_input, p_type)
        except FileNotFoundError as e: self.status_lbl.setText(f"❌ {e}"); return
        except Exception as e: self.status_lbl.setText(f"❌ Ошибка пути: {e}"); return

        cfg = {
            "type": p_type, "path": safe_path if p_type == "file" else None,
            "url": raw_input if p_type == "http" else None,
            "interval": interval_sec,
            "health-check": {"enable": True, "url": "https://www.gstatic.com/generate_204", "interval": 300}
        }
        self.providers[name] = cfg
        self.registry_providers[name] = {"type": p_type, "source": raw_input, "interval": interval_sec, "added_at": datetime.now().isoformat()}
        save_registry(self.registry)
        self._refresh_table()
        msg = "✅ HTTP-подписка" if p_type == "http" else "✅ Локальный файл скопирован"
        self.status_lbl.setText(f"{name} добавлен: {msg}")

    def _remove_provider(self):
        rows = set(i.row() for i in self.table.selectionModel().selectedRows())
        if not rows: self.status_lbl.setText("⚠️ Выделите строки"); return
        to_remove = [self.table.item(r, 0).text() for r in rows]
        for name in to_remove:
            cfg = self.providers.get(name)
            if cfg and cfg.get("type") == "file" and cfg.get("path"):
                p = Path(cfg["path"])
                target = p if p.is_absolute() else MIHOMO_PROVIDERS_DIR / p.name
                if target.exists() and str(target).startswith(str(MIHOMO_PROVIDERS_DIR)):
                    try: target.unlink()
                    except: pass
            self.providers.pop(name, None)
            self.registry_providers.pop(name, None)
        save_registry(self.registry)
        self._refresh_table()
        self.status_lbl.setText(f"🗑️ Удалено: {len(to_remove)} (файлы кэша очищены)")

    def _save_and_apply(self):
        if not self.providers: self.status_lbl.setText("⚠️ Список пуст"); return
        self.config["proxy-providers"] = self.providers
        issues = validate_rules(self.config)
        if issues:
            QMessageBox.warning(self, "Валидация правил", "⚠️ Обнаружены проблемы в rules:\n" + "\n".join(issues) + "\n\nИсправьте config.yaml вручную.")
            return
        secret = self.secret_input.text().strip()
        self.btn_save.setEnabled(False)
        self.status_lbl.setText("⏳ Сохранение...")
        self.worker = ConfigWorker(self.config, secret)
        self.worker.finished.connect(self._on_save_finished)
        self.worker.start()

    def _on_save_finished(self, success: bool, msg: str):
        self.status_lbl.setText(msg)
        self.btn_save.setEnabled(True)
        if not success: QMessageBox.critical(self, "Ошибка сохранения", msg)

    def _force_update_single(self, name: str):
        secret = self.secret_input.text().strip()
        res = api_request("PUT", f"/providers/proxies/{name}", secret=secret)
        status = "❌ " + res.get("error", "Ошибка") if isinstance(res, dict) and "error" in res else "✅ Обновлено"
        self.status_lbl.setText(f"⟳ {name}: {status}")

    def _force_update_selected(self):
        rows = [i.row() for i in self.table.selectionModel().selectedRows()]
        if not rows: self.status_lbl.setText("⚠️ Выделите провайдеров"); return
        for r in rows: self._force_update_single(self.table.item(r, 0).text())

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = SourcesManagerWidget()
    win.resize(950, 480)
    win.setWindowTitle("YAML Sources Manager v2.6.0 (Stable)")
    win.show()
    sys.exit(app.exec())
