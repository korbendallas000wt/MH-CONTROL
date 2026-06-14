#!/usr/bin/env python3
"""
proxy_sources.py v2.4.0 (Core Delegation)
✅ UI-контроллер: отвечает только за интерфейс, реестр и авто-граб.
✅ Бизнес-логика (парсинг, сетевые проверки, запись в БД) полностью делегирована в core.source_worker.
✅ Кнопки "*Поиск HTML*" и "🕸️ Забрать ссылки" объединены в "🔍+️ Авто-граб".
✅ Браузер скрыт: QWebEngineView работает в фоне, прогресс в статус-баре.
✅ Инкрементальное обогащение и защита полей обрабатываются ядром.
✅ Интеграция с core.source_worker (SourceWorker).
"""
import sys, json, urllib.parse, threading, requests
from pathlib import Path
from typing import Set, List, Dict
from datetime import datetime
from urllib.parse import urlparse

from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
                             QLabel, QHeaderView, QAbstractItemView, QMessageBox,
                             QFileDialog, QMenu, QSizePolicy)
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QClipboard

from core.source_worker import SourceWorker

# ============================================================================
# 📁 КОНТРАКТЫ И ПУТИ
# ============================================================================
BASE_DIR = Path(__file__).resolve().parent
DIR_PROXY = BASE_DIR / "proxy"
DIR_GEN = BASE_DIR / "generated"
DIR_SOURCES = BASE_DIR / "Sources"
for d in [DIR_PROXY, DIR_GEN, DIR_SOURCES]: d.mkdir(parents=True, exist_ok=True)

FILE_BLACK = DIR_PROXY / "black.txt"
FILE_DEAD = DIR_PROXY / "dead.txt"
FILE_REGISTRY = DIR_SOURCES / "sources_registry.json"
FILE_YAML_EXPORT = DIR_GEN / "cleaned-proxies.yaml"
MIHOMO_TARGET = Path.home() / ".config" / "mihomo" / "cleaned-proxies.yaml"

# ============================================================================
# 🗃️ УТИЛИТЫ И РЕЕСТР
# ============================================================================
def load_set(p: Path) -> Set[str]:
    return {l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip()} if p.exists() else set()

def save_set(p: Path, s: Set[str]):
    p.write_text("\n".join(sorted(s)) + "\n", encoding="utf-8")

def load_registry() -> dict:
    if FILE_REGISTRY.exists():
        try: return json.loads(FILE_REGISTRY.read_text(encoding="utf-8"))
        except: pass
    return {"next_id": 1, "sources": {}}

def save_registry(reg: dict):
    tmp = FILE_REGISTRY.with_suffix('.tmp')
    tmp.write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE_REGISTRY)

def register_source(reg: dict, src: str, new_count: int) -> dict:
    for idx, data in reg["sources"].items():
        if data["url"] == src:
            data["total_scrapes"] += 1
            if new_count > 0:
                data["success_count"] += 1
                data["last_yield"] = new_count
            return reg
    new_id = reg["next_id"]
    reg["sources"][str(new_id)] = {
        "url": src,
        "added_at": datetime.now().isoformat(),
        "total_scrapes": 1,
        "success_count": 1 if new_count > 0 else 0,
        "last_yield": new_count
    }
    reg["next_id"] += 1
    return reg

def trigger_mihomo_update():
    try: requests.put("http://127.0.0.1:9090/providers/proxies/free-list", timeout=5)
    except: pass

# ============================================================================
# 🆕 НОРМАЛИЗАЦИЯ URL ИСТОЧНИКОВ
# ============================================================================
def _normalize_source_url(url: str) -> str:
    """
    Автоматическая конвертация URL популярных хостингов в формат raw-скачивания.
    Обрабатывает GitHub, GitLab, Pastebin, Bitbucket, Gitea/Gogs.
    """
    if not url or not url.startswith(("http://", "https://")):
        return url
    parsed = urlparse(url)
    netloc = parsed.netloc.lower()
    path = parsed.path

    # GitHub: github.com/user/repo/blob/branch/file → raw.githubusercontent.com/user/repo/branch/file
    if netloc in ("github.com", "www.github.com") and "/blob/" in path:
        parts = path.split("/blob/", 1)
        if len(parts) == 2:
            return f"https://raw.githubusercontent.com/{parts[0]}/{parts[1]}"

    # GitHub Gist: gist.github.com/user/id/raw/... → уже raw, но убираем /raw/ если есть
    if netloc in ("gist.github.com", "www.gist.github.com"):
        if "/raw/" in path:
            path = path.replace("/raw/", "/", 1)
        return f"https://gist.githubusercontent.com{path}"

    # GitLab: gitlab.com/user/repo/blob/branch/file → gitlab.com/user/repo/raw/branch/file
    if "gitlab.com" in netloc and "/blob/" in path:
        path = path.replace("/blob/", "/raw/", 1)
        return f"{parsed.scheme}://{netloc}{path}"

    # Pastebin: pastebin.com/raw/id → уже raw, но убираем /raw/ если есть
    if netloc in ("pastebin.com", "www.pastebin.com"):
        if path.startswith("/raw/"):
            path = path[5:]  # Убираем /raw/
        return f"https://pastebin.com/raw/{path.lstrip('/')}"

    # Bitbucket: bitbucket.org/user/repo/src/branch/file → bitbucket.org/user/repo/raw/branch/file
    if "bitbucket.org" in netloc and "/src/" in path:
        path = path.replace("/src/", "/raw/", 1)
        return f"{parsed.scheme}://{netloc}{path}"

    # Gitea/Gogs: аналогично GitHub
    if "/blob/" in path and any(g in netloc for g in ("gitea", "gogs")):
        parts = path.split("/blob/", 1)
        if len(parts) == 2:
            return f"{parsed.scheme}://{netloc}{parts[0]}/raw/branch/{parts[1]}"

    # Если ничего не подошло — возвращаем оригинал
    return url

# ============================================================================
# 🖥️ UI (ProxySourcesWidget)
# ============================================================================
class ProxySourcesWidget(QWidget):
    def __init__(self):
        super().__init__()
        for f in [FILE_BLACK, FILE_DEAD]:
            if not f.exists(): f.touch()

        self.black = load_set(FILE_BLACK)
        self.dead = load_set(FILE_DEAD)
        self.registry = load_registry()
        self.tasks = []
        self.stop_flag = threading.Event()
        self.worker = None
        self.last_dir = str(Path.home())
        self._browser = None
        self._grab_pending_query = None
        self._init_ui()

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10,10,10,10); lay.setSpacing(8)

        top = QHBoxLayout()
        self.btn_file = QPushButton("📂 Файл"); self.btn_paste = QPushButton("📋 Вставить")
        self.btn_add = QPushButton("➕ Добавить"); self.inp = QLineEdit()
        self.inp.setPlaceholderText("https://... или /путь/к/файлу.txt")
        top.addWidget(self.btn_file); top.addWidget(self.btn_paste); top.addWidget(self.btn_add)
        top.addWidget(self.inp, stretch=1); lay.addLayout(top)

        self.tbl = QTableWidget(); self.tbl.setColumnCount(6)
        self.tbl.setHorizontalHeaderLabels(["URL/папка", "Источник", "Прокси", "Дубль", "ЧС", "НД"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for i in range(2, 6): self.tbl.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
        self.tbl.setColumnWidth(0, 40)
        for i in range(2, 6): self.tbl.setColumnWidth(i, 75)
        self.tbl.setAlternatingRowColors(True); self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.customContextMenuRequested.connect(self._show_context_menu)
        lay.addWidget(self.tbl)

        bot = QHBoxLayout()
        self.btn_search = QPushButton("🔍 Поиск"); self.btn_stop = QPushButton("🛑 Стоп")
        self.btn_clear = QPushButton("🗑️ Очистить"); self.btn_working = QPushButton("⭐ Рабочие URL")
        self.btn_autograb = QPushButton("🔍+️ Авто-граб")
        self.btn_stop.setEnabled(False)
        for btn in [self.btn_search, self.btn_stop, self.btn_clear, self.btn_working, self.btn_autograb]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); bot.addWidget(btn)
        lay.addLayout(bot)

        self.lbl = QLabel("🟡 Готово. v2.4.0 (Core Delegation)"); lay.addWidget(self.lbl)

        self.btn_file.clicked.connect(self._pick_file)
        self.btn_paste.clicked.connect(lambda: self.inp.setText(QApplication.clipboard().text().strip()))
        self.btn_add.clicked.connect(self._add_source)
        self.btn_search.clicked.connect(self._start_search)
        self.btn_stop.clicked.connect(self._stop_search)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_working.clicked.connect(self._load_working)
        self.btn_autograb.clicked.connect(self._start_auto_grab)

    def _add_source(self, path=None):
        src = path or self.inp.text().strip()
        if not src: return

        # 🆕 Нормализация URL перед добавлением
        is_url = src.startswith(("http://", "https://"))
        if is_url:
            src_normalized = _normalize_source_url(src)
            if src_normalized != src:
                self.lbl.setText(f"🔗 Нормализован: {src[:50]}... → {src_normalized[:50]}...")
                src = src_normalized
            self.inp.setText(src)  # Обновляем поле ввода

        if not is_url and not Path(src).exists():
            self.lbl.setText("❌ Файл не найден"); return
        if any(t[0] == src for t in self.tasks):
            self.lbl.setText("⚠️ Уже в очереди"); return

        self.tasks.append((src, is_url)); r = self.tbl.rowCount(); self.tbl.insertRow(r)
        self.tbl.setItem(r, 0, QTableWidgetItem("🌐" if is_url else "📁"))
        self.tbl.setItem(r, 1, QTableWidgetItem(src))
        for i in range(2, 6): self.tbl.setItem(r, i, QTableWidgetItem("0"))
        self.inp.clear(); self.lbl.setText(f"✅ Добавлено. Источников: {len(self.tasks)}")

    def _pick_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Выбрать файл", self.last_dir, "All (*.txt *.yaml *.json *.html *.log)")
        if p: self.last_dir = str(Path(p).parent); self._add_source(p)

    def _start_search(self):
        if not self.tasks: QMessageBox.information(self, "Инфо", "Список пуст"); return
        self.stop_flag.clear()
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(False)
        self.btn_stop.setEnabled(True); self.lbl.setText("⏳ Поиск и запись в БД...")

        # 🆕 Делегирование бизнес-логики в ядро
        self.worker = SourceWorker(self.tasks, self.black, self.dead, self.stop_flag)
        self.worker.row_done.connect(self._update_row)
        self.worker.progress.connect(self.lbl.setText)
        self.worker.finished.connect(self._finalize_search)
        self.worker.start()

    def _stop_search(self):
        if self.worker and self.worker.isRunning():
            self.stop_flag.set(); self.lbl.setText("⏹️ Остановка...")

    def _clear(self):
        if self.worker and self.worker.isRunning(): QMessageBox.warning(self, "Внимание", "Сначала остановите"); return
        self.tasks.clear(); self.tbl.setRowCount(0); self.lbl.setText("🗑️ Очередь очищена")

    def _load_working(self):
        if self.worker and self.worker.isRunning(): return
        self._clear(); added = 0
        for data in self.registry.get("sources", {}).values():
            if data.get("success_count", 0) > 0: self._add_source(data["url"]); added += 1
        self.lbl.setText(f"⭐ Загружено {added} рабочих источников")

    def _update_row(self, idx, n, d, b, ds):
        if idx < self.tbl.rowCount():
            for i, v in enumerate([n, d, b, ds], 2): self.tbl.setItem(idx, i, QTableWidgetItem(str(v)))

    def _finalize_search(self, data):
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(True)
        self.btn_stop.setEnabled(False)
        for t in data["tasks"]: self.registry = register_source(self.registry, t["src"], t.get("new", 0))
        save_registry(self.registry)
        self.lbl.setText("💾 Поиск завершён. Данные в master_proxy_db.json")

    def _start_auto_grab(self):
        query = self.inp.text().strip()
        if not query:
            self.lbl.setText("⚠️ Введи запрос в поле ввода")
            return
        try:
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            from PyQt6.QtWebEngineCore import QWebEngineProfile
        except Exception as e:
            QMessageBox.warning(self, "Зависимость", f"QtWebEngine недоступен.\n{e}")
            self.lbl.setText("⚠️ Ошибка инициализации WebEngine")
            return

        self.lbl.setText(f"🕸️ Запрос: {query} ... загрузка в фоне")
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(False)

        if self._browser is None:
            self._browser = QWebEngineView()
            self._browser.setWindowTitle("🔍 MH-CONTROL Hidden Grabber")
            self._browser.resize(1, 1)
            self._browser.setVisible(False)
            self._browser.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            profile = QWebEngineProfile.defaultProfile()
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)

        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}&num=50"
        self._grab_pending_query = query
        self._browser.loadFinished.connect(self._on_page_loaded_for_grab)
        self._browser.load(QUrl(url))

    def _on_page_loaded_for_grab(self, ok: bool):
        if not ok:
            self.lbl.setText("❌ Ошибка загрузки страницы")
            for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(True)
            return

        js_code = """
        (function() {
            var links = [];
            var anchors = document.querySelectorAll('a[href]');
            for(var i=0; i<anchors.length; i++) {
                var href = anchors[i].href;
                if(href && !href.startsWith('javascript:')) links.push(href);
            }
            return links;
        })()
        """
        self._browser.page().runJavaScript(js_code, self._on_links_extracted)

    def _on_links_extracted(self, urls):
        try: self._browser.loadFinished.disconnect(self._on_page_loaded_for_grab)
        except: pass
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(True)

        if not urls or not isinstance(urls, list):
            self.lbl.setText("⚠️ Ссылки не найдены")
            return

        added = 0; skipped = 0
        for u in urls:
            if '/url?' in u:
                try:
                    parsed = urllib.parse.urlparse(u)
                    qs = urllib.parse.parse_qs(parsed.query)
                    if 'url' in qs: u = qs['url'][0]
                except: pass
            u = u.strip()
            if not u.startswith(('http://', 'https://')): continue
            if any(b in u for b in ('google.com/search', 'accounts.google', 'policies.google',
                                    'support.google', 'youtube.com', 'twitter.com', 'facebook.com',
                                    '.jpg', '.png', '.css', '.js')):
                skipped += 1; continue
            if any(t[0] == u for t in self.tasks): continue

            # 🆕 Нормализация URL перед добавлением
            u_normalized = _normalize_source_url(u)
            if u_normalized != u:
                self.lbl.setText(f"🔗 Нормализован: {u[:50]}... → {u_normalized[:50]}...")
            self._add_source(u_normalized)
            added += 1

        self.lbl.setText(f"✅ Авто-граб: +{added} источников (пропущено {skipped}) | Запрос: {self._grab_pending_query}")
        self._grab_pending_query = None

    def _show_context_menu(self, pos):
        row = self.tbl.rowAt(pos.y())
        if row < 0: return
        menu = QMenu(self)
        menu.addAction("📋 Копировать URL", lambda: QApplication.clipboard().setText(self.tbl.item(row, 1).text()))
        menu.addAction("🗑️ Удалить строку", lambda: self._delete_row(row))
        menu.exec(self.tbl.mapToGlobal(pos))

    def _delete_row(self, row):
        self.tbl.removeRow(row)
        if row < len(self.tasks): self.tasks.pop(row)
        self.lbl.setText(f"🗑️ Строка {row+1} удалена")

    def closeEvent(self, event):
        self.stop_flag.set()
        if self._browser: self._browser.deleteLater()
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxySourcesWidget()
    w.resize(850, 420)
    w.setWindowTitle("Proxy Sources v2.4.0 (Core Delegation)")
    w.show()
    sys.exit(app.exec())
