#!/usr/bin/env python3
"""
proxy_manager.py v2.1.0 (created_at protection + Merged Auto-Grab + Hidden Browser)
✅ created_at: защита в PROTECTED + простановка для новых + исключение из enrich
✅ Кнопки "*Поиск HTML*" и "🕸️ Забрать ссылки" объединены в "🔍+🕸️ Авто-граб"
✅ Браузер скрыт: QWebEngineView работает в фоне, прогресс в статус-баре
✅ Инкрементальное обогащение: пустые поля в БД заполняются при повторном скрапинге
✅ Provider извлекается из домена источника (www. убирается, поддомены сохраняются)
✅ Поле type защищено от перезаписи, если уже содержит конкретный тип. Прочерк "-" = неизвестно
✅ Защита runtime-полей (geo, ping, status, score) от перезаписи менеджером
✅ Интеграция с core/db_proxy.py сохранена
"""
import sys, re, json, base64, urllib.parse, socket, threading, yaml, shutil
from pathlib import Path
from typing import Set, List, Dict, Optional
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from urllib.parse import urlparse
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
QLabel, QHeaderView, QAbstractItemView, QMessageBox,
QFileDialog, QMenu, QSizePolicy)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QUrl
from PyQt6.QtGui import QClipboard, QAction
# ============================================================================
# 🌐 БЕЗОПАСНАЯ ИНИЦИАЛИЗАЦИЯ WEBENGINE
# ============================================================================
WEBENGINE_AVAILABLE = False
try:
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEnginePage
    WEBENGINE_AVAILABLE = True
except Exception:
    pass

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
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
IP_PORT_RE = re.compile(r'(\d{1,3}(?:\.\d{1,3}){3})[:\s]+(\d{2,5})')

# ============================================================================
# 🗃️ СЛОЙ ДАННЫХ (Заглушка на случай, если core/db_proxy.py ещё не создан)
# ============================================================================
try:
    from core.db_proxy import load_master_db, update_proxy, batch_update_proxy
except ImportError:
    print("⚠️ core/db_proxy.py не найден. Использую локальные заглушки.")
    def load_master_db() -> Dict: return {}
    def update_proxy(name: str, patch: Dict): pass
    def batch_update_proxy(u: dict): pass

# ============================================================================
# 🔧 УТИЛИТЫ
# ============================================================================
def load_set(p: Path) -> Set[str]:
    return {l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip()} if p.exists() else set()

def save_set(p: Path, s: Set[str]):
    p.write_text("\n".join(sorted(s)) + "\n", encoding="utf-8")

def _make_slug(raw: str) -> str:
    m = IP_PORT_RE.match(raw)
    return f"{m.group(1).replace('.', '_')}_{m.group(2)}" if m else f"uri_{re.sub(r'[^a-zA-Z0-9\-_]', '_', raw[:24])}"

def _extract_type(raw: str) -> str:
    if raw.startswith("vmess://"): return "vmess"
    if raw.startswith("ss://"): return "ss"
    if raw.startswith("trojan://"): return "trojan"
    return "-"  # 🔀 Прочерк вместо догадки "tcp"

def _extract_provider(src: str, is_url: bool) -> str:
    """Извлекает домен источника. Убирает www., сохраняет поддомены и расширения файлов."""
    if is_url:
        netloc = urlparse(src).netloc.lower()
        if netloc.startswith("www."): netloc = netloc[4:]
        return netloc or "unknown"
    stem = Path(src).stem
    suffix = Path(src).suffix.lstrip('.')
    return f"{stem}.{suffix}" if suffix else stem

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
            if new_count > 0: data["success_count"] += 1; data["last_yield"] = new_count
            return reg
    new_id = reg["next_id"]
    reg["sources"][str(new_id)] = {"url": src, "added_at": datetime.now().isoformat(),
                                   "total_scrapes": 1, "success_count": 1 if new_count > 0 else 0, "last_yield": new_count}
    reg["next_id"] += 1
    return reg

def trigger_mihomo_update():
    try: requests.put("http://127.0.0.1:9090/providers/proxies/free-list", timeout=5)
    except: pass

def parse_uri_line(line: str) -> Optional[Dict]:
    line = line.strip()
    try:
        if line.startswith('vmess://'):
            c = json.loads(base64.b64decode(line.replace('vmess://', '').strip() + '=='))
            return {'name': c.get('ps', 'vmess'), 'type': 'vmess', 'server': c.get('add'), 'port': int(c.get('port')),
                    'uuid': c.get('id'), 'alterId': int(c.get('aid', 0)), 'cipher': c.get('scy', 'auto'),
                    'network': c.get('net', 'tcp'), 'tls': c.get('tls') == 'tls', 'udp': True}
        if line.startswith('ss://'):
            rest = line.replace('ss://', '').strip()
            if '#' in rest: rest, _ = rest.rsplit('#', 1)
            if '@' in rest: b64, hp = rest.split('@', 1); meth, pwd = base64.b64decode(b64).decode().split(':', 1)
            else: d = base64.b64decode(rest).decode(); meth_pwd, hp = d.rsplit('@', 1); meth, pwd = meth_pwd.split(':', 1)
            host, port = hp.rsplit(':', 1)
            return {'name': 'ss-proxy', 'type': 'ss', 'server': host, 'port': int(port), 'cipher': meth, 'password': pwd, 'udp': True}
    except: pass
    return None

def tcp_check(ip: str, port: int, timeout: float = 1.5) -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout)
        if s.connect_ex((ip, int(port))) != 0: s.close(); return ''
        s.close()
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout); s.connect((ip, int(port)))
        s.send(b'\x05\x01\x00'); r = s.recv(2); s.close()
        if r and r[0] == 0x05: return 'socks5'
    except: pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout); s.connect((ip, int(port)))
        s.send(f"CONNECT http://www.gstatic.com:80 HTTP/1.1\r\nHost: gstatic.com:80\r\n\r\n".encode())
        r = s.recv(16); s.close()
        if b"HTTP/1" in r and b"200" in r: return 'http'
    except: pass
    return ''

# ============================================================================
# ⚙️ WORKERS
# ============================================================================
class SearchWorker(QThread):
    row_done = pyqtSignal(int, int, int, int, int)
    progress = pyqtSignal(str)
    finished = pyqtSignal(dict)

    def __init__(self, tasks: list, black: set, dead: set, stop_flag: threading.Event):
        super().__init__()
        self.tasks, self.black, self.dead = tasks, black.copy(), dead.copy()
        self.stop_flag = stop_flag

    def run(self):
        # 🔒 Поля, которые менеджер НИКОГДА не перезаписывает
        # ✅ ДОБАВЛЕНО: "created_at"
        PROTECTED = {
            "status", "alive", "delay", "latency", "lat_avg", "lat_min", "lat_max",
            "ping_samples", "history", "geo", "last_check", "score",
            "udp", "xudp", "tfo", "tls", "source", "created_at"
        }
        stats = []
        for idx, (src, is_url) in enumerate(self.tasks):
            if self.stop_flag.is_set(): break
            try:
                content = requests.get(src, headers=HEADERS, timeout=12).text if is_url else Path(src).read_text(encoding="utf-8")
                proxies_map = {}
                raw_candidates = set()

                stripped_head = content.lstrip()[:500].lower()
                is_obvious_garbage = any(
                    stripped_head.startswith(tag) or tag in stripped_head[:50]
                    for tag in ('<!doctype', '<html', '<meta', 'dm1lc3m', 'c3M6Ly', 'dHJvamFu')
                )
                if not is_obvious_garbage and stripped_head.lstrip().startswith('[') and ']' in stripped_head[:100]:
                    is_obvious_garbage = True

                if not is_obvious_garbage:
                    try:
                        cfg = yaml.safe_load(content)
                        proxy_list = []
                        if isinstance(cfg, list): proxy_list = cfg
                        elif isinstance(cfg, dict):
                            proxy_list = cfg.get('proxies', []) or (list(cfg.values())[0] if len(cfg)==1 and isinstance(list(cfg.values())[0], list) else [])
                        for p in proxy_list:
                            if not isinstance(p, dict): continue
                            srv, port = p.get('server'), p.get('port')
                            if srv and port:
                                slug = _make_slug(f"{srv}:{port}")
                                proxies_map[slug] = {
                                    "type": p.get("type", "-"), "ip": str(srv), "port": int(port),
                                    "uuid": p.get("uuid"), "password": p.get("password"),
                                    "cipher": p.get("cipher"), "network": p.get("network", "tcp"),
                                    "tls": bool(p.get("tls")), "udp": bool(p.get("udp", True)),
                                    "alterId": int(p.get("alterId", 0)), "sni": p.get("sni"),
                                    "ws-opts": p.get("ws-opts"), "skip-cert-verify": p.get("skip-cert-verify"),
                                    "provider": _extract_provider(src, is_url),
                                    "status": "pending", "score": 0
                                }
                    except Exception as e:
                        self.progress.emit(f"⚠️ YAML skip: {str(e)[:20]}")

                if not proxies_map:
                    for m in IP_PORT_RE.finditer(content): raw_candidates.add(f"{m.group(1)}:{m.group(2)}")
                    for line in content.splitlines():
                        if line.strip().startswith(("vmess://", "ss://", "trojan://")): raw_candidates.add(line.strip())

                candidates = {}
                if proxies_map: candidates.update(proxies_map)
                else:
                    for raw in raw_candidates:
                        slug = _make_slug(raw)
                        candidates[slug] = None

                db = load_master_db()
                new, dup, blk, dead_s = 0, 0, 0, 0
                batch = {}

                for slug, patch in candidates.items():
                    raw = slug.replace('_', '.', 3).rsplit('_', 1)
                    raw = f"{raw[0]}:{raw[1]}" if len(raw)==2 else slug

                    if raw in self.black: blk += 1; continue
                    if raw in self.dead: dead_s += 1; continue

                    # 1. Парсим patch заранее, если он ещё None
                    if patch is None:
                        if raw.startswith(("vmess://", "ss://", "trojan://")):
                            p = parse_uri_line(raw)
                            patch = p if p else {"type": _extract_type(raw), "status": "pending", "score": 0}
                        else:
                            m = IP_PORT_RE.match(raw)
                            patch = {"type": _extract_type(raw), "status": "pending", "score": 0,
                                     "ip": m.group(1) if m else None, "port": int(m.group(2)) if m else None}
                        patch["provider"] = _extract_provider(src, is_url)
                        patch["source"] = src
                        patch["last_check"] = datetime.now().isoformat()
                        # ✅ НОВЫМ ЗАПИСЯМ проставляем created_at
                        patch["created_at"] = datetime.now().isoformat()

                    # 2. Проверка на дубль / инкрементальное обогащение
                    if slug in db:
                        existing = db[slug]
                        enrich = {}
                        for k, v in patch.items():
                            if k in PROTECTED: continue
                            # 🔀 Специальная защита type: не перезаписываем, если уже есть конкретный тип
                            if k == "type" and existing.get("type") not in (None, "", "-"):
                                continue
                            # ✅ created_at НИКОГДА не попадает в enrich для дублей (он уже в PROTECTED)
                            # Обогащаем только если новое значение не прочерк, а в базе пусто/прочерк
                            if v is not None and v != "-":
                                curr = existing.get(k)
                                if curr is None or curr == "" or curr == "-":
                                    enrich[k] = v
                        if enrich:
                            batch[slug] = enrich
                            dup += 1
                            continue

                    # 3. Новая запись
                    batch[slug] = patch
                    new += 1

                if batch: batch_update_proxy(batch)
                stats.append({"src": src, "new": new, "dup": dup, "blk": blk, "dead": dead_s})
                self.row_done.emit(idx, new, dup, blk, dead_s)
                self.progress.emit(f"✅ {Path(src).name if not is_url else src.split('/')[-1][:30]}")
            except Exception as e:
                self.progress.emit(f"❌ {str(e)[:50]}")
                stats.append({"src": src, "new": 0, "dup": 0, "blk": 0, "dead": 0})
        self.finished.emit({"tasks": stats})

# ============================================================================
# 🖥️ UI
# ============================================================================
class ProxyManagerWidget(QWidget):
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
        self._browser = None  # ✅ Инициализируем скрытый браузер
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
        # ✅ ОБЪЕДИНЁННАЯ КНОПКА
        self.btn_autograb = QPushButton("🔍+🕸️ Авто-граб")
        self.btn_stop.setEnabled(False)
        for btn in [self.btn_search, self.btn_stop, self.btn_clear, self.btn_working, self.btn_autograb]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); bot.addWidget(btn)
        lay.addLayout(bot)

        self.lbl = QLabel("🟡 Готово. v2.1.0 (created_at + Hidden Auto-Grab)"); lay.addWidget(self.lbl)

        self.btn_file.clicked.connect(self._pick_file)
        self.btn_paste.clicked.connect(lambda: self.inp.setText(QApplication.clipboard().text().strip()))
        self.btn_add.clicked.connect(self._add_source)
        self.btn_search.clicked.connect(self._start_search)
        self.btn_stop.clicked.connect(self._stop_search)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_working.clicked.connect(self._load_working)
        # ✅ Новая логика для объединённой кнопки
        self.btn_autograb.clicked.connect(self._start_auto_grab)

    def _add_source(self, path=None):
        src = path or self.inp.text().strip()
        if not src: return
        is_url = src.startswith(("http://", "https://"))
        if not is_url and not Path(src).exists(): self.lbl.setText("❌ Файл не найден"); return
        if any(t[0] == src for t in self.tasks): self.lbl.setText("⚠️ Уже в очереди"); return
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
        self.worker = SearchWorker(self.tasks, self.black, self.dead, self.stop_flag)
        self.worker.row_done.connect(self._update_row)
        self.worker.progress.connect(self.lbl.setText)
        self.worker.finished.connect(self._finalize_search)
        self.worker.start()

    def _stop_search(self):
        if self.worker and self.worker.isRunning(): self.stop_flag.set(); self.lbl.setText("⏹️ Остановка...")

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
            for i, v in enumerate([n,d,b,ds], 2): self.tbl.setItem(idx, i, QTableWidgetItem(str(v)))

    def _finalize_search(self, data):
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(True)
        self.btn_stop.setEnabled(False)
        for t in data["tasks"]: self.registry = register_source(self.registry, t["src"], t.get("new",0))
        save_registry(self.registry)
        self.lbl.setText(f"💾 Поиск завершён. Данные в master_proxy_db.json")

    # ✅ ОБЪЕДИНЁННЫЙ МЕТОД: поиск + скрытый граб ссылок
    def _start_auto_grab(self):
        query = self.inp.text().strip()
        if not query:
            self.lbl.setText("⚠️ Введи запрос в поле ввода")
            return
        if not WEBENGINE_AVAILABLE:
            QMessageBox.warning(self, "Зависимость", "Модуль PyQt6-WebEngine не найден.\nУстановите: pip install PyQt6-WebEngine")
            self.lbl.setText("⚠️ QtWebEngine недоступен")
            return

        self.lbl.setText(f"🕸️ Запрос: {query} ... загрузка в фоне")
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(False)

        # ✅ Создаём браузер, но НЕ показываем его
        if self._browser is None:
            from PyQt6.QtWebEngineCore import QWebEngineProfile
            self._browser = QWebEngineView()
            self._browser.setWindowTitle("🔍 MH-CONTROL Hidden Grabber")
            self._browser.resize(1, 1)  # минимальный размер
            self._browser.setVisible(False)  # ✅ СКРЫВАЕМ
            # Отключаем контекстное меню и другие взаимодействия
            self._browser.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
            # Профиль без кэша для чистоты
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
        # ✅ Отписываемся от сигнала, чтобы не накапливать
        try: self._browser.loadFinished.disconnect(self._on_page_loaded_for_grab)
        except: pass

        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_autograb]: btn.setEnabled(True)

        if not urls or not isinstance(urls, list):
            self.lbl.setText("⚠️ Ссылки не найдены")
            return

        added = 0
        skipped = 0
        for u in urls:
            # Распаковка /url?q=...
            if '/url?' in u:
                try:
                    parsed = urllib.parse.urlparse(u)
                    qs = urllib.parse.parse_qs(parsed.query)
                    if 'url' in qs: u = qs['url'][0]
                except: pass

            u = u.strip()
            if not u.startswith(('http://', 'https://')): continue
            # Фильтр мусора
            if any(b in u for b in ('google.com/search', 'accounts.google', 'policies.google',
                                    'support.google', 'youtube.com', 'twitter.com', 'facebook.com',
                                    '.jpg', '.png', '.css', '.js')):
                skipped += 1; continue
            if any(t[0] == u for t in self.tasks): continue

            self._add_source(u)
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
    w = ProxyManagerWidget(); w.resize(850, 420)
    w.setWindowTitle("Proxy Manager v2.1.0 (created_at + Hidden Auto-Grab)")
    w.show(); sys.exit(app.exec())
