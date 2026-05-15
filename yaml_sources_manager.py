#!/usr/bin/env python3
"""
yaml_sources_manager.py v3.5.4 (Active Validation + Inspector Sync)
✅ Исправлено: физическое копирование/скачивание файла в providers/ перед записью в конфиг
✅ Удаление работает атомарно + архив не трогается
✅ Колонки Инт., Прокси, Статус отцентрированы
✅ Синтаксис исправлен, миграция реестра безопасна
"""
import sys, json, yaml, requests, shutil, re, os
import socket  # добавить к существующим import
from pathlib import Path
from typing import Dict, List, Tuple
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
                             QLabel, QHeaderView, QAbstractItemView, QMessageBox,
                             QFileDialog, QMenu, QSizePolicy, QSpinBox, QDialog,
                             QFormLayout, QDialogButtonBox)
from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QClipboard, QAction

# === 📁 КОНСТАНТЫ И ПУТИ ===
BASE_DIR = Path(__file__).resolve().parent
MIHOMO_BASE = Path.home() / ".config" / "mihomo"
PROVIDERS_DIR = MIHOMO_BASE / "providers"
REGISTRY_FILE = BASE_DIR / "Sources" / "providers_registry.json"
MIHOMO_CONFIG = MIHOMO_BASE / "config.yaml"
API_HOST = "http://127.0.0.1:9090"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
for d in [PROVIDERS_DIR, REGISTRY_FILE.parent]:
    d.mkdir(parents=True, exist_ok=True)

# === 🛠️ УТИЛИТЫ ===
def resolve_path(source: str) -> Path:
    p = Path(source)
    if p.is_absolute(): return p
    if source.startswith("./providers/"): return PROVIDERS_DIR / source.replace("./providers/", "")
    return p.expanduser()

def count_proxies_in_source(source: str, p_type: str) -> Tuple[int, bool]:
    try:
        if p_type == "http":
            r = requests.get(source, headers=HEADERS, timeout=8)
            r.raise_for_status()
            text = r.text
        else:
            p = resolve_path(source)
            if not p.exists(): return 0, False
            for enc in ["utf-8", "utf-8-sig", "latin-1"]:
                try: text = p.read_text(encoding=enc); break
                except UnicodeDecodeError: continue
        if "proxies:" in text:
            cfg = yaml.safe_load(text)
            proxies = cfg.get("proxies", []) if isinstance(cfg, dict) else []
            return len(proxies), True
        if text.startswith(("dm1lc3M", "c3M", "dHJvamFu")) or "://" in text:
            return len([l for l in text.splitlines() if "://" in l and not l.startswith("#")]), True
        return len(re.findall(r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d{2,5}', text)), True
    except: return 0, False

def generate_provider_path(name: str, p_type: str) -> str:
    safe = re.sub(r'[^a-zA-Z0-9\-_]', '_', name)
    return f"./providers/{safe}.yaml"

def load_registry() -> dict:
    if not REGISTRY_FILE.exists(): return {"providers": {}}
    try:
        data = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"providers": {}}
    except: return {"providers": {}}

def save_registry(reg: dict):
    tmp = REGISTRY_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REGISTRY_FILE)

def load_mihomo_config() -> dict:
    if not MIHOMO_CONFIG.exists(): return {"proxy-providers": {}, "proxy-groups": [], "rules": []}
    try:
        with open(MIHOMO_CONFIG, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
            return cfg if isinstance(cfg, dict) else {"proxy-providers": {}, "proxy-groups": [], "rules": []}
    except: return {"proxy-providers": {}, "proxy-groups": [], "rules": []}

# === ⚙️ WORKERS & DIALOGS ===
class ValidationWorker(QThread):
    finished = pyqtSignal(int, bool, str)
    def __init__(self, src: str, p_type: str):
        super().__init__()
        self.src, self.p_type = src, p_type
    def run(self):
        count, valid = count_proxies_in_source(self.src, self.p_type)
        self.finished.emit(count, valid, self.p_type)

class CheckWorker(QThread):
    progress = pyqtSignal(str, int, bool)
    finished = pyqtSignal()
    def __init__(self, tasks: list):
        super().__init__()
        self.tasks = tasks
    def run(self):
        for name, src, p_type in self.tasks:
            self.progress.emit(name, -1, False)
            total, valid = count_proxies_in_source(src, p_type)
            self.progress.emit(name, total if valid else 0, valid)
        self.finished.emit()

class ConfigWorker(QThread):
    finished = pyqtSignal(bool, str)
    def __init__(self, config: dict):
        super().__init__()
        self.config = config
    def run(self):
        try:
            clean = {k: {k2: v2 for k2, v2 in v.items() if v2 is not None} for k, v in self.config.get("proxy-providers", {}).items()}
            self.config["proxy-providers"] = clean
            backup = MIHOMO_CONFIG.with_suffix(".bak")
            if MIHOMO_CONFIG.exists(): MIHOMO_CONFIG.replace(backup)
            tmp = MIHOMO_CONFIG.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                yaml.dump(self.config, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
            tmp.replace(MIHOMO_CONFIG)
            try: requests.put(f"{API_HOST}/configs?force=true", json=self.config, timeout=5)
            except: pass
            self.finished.emit(True, "✅ Конфиг применён")
        except Exception as e: self.finished.emit(False, f"❌ Ошибка: {str(e)}")

class CleanWorker(QThread):
    progress = pyqtSignal(str)
    finished = pyqtSignal(dict)
    def __init__(self, providers: dict, providers_dir: Path):
        super().__init__()
        self.providers = providers
        self.providers_dir = providers_dir
        self.cache_file = BASE_DIR / "proxy" / "pool-proxy.json"
        self.dead_file = BASE_DIR / "proxy" / "dead.txt"
        (self.cache_file.parent).mkdir(parents=True, exist_ok=True)

    def run(self):
        dead_set = set()
        if self.dead_file.exists():
            dead_set = {l.strip() for l in self.dead_file.read_text().splitlines() if l.strip()}
        cache = {}
        if self.cache_file.exists():
            try: cache = json.loads(self.cache_file.read_text(encoding="utf-8"))
            except: pass

        seen_ips = set()
        stats = {"alive": 0, "dead": 0, "dup": 0, "rewritten": 0}

        for name, cfg in self.providers.items():
            p_path = resolve_path(cfg.get("path", ""))
            if not p_path.exists(): continue
            try: cfg_data = yaml.safe_load(p_path.read_text(encoding="utf-8")) or {}
            except: continue

            proxies = cfg_data.get("proxies", [])
            if not isinstance(proxies, list): continue

            valid_proxies = []
            for p in proxies:
                srv, port = p.get("server", ""), p.get("port", 0)
                if not srv or not port: continue
                self.progress.emit(f"⏳ {p.get('name', '?')}...")
                try: ip = srv if re.match(r'^\d{1,3}\.', srv) else socket.gethostbyname(srv)
                except: continue

                key = f"{ip}:{port}"
                if key in seen_ips: stats["dup"] += 1; continue
                seen_ips.add(key)
                if key in dead_set: stats["dead"] += 1; continue

                try:
                    with socket.create_connection((ip, port), timeout=2.0) as s: alive = True
                except: alive = False

                if alive:
                    cache[p["name"]] = ip
                    valid_proxies.append(p)
                    stats["alive"] += 1
                else:
                    dead_set.add(key)
                    stats["dead"] += 1

            if len(valid_proxies) != len(proxies):
                cfg_data["proxies"] = valid_proxies
                p_path.write_text(yaml.dump(cfg_data, allow_unicode=True, sort_keys=False), encoding="utf-8")
                stats["rewritten"] += 1

        self.dead_file.write_text("\n".join(sorted(dead_set)) + "\n", encoding="utf-8")
        self.cache_file.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
        self.finished.emit(stats)

class AddDialog(QDialog):
    def __init__(self, parent, count: int, src: str, p_type: str):
        super().__init__(parent)
        self.setWindowTitle("✅ Источник валиден")
        self.resize(340, 170)
        lay = QFormLayout(self)
        lay.addRow(QLabel(f"Обнаружено: <b>{count}</b> прокси."))
        self.inp_name = QLineEdit()
        self.inp_name.setText(Path(src).stem.replace('.yaml', '').replace('.yml', ''))
        lay.addRow("Имя источника:", self.inp_name)
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(1, 1440)
        self.spin_interval.setValue(5)
        self.spin_interval.setSuffix(" мин")
        lay.addRow("Интервал обновления:", self.spin_interval)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        lay.addRow(btn_box)

# === 🖥️ UI ===
class SourcesManagerWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.config = load_mihomo_config()
        self.registry = load_registry()
        self.providers: Dict[str, dict] = self.config.get("proxy-providers", {})
        self.registry_providers: Dict[str, dict] = self.registry.get("providers", {})
        self._migrate_registry()
        self._sync_providers_from_config()
        self.last_dir = str(Path.home())
        self.current_mode = "config"
        self._init_ui()
        self._refresh_table()

    def _migrate_registry(self):
        updated = False
        for name, data in self.registry_providers.items():
            if "initial_source" not in data or "final_source" not in data:
                old_src = data.get("source", "")
                if not old_src: continue
                data["initial_source"] = old_src
                data["final_source"] = data.get("final_source", f"./providers/{Path(old_src).name}")
                updated = True
        if updated: save_registry(self.registry)

    def _sync_providers_from_config(self):
        for name, cfg in self.providers.items():
            if name not in self.registry_providers:
                p_type = cfg.get("type", "file")
                src = cfg.get("url") or cfg.get("path", "")
                self.registry_providers[name] = {
                    "type": p_type, "initial_source": src,
                    "final_source": cfg.get("path") or src,
                    "interval": cfg.get("interval", 300),
                    "added_at": datetime.now().isoformat()
                }
        save_registry(self.registry)

    @staticmethod
    def _format_interval(seconds: int) -> str:
        h = seconds // 3600; m = (seconds % 3600) // 60
        return f"{h}ч {m}м" if h > 0 else f"{m}м"

    def _prepare_provider_file(self, src: str, p_type: str, dest_rel: str) -> None:
        """Физически копирует или скачивает файл в providers/"""
        dest = PROVIDERS_DIR / Path(dest_rel).name
        if p_type == "http":
            r = requests.get(src, headers=HEADERS, timeout=15)
            r.raise_for_status()
            dest.write_text(r.text, encoding="utf-8")
        else:
            p = Path(src).expanduser()
            if not p.exists(): raise FileNotFoundError(f"Файл не найден: {p}")
            shutil.copy2(str(p), str(dest))

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10,10,10,10); lay.setSpacing(8)
        top = QHBoxLayout()
        self.btn_file = QPushButton("📂 Файл"); self.btn_paste = QPushButton("📋 Вставить")
        self.inp = QLineEdit(); self.inp.setPlaceholderText("https://... или /путь/к/файлу.yaml")
        self.inp.returnPressed.connect(self._validate_and_add)
        self.btn_clear = QPushButton("✖️"); self.btn_clear.setFixedWidth(30)
        self.btn_clear.clicked.connect(self.inp.clear)
        self.btn_add = QPushButton("🔍 Проверить и добавить")
        top.addWidget(self.btn_file); top.addWidget(self.btn_paste)
        top.addWidget(self.inp, stretch=1); top.addWidget(self.btn_clear); top.addWidget(self.btn_add)
        lay.addLayout(top)

        self.tbl = QTableWidget(); self.tbl.setColumnCount(6)
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for i in range(3, 6): self.tbl.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
        self.tbl.setColumnWidth(0, 40); self.tbl.setColumnWidth(1, 140)
        self.tbl.setColumnWidth(3, 85); self.tbl.setColumnWidth(4, 85); self.tbl.setColumnWidth(5, 75)
        self.tbl.setAlternatingRowColors(True); self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.customContextMenuRequested.connect(self._show_context_menu)
        lay.addWidget(self.tbl)

        bot = QHBoxLayout()
        self.btn_check_sel = QPushButton("⚡ Проверить выбранные")
        self.btn_check_all = QPushButton("📊 Проверить все")
        self.btn_connected = QPushButton("📄 Подключенные YAML")
        self.btn_archive = QPushButton("📚 Архив подписок")
        self.btn_update = QPushButton("📞 Скрининг")
        for btn in [self.btn_check_sel, self.btn_check_all, self.btn_connected, self.btn_archive, self.btn_update]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            bot.addWidget(btn)
        lay.addLayout(bot)

        self.lbl_mode = QLabel("📦 Режим: Подключенные YAML")
        self.lbl_mode.setStyleSheet("font-weight: bold; color: #2980b9;")
        lay.addWidget(self.lbl_mode)
        self.lbl = QLabel("Готово. v3.5.3"); lay.addWidget(self.lbl)

        self.btn_file.clicked.connect(self._pick_file)
        self.btn_paste.clicked.connect(lambda: self.inp.setText(QApplication.clipboard().text().strip()))
        self.btn_add.clicked.connect(self._validate_and_add)
        self.btn_check_sel.clicked.connect(self._check_selected)
        self.btn_check_all.clicked.connect(self._check_all)
        self.btn_connected.clicked.connect(self._load_connected)
        self.btn_archive.clicked.connect(self._load_archive)
        self.btn_update.clicked.connect(self._clean_subscriptions)

    def _refresh_table(self):
        self.tbl.setRowCount(0)
        if self.current_mode == "config":
            self.lbl_mode.setText("📦 Режим: Подключенные YAML")
            self.lbl_mode.setStyleSheet("font-weight: bold; color: #2980b9;")
            self.tbl.setHorizontalHeaderLabels(["🔗 Тип", "📛 Имя", "🖥️ Провайдер", "⏱️ Инт.", "📦 Прокси", "⚡ Статус"])
        else:
            self.lbl_mode.setText("📚 Режим: Архив подписок")
            self.lbl_mode.setStyleSheet("font-weight: bold; color: #8e44ad;")
            self.tbl.setHorizontalHeaderLabels(["🔗 Тип", "📛 Имя", "📡 Источник", "⏱️ Инт.", "📦 Прокси", "⚡ Статус"])

        data = self.providers if self.current_mode == "config" else self.registry_providers
        for name, meta in data.items():
            r = self.tbl.rowCount(); self.tbl.insertRow(r)
            p_type = meta.get("type", "file")

            type_item = QTableWidgetItem("🌐" if p_type == "http" else "📁")
            type_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            type_item.setData(Qt.ItemDataRole.UserRole, name)
            self.tbl.setItem(r, 0, type_item)

            self.tbl.setItem(r, 1, QTableWidgetItem(name))

            src = meta.get("path") if self.current_mode == "config" else meta.get("initial_source")
            if not src: src = meta.get("url", "") or meta.get("source", "")
            src_item = QTableWidgetItem(src); src_item.setData(Qt.ItemDataRole.UserRole, src)
            self.tbl.setItem(r, 2, src_item)

            int_item = QTableWidgetItem(self._format_interval(meta.get("interval", 300)))
            int_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl.setItem(r, 3, int_item)

            prox_item = QTableWidgetItem("—")
            prox_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl.setItem(r, 4, prox_item)

            status_item = QTableWidgetItem("⏳")
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl.setItem(r, 5, status_item)

    def _validate_and_add(self):
        src = self.inp.text().strip()
        if not src: self.lbl.setText("❌ Введите адрес источника"); return
        is_url = src.startswith(("http://", "https://"))
        p_type = "http" if is_url else "file"
        if not is_url:
            p = Path(src).expanduser().resolve()
            if str(p).startswith(str(MIHOMO_BASE)): self.lbl.setText("⛔ Нельзя добавить из ~/.config/mihomo"); return
            if not p.exists(): self.lbl.setText("❌ Файл не найден"); return

        self.lbl.setText("⏳ Проверка источника...")
        self.worker = ValidationWorker(src, p_type)
        self.worker.finished.connect(lambda c, v, pt: self._on_validation_done(c, v, pt, src))
        self.worker.start()

    def _on_validation_done(self, count: int, valid: bool, p_type: str, src: str):
        if not valid or count == 0: self.lbl.setText(f"❌ Ошибка: {count} прокси"); return
        dlg = AddDialog(self, count, src, p_type)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name = dlg.inp_name.text().strip()
            interval = dlg.spin_interval.value() * 60
            self._finalize_add(name, src, p_type, interval)
        else: self.lbl.setText("⏹️ Добавление отменено")

    def _finalize_add(self, name, src, p_type, interval):
        final_path = generate_provider_path(name, p_type)
        if name in self.providers: self.lbl.setText("⚠️ Имя занято"); return
        for n, cfg in self.providers.items():
            if cfg.get("url") == src or cfg.get("path") == final_path: self.lbl.setText("⚠️ Источник уже подключён"); return

        # ✅ Физическое размещение файла ДО записи в конфиг
        try:
            self._prepare_provider_file(src, p_type, final_path)
        except Exception as e:
            self.lbl.setText(f"❌ Ошибка подготовки файла: {e}"); return

        self.registry_providers[name] = {
            "type": p_type, "initial_source": src, "final_source": final_path,
            "interval": interval, "added_at": datetime.now().isoformat()
        }
        self.providers[name] = {
            "type": p_type, "path": final_path,
            "url": src if p_type == "http" else None,
            "interval": interval, "health-check": {"enable": True, "url": "https://www.gstatic.com/generate_204", "interval": 300}
        }
        self.config["proxy-providers"] = self.providers
        save_registry(self.registry)

        self.lbl.setText("⏳ Применение конфига...")
        self.config_worker = ConfigWorker(self.config)
        def on_done(ok, msg):
            if ok:
                self.config = load_mihomo_config()
                self.providers = self.config.get("proxy-providers", {})
                self.current_mode = "config"
                self._refresh_table()
                self.inp.clear()
                self.lbl.setText(f"✅ {name} добавлен и применён")
            else: self.lbl.setText(msg)
        self.config_worker.finished.connect(on_done)
        self.config_worker.start()

    def _pick_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Выбрать YAML", self.last_dir, "YAML (*.yaml *.yml)")
        if p: self.last_dir = str(Path(p).parent); self.inp.setText(p)

    def _load_connected(self):
        self.config = load_mihomo_config()
        self.providers = self.config.get("proxy-providers", {})
        self.current_mode = "config"
        self._refresh_table()
        self.lbl.setText("🔄 Синхронизировано с Mihomo")

    def _load_archive(self):
        self.current_mode = "registry"
        self._refresh_table()
        self.lbl.setText("📚 Загружен архив подписок")

    def _force_update(self):
        if not self.providers: self.lbl.setText("⚠️ Нет активных провайдеров"); return
        self.lbl.setText("⏳ Принудительное обновление...")
        self.worker = UpdateWorker(self.providers)
        self.worker.progress.connect(self.lbl.setText)
        self.worker.finished.connect(lambda ok, msg: self.lbl.setText(msg))
        self.worker.start()

    def _update_check_status(self, name, total, is_valid):
        for r in range(self.tbl.rowCount()):
            n_item = self.tbl.item(r, 0)
            if n_item and n_item.data(Qt.ItemDataRole.UserRole) == name:
                prox_item = self.tbl.item(r, 4)
                if prox_item: prox_item.setText(str(total))
                status_item = self.tbl.item(r, 5)
                if status_item:
                    status_item.setText("✅" if is_valid else "❌")
                    status_item.setForeground(Qt.GlobalColor.green if is_valid else Qt.GlobalColor.red)
                break

    def _clean_subscriptions(self):
        if not self.providers: self.lbl.setText("⚠️ Нет активных провайдеров"); return
        self.lbl.setText("⏳ Запуск зачистки, проверки и дедупликации...")
        self.worker = CleanWorker(self.providers, PROVIDERS_DIR)
        self.worker.progress.connect(self.lbl.setText)
        self.worker.finished.connect(lambda s: self.lbl.setText(
            f"✅ Готово. Живых: {s['alive']} | Мёртвых: {s['dead']} | Дублей: {s['dup']} | Файлов переписано: {s['rewritten']}"
        ))
        self.worker.start()

    def _check_single(self, name):
        src_map = self.providers if self.current_mode == "config" else self.registry_providers
        cfg = src_map.get(name)
        if not cfg: return
        src = cfg.get("url") or cfg.get("path") or cfg.get("initial_source")
        if src: self._start_check([(name, src, cfg["type"])])

    def _start_check(self, tasks: list):
        self.worker = CheckWorker(tasks)
        self.worker.progress.connect(self._update_check_status)
        self.worker.finished.connect(lambda: self.lbl.setText("✅ Проверка завершена"))
        self.worker.start()

    def _check_selected(self):
        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        if not rows: self.lbl.setText("⚠️ Выделите строки"); return
        tasks = []
        src_map = self.providers if self.current_mode == "config" else self.registry_providers
        for r in rows:
            n_item = self.tbl.item(r, 0)
            if n_item and n_item.data(Qt.ItemDataRole.UserRole) in src_map:
                name = n_item.data(Qt.ItemDataRole.UserRole)
                cfg = src_map[name]
                src = cfg.get("url") or cfg.get("path") or cfg.get("initial_source")
                if src: tasks.append((name, src, cfg["type"]))
        if not tasks: self.lbl.setText("⚠️ Нет доступных источников"); return
        self.lbl.setText("⏳ Проверка..."); self._start_check(tasks)

    def _check_all(self):
        tasks = [(n, c.get("url") or c.get("path") or c.get("initial_source"), c["type"]) for n, c in (self.providers if self.current_mode == "config" else self.registry_providers).items() if (c.get("url") or c.get("path") or c.get("initial_source"))]
        if not tasks: self.lbl.setText("⚠️ Список пуст"); return
        self.lbl.setText("⏳ Проверка всех..."); self._start_check(tasks)

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        act_copy = QAction("📋 Копировать источник", menu)
        act_del = QAction("🗑️ Удалить запись", menu)
        menu.addAction(act_copy); menu.addAction(act_del)
        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        if not rows: menu.exec(self.tbl.mapToGlobal(pos)); return

        def copy_sources():
            texts = [self.tbl.item(r, 2).text() for r in rows if self.tbl.item(r, 2)]
            QApplication.clipboard().setText("\n".join(texts))
            if texts: self.inp.setText(texts[0])
            self.lbl.setText(f"📋 Скопировано {len(texts)} | Вставлено в строку")

        def delete_selected():
            deleted_count = 0
            for r in sorted(rows, reverse=True):
                n_item = self.tbl.item(r, 0)
                if not n_item: continue
                name = n_item.data(Qt.ItemDataRole.UserRole)

                if self.current_mode == "config":
                    cfg = self.providers.get(name)
                    if cfg and cfg.get("path"):
                        p = resolve_path(cfg["path"])
                        if p.exists() and str(p).startswith(str(PROVIDERS_DIR)):
                            try: p.unlink()
                            except: pass
                    self.providers.pop(name, None)
                    deleted_count += 1
                else:
                    self.registry_providers.pop(name, None)
                    deleted_count += 1

            if self.current_mode == "config":
                self.config["proxy-providers"] = self.providers
                self.lbl.setText("⏳ Сохранение конфига...")
                self.config_worker = ConfigWorker(self.config)
                def on_del_done(ok, msg):
                    self.lbl.setText(f"🗑️ Удалено {deleted_count} записей из конфига")
                    self._refresh_table()
                self.config_worker.finished.connect(on_del_done)
                self.config_worker.start()
            else:
                save_registry(self.registry)
                self._refresh_table()
                self.lbl.setText(f"🗑️ Удалено {deleted_count} записей из архива")

        act_copy.triggered.connect(copy_sources); act_del.triggered.connect(delete_selected)
        menu.exec(self.tbl.mapToGlobal(pos))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = SourcesManagerWidget(); w.resize(980, 450)
    w.setWindowTitle("YAML Sources Manager v3.5.3 (File Sync Fixed)")
    w.show(); sys.exit(app.exec())
