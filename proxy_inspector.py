#!/usr/bin/env python3
"""
proxy_inspector.py v0.17.0 (GEO Diff + ASN Int + Ping History Tooltip)
✅ Кнопка  GEO: принудительное обновление, diff, подсветка расхождений, запись в БД.
✅ ASN хранится в БД как int (без "AS"). Префикс добавляется только в UI.
✅ Тултип на 📊 Средний пинг: последние 5 замеров из Mihomo history.
✅ Подсветка изменённых строк: жёлтый фон 3 сек → возврат.
"""
import sys, time, threading, json, requests, webbrowser, re
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
                             QLabel, QHeaderView, QAbstractItemView, QSizePolicy,
                             QFrame, QMenu, QGridLayout)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

try:
    from core.db_proxy import get_proxy, update_proxy
except ImportError:
    def get_proxy(slug: str): return None
    def update_proxy(slug: str, patch: dict): pass

# === 📡 КОНФИГУРАЦИЯ ===
API_BASE = "http://127.0.0.1:9090"
API_SECRET = ""
HEADERS_API = {"Authorization": f"Bearer {API_SECRET}"} if API_SECRET else {}
BASE_DIR = Path(__file__).resolve().parent
FLAGS_DIR = BASE_DIR / "assets" / "flags"

HOST_CHECK_SERVICES = {
    "🇷🇺 Be1.ru": "https://be1.ru/stat/{}",
    "🇷🇺 Check-Host": "https://check-host.cc/ru?host={}",
    "🌐 VirusTotal": "https://www.virustotal.com/gui/search/{}",
    "🌐 WHOIS": "https://who.is/whois/{}",
    "🇨🇳 Chinaz": "https://ip.chinaz.com/{}",
    "🇨🇳 IP.cn": "https://www.ip.cn/ip/{}.html"
}

# === 🔧 УТИЛИТЫ ===
def _fmt_bytes(b: int) -> str:
    if b < 1024: return f"{b}B"
    if b < 1024**2: return f"{b/1024:.1f}KB"
    if b < 1024**3: return f"{b/1024**2:.1f}MB"
    return f"{b/1024**3:.2f}GB"

def _fmt_duration(iso: str) -> str:
    try:
        if not iso: return "—"
        start = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
        diff = int(time.time() - start)
        m, s = divmod(diff, 60)
        return f"{m}m {s}s" if m > 0 else f"{s}s"
    except: return "—"

def _clean_value(v):
    if v is None: return None
    if isinstance(v, str):
        v = v.strip()
        if v in ("—", "-", "", "None", "null"): return None
        return v
    return v

def _normalize_geo(geo: dict) -> dict:
    if not geo: return {}
    return {
        "country": _clean_value(geo.get("country")),
        "city": _clean_value(geo.get("city")),
        "code": _clean_value(geo.get("code") or geo.get("countryCode")),
        "region": _clean_value(geo.get("region")),
        "org": _clean_value(geo.get("org")),
        "asn": _clean_value(geo.get("asn"))
    }

def _normalize_db_data(data: dict) -> dict:
    if not data: return {}
    normalized = {}
    for k, v in data.items():
        if k == "geo": normalized[k] = _normalize_geo(v)
        else:
            cleaned = _clean_value(v)
            if cleaned is not None: normalized[k] = cleaned
    return normalized

# === ⚙️ WORKERS ===
class ConnectionsWorker(QThread):
    data_ready = pyqtSignal(list)
    error = pyqtSignal(str)
    def __init__(self, stop_flag: threading.Event):
        super().__init__()
        self.stop_flag = stop_flag
    def run(self):
        while not self.stop_flag.is_set():
            try:
                r = requests.get(f"{API_BASE}/connections", headers=HEADERS_API, timeout=3)
                r.raise_for_status()
                conns = r.json().get("connections") or []
                if not conns:
                    time.sleep(1.5); continue
                rows = []
                now_ts = time.time()
                for c in conns:
                    m = c.get("metadata", {})
                    if not isinstance(m, dict): m = {}
                    proc = m.get("process") or m.get("sourceIP", "?")
                    host = m.get("host") or m.get("destinationIP", "?")
                    chains = c.get("chains") or []
                    proxy = chains[0] if chains else "DIRECT"
                    up = int(c.get("upload") or 0)
                    down = int(c.get("download") or 0)
                    raw_sec = 0.0
                    try:
                        start_iso = c.get("start", "")
                        if start_iso:
                            start_ts = time.mktime(time.strptime(start_iso[:19], "%Y-%m-%dT%H:%M:%S"))
                            raw_sec = now_ts - start_ts
                    except: pass
                    if up == 0 and down == 0 and raw_sec > 5.0: continue
                    rows.append((proc, host, proxy, _fmt_duration(c.get("start", "")),
                                 f"↑{_fmt_bytes(up)}", f"↓{_fmt_bytes(down)}", up, down, raw_sec))
                self.data_ready.emit(rows)
            except requests.exceptions.ConnectionError:
                self.error.emit("️ Ожидание API..."); time.sleep(3); continue
            except Exception as e:
                self.error.emit(f"⚠️ {str(e)}"); time.sleep(3); continue
            time.sleep(2)

class InspectorWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    progress = pyqtSignal(str)
    def __init__(self, name: str, only_delay: bool = False, stop_flag: threading.Event = None):
        super().__init__()
        self.name, self.only_delay = name, only_delay
        self.stop_flag = stop_flag or threading.Event()

    def run(self):
        try:
            if self.stop_flag.is_set(): return
            if self.only_delay:
                r = requests.get(f"{API_BASE}/proxies/{self.name}/delay?url=https://www.gstatic.com/generate_204&timeout=3000",
                                 headers=HEADERS_API, timeout=5)
                r.raise_for_status()
                self.finished.emit({"action": "ping", "delay": r.json().get("delay")})
                return

            meta = get_proxy(self.name)
            if not meta:
                self.finished.emit({"action": "error", "msg": f"❌ {self.name} не найден в master_proxy_db.json"})
                return

            meta = _normalize_db_data(meta)
            ip, port = meta.get("ip"), meta.get("port")
            if not ip or not port:
                self.finished.emit({"action": "error", "msg": "⚠️ В записи отсутствует IP:Port"})
                return

            geo = meta.get("geo", {})
            if not geo.get("country"):
                self.progress.emit("🌐 GEO не в базе, запрос к API...")
                try:
                    r = requests.get(f"http://ip-api.com/json/{ip}?fields=status,country,countryCode,city,regionName,org,as", timeout=5)
                    d = r.json()
                    if d.get("status") == "success":
                        geo = {
                            "country": _clean_value(d.get("country")),
                            "code": _clean_value(d.get("countryCode")),
                            "city": _clean_value(d.get("city")),
                            "region": _clean_value(d.get("regionName")),
                            "org": _clean_value(d.get("org")),
                            "asn": _clean_value((d.get("as") or "").split(" ")[0])
                        }
                except: geo = {"country": None, "code": None, "city": None, "region": None, "org": None, "asn": None}

            # Забираем history для тултипа пинга (если доступно)
            history = []
            try:
                r_hist = requests.get(f"{API_BASE}/proxies/{self.name}", headers=HEADERS_API, timeout=2)
                if r_hist.status_code == 200:
                    history = r_hist.json().get("history", [])
            except: pass

            self.finished.emit({
                "action": "full", "name": self.name, "ip": ip, "port": port,
                "type": meta.get("type", "-"), "provider": meta.get("provider"),
                "network": meta.get("network", "tcp"), "udp": meta.get("udp", False),
                "tfo": meta.get("tfo", False), "xudp": meta.get("xudp", False),
                "latency_db": meta.get("latency"), "latency_avg": meta.get("latency_avg"),
                "geo": geo, "history": history
            })
        except Exception as e:
            self.error.emit(f"⚠️ Ошибка инспектора: {str(e)}")

class GeoUpdateWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    def __init__(self, name: str, current_geo: dict, stop_flag: threading.Event):
        super().__init__()
        self.name = name
        self.current_geo = current_geo or {}
        self.stop_flag = stop_flag

    def run(self):
        try:
            meta = get_proxy(self.name)
            if not meta:
                self.error.emit("❌ Прокси не найден в БД"); return
            ip = meta.get("ip")
            if not ip:
                self.error.emit("⚠️ Нет IP для GEO запроса"); return

            r = requests.get(f"http://ip-api.com/json/{ip}?fields=status,country,countryCode,city,regionName,org,as", timeout=5)
            r.raise_for_status()
            d = r.json()
            if d.get("status") != "success":
                self.error.emit("⚠️ GEO API не ответил"); return

            new_geo = {
                "country": _clean_value(d.get("country")),
                "code": _clean_value(d.get("countryCode")),
                "city": _clean_value(d.get("city")),
                "region": _clean_value(d.get("regionName")),
                "org": _clean_value(d.get("org")),
                "asn": _clean_value((d.get("as") or "").split(" ")[0])
            }
            # ASN в базу как int
            asn_val = new_geo["asn"]
            if asn_val and re.match(r'^\d+$', str(asn_val)):
                new_geo["asn"] = int(asn_val)

            # Diff
            changes = {}
            for k in ["country", "code", "city", "region", "org", "asn"]:
                old_v = self.current_geo.get(k)
                new_v = new_geo.get(k)
                if old_v != new_v:
                    changes[k] = {"old": old_v or "—", "new": new_v or "—"}

            if changes:
                update_proxy(self.name, {"geo": new_geo})

            self.finished.emit({"action": "geo_updated", "changes": changes, "new_geo": new_geo})
        except Exception as e:
            self.error.emit(f"⚠️ Ошибка GEO: {str(e)}")

# === ️ UI + LOGIC ===
class ProxyInspectorWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.stop_flag = threading.Event()
        self.conn_worker = None
        self.inspector_worker = None
        self.geo_worker = None
        self.current_data = {}
        self.current_proxy_name = ""
        self.original_data = []
        self.filter_proc = None
        self.sort_col = None
        self.sort_desc = False
        self.current_avg_ping = None
        self.current_fresh_ping = None
        self._highlight_timer = None
        self._init_ui()
        self._start_conn_poller()

    def closeEvent(self, event):
        self.stop_flag.set()
        super().closeEvent(event)

    def _load_flag(self, code: str):
        if not code or code == "—": code = "un"
        svg_path = FLAGS_DIR / f"{code.lower()}.svg"
        if not svg_path.exists(): svg_path = FLAGS_DIR / "un.svg"
        if svg_path.exists():
            renderer = QSvgRenderer(str(svg_path))
            pixmap = QPixmap(self.lbl_flag.size())
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap); renderer.render(painter); painter.end()
            self.lbl_flag.setPixmap(pixmap)

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(8)
        top = QHBoxLayout()
        btn_block = QHBoxLayout()
        self.btn_paste = QPushButton("📋 Вставить")
        self.btn_auto = QPushButton("➕ Авто")
        btn_block.addWidget(self.btn_paste); btn_block.addWidget(self.btn_auto)
        btn_widget = QWidget(); btn_widget.setLayout(btn_block)
        self.inp = QLineEdit(); self.inp.setPlaceholderText("Имя прокси (slug из БД)")
        top.addWidget(btn_widget, stretch=1); top.addWidget(self.inp, stretch=1); lay.addLayout(top)

        tables_layout = QHBoxLayout(); tables_layout.setSpacing(10)
        self.conn_tbl = QTableWidget(); self.conn_tbl.setColumnCount(6)
        self.conn_tbl.setHorizontalHeaderLabels(["🔄 Процесс", " Хост/Домен", "🔗 Прокси", "⏱️ Время", "️ Трафик", "⬇️ Трафик"])
        for i in range(6): self.conn_tbl.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed if i!=1 else QHeaderView.ResizeMode.Stretch)
        self.conn_tbl.setColumnWidth(0, 100); self.conn_tbl.setColumnWidth(2, 120); self.conn_tbl.setColumnWidth(3, 70)
        for i in range(4, 6): self.conn_tbl.setColumnWidth(i, 75)
        self.conn_tbl.setMinimumWidth(590); self.conn_tbl.setAlternatingRowColors(True)
        self.conn_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.conn_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.conn_tbl.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.conn_tbl.cellClicked.connect(self._on_conn_click)
        self.conn_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conn_tbl.customContextMenuRequested.connect(self._show_host_menu)
        tables_layout.addWidget(self.conn_tbl, stretch=1)

        right_side = QVBoxLayout(); right_side.setSpacing(6)
        self.info_frame = QFrame()
        info_lay = QGridLayout(self.info_frame); info_lay.setContentsMargins(10, 4, 10, 4)
        info_lay.setHorizontalSpacing(16); info_lay.setVerticalSpacing(2)
        self.lbl_ipv4_title = QLabel("IPv4"); self.lbl_ipv4_title.setStyleSheet("color: #ffffff; font-size: 12pt; font-weight: normal;")
        self.lbl_ipv4_title.setAlignment(Qt.AlignmentFlag.AlignCenter); info_lay.addWidget(self.lbl_ipv4_title, 0, 0)
        self.lbl_ping_title = QLabel("пинг"); self.lbl_ping_title.setStyleSheet("color: #ffffff; font-size: 12pt; font-weight: normal;")
        self.lbl_ping_title.setAlignment(Qt.AlignmentFlag.AlignCenter); info_lay.addWidget(self.lbl_ping_title, 0, 1)
        self.lbl_ipv4_val = QLabel("000.000.000.000"); self.lbl_ipv4_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ipv4_val.setFont(QFont("DejaVu Sans Mono", 20, QFont.Weight.Bold)); self.lbl_ipv4_val.setStyleSheet("color: #222222;")
        info_lay.addWidget(self.lbl_ipv4_val, 1, 0)
        self.lbl_ping_val = QLabel("0000"); self.lbl_ping_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ping_val.setFont(QFont("DejaVu Sans Mono", 20, QFont.Weight.Bold)); self.lbl_ping_val.setStyleSheet("color: #222222;")
        info_lay.addWidget(self.lbl_ping_val, 1, 1)
        self.lbl_flag = QLabel(); self.lbl_flag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_flag.setFixedSize(90, 68); self._load_flag("un"); info_lay.addWidget(self.lbl_flag, 0, 2, 2, 1, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        right_side.addWidget(self.info_frame)

        self.details_tbl = QTableWidget(); self.details_tbl.setColumnCount(2)
        self.details_tbl.setHorizontalHeaderLabels(["📋 Параметр", " Значение"])
        self.details_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.details_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.details_tbl.setColumnWidth(0, 180); self.details_tbl.setAlternatingRowColors(True)
        self.details_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.details_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        right_side.addWidget(self.details_tbl, stretch=1)
        tables_layout.addLayout(right_side, stretch=1)
        lay.addLayout(tables_layout)

        bot = QHBoxLayout()
        self.btn_search = QPushButton("🔍 Поиск"); self.btn_stop = QPushButton("🛑 Стоп")
        self.btn_clear = QPushButton("🗑️ Очистить"); self.btn_ping = QPushButton("⚡ Тест пинга")
        self.btn_geo = QPushButton(" GEO"); self.btn_yaml = QPushButton("💾 Сохранить")
        self.btn_stop.setEnabled(False)
        for btn in [self.btn_search, self.btn_stop, self.btn_clear, self.btn_ping, self.btn_geo, self.btn_yaml]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); bot.addWidget(btn)
        lay.addLayout(bot)
        self.lbl = QLabel("🟢 Готово. v0.17.0 (GEO Diff + History Tooltip)"); self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)

        self.btn_paste.clicked.connect(lambda: self.inp.setText(QApplication.clipboard().text().strip()))
        self.btn_auto.clicked.connect(self._start_inspect)
        self.btn_search.clicked.connect(self._auto_detect_and_fetch)
        self.btn_stop.clicked.connect(self._stop)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_ping.clicked.connect(self._ping_only)
        self.btn_geo.clicked.connect(self._fetch_geo_update)
        self.btn_yaml.clicked.connect(self._save_json)
        self.inp.returnPressed.connect(self._start_inspect)

    def _start_conn_poller(self):
        self.stop_flag.clear()
        self.conn_worker = ConnectionsWorker(self.stop_flag)
        self.conn_worker.data_ready.connect(self._update_conn_table)
        self.conn_worker.error.connect(lambda e: self.lbl.setText(e) if "недоступен" not in e else self.lbl.setText("🔄 Ожидание API..."))
        self.conn_worker.start()

    def _update_conn_table(self, rows: list):
        if rows:
            self.original_data = rows
            self._apply_view_state()
            if self.original_data and self.current_proxy_name:
                self._update_status_conns()

    def _apply_view_state(self):
        if not self.original_data:
            self.conn_tbl.setRowCount(0); return
        data = self.original_data[:]
        if self.filter_proc: data = [r for r in data if r[0] == self.filter_proc]
        if self.sort_col is not None:
            if self.sort_col == 0: data.sort(key=lambda x: x[0].lower(), reverse=self.sort_desc)
            elif self.sort_col == 1: data.sort(key=lambda x: x[1].lower(), reverse=self.sort_desc)
            elif self.sort_col == 3: data.sort(key=lambda x: x[8], reverse=self.sort_desc)
            elif self.sort_col == 4: data.sort(key=lambda x: x[6], reverse=self.sort_desc)
            elif self.sort_col == 5: data.sort(key=lambda x: x[7], reverse=self.sort_desc)
        self._render_conn_table(data)
        dir_arrow = "↓" if self.sort_desc else "↑"
        status = f"🎯 Фильтр: {self.filter_proc} | Сортировка: {self.conn_tbl.horizontalHeaderItem(self.sort_col).text()} {dir_arrow}" if self.sort_col else "🎯 Критерии отбора: не заданы"
        if not self.inspector_worker or not self.inspector_worker.isRunning():
            self.lbl.setText(status)

    def _render_conn_table(self, rows: list):
        self.conn_tbl.setRowCount(0)
        for proc, host, proxy, dur_str, up_str, down_str, *_ in rows:
            r = self.conn_tbl.rowCount(); self.conn_tbl.insertRow(r)
            self.conn_tbl.setItem(r, 0, QTableWidgetItem(proc))
            self.conn_tbl.setItem(r, 1, QTableWidgetItem(host))
            pi = QTableWidgetItem(proxy)
            if proxy in ("DIRECT", "REJECT"): pi.setForeground(QBrush(QColor("#7f8c8d")))
            else: pi.setForeground(QBrush(QColor("#2980b9")))
            self.conn_tbl.setItem(r, 2, pi)
            self.conn_tbl.setItem(r, 3, QTableWidgetItem(dur_str))
            self.conn_tbl.setItem(r, 4, QTableWidgetItem(up_str))
            self.conn_tbl.setItem(r, 5, QTableWidgetItem(down_str))

    def _on_header_clicked(self, logical_index: int):
        if not self.original_data: return
        if self.sort_col == logical_index: self.sort_desc = not self.sort_desc
        else: self.sort_col = logical_index; self.sort_desc = logical_index in (3, 4, 5)
        if logical_index == 0: self.filter_proc = None; self.sort_desc = False
        self._apply_view_state()

    def _on_conn_click(self, row, col):
        proc_item = self.conn_tbl.item(row, 0); proxy_item = self.conn_tbl.item(row, 2)
        if not proxy_item: return
        name = proxy_item.text()
        if col == 0 and proc_item: self.filter_proc = proc_item.text(); self.sort_col = None; self._apply_view_state(); return
        if col == 1: return
        if col == 2:
            if name in ("DIRECT", "REJECT", "—"): self.lbl.setText("⚠️ Трафик идёт напрямую или заблокирован"); return
            self.inp.setText(name); self.lbl.setText(f"⏳ Загрузка данных для {name}...")
            self._set_buttons(False, True); self._fetch_worker(name)

    def _show_host_menu(self, pos):
        item = self.conn_tbl.itemAt(pos)
        if not item or item.column() != 1: return
        host_val = item.text().strip()
        if not host_val or host_val in ("?", "—", "DIRECT", "REJECT"): return
        menu = QMenu(self)
        for label, url_template in HOST_CHECK_SERVICES.items():
            act = menu.addAction(label)
            act.triggered.connect(lambda _, u=url_template, h=host_val: webbrowser.open(u.format(h)))
        menu.exec(self.conn_tbl.mapToGlobal(pos))

    def _auto_detect_and_fetch(self):
        self.stop_flag.clear(); self.lbl.setText("⏳ Поиск активной ноды..."); self._set_buttons(False, True)
        try:
            proxies = requests.get(f"{API_BASE}/proxies", headers=HEADERS_API, timeout=5).json().get("proxies", {})
            target = None
            for g in ["GLOBAL", "Proxy", "🔰 Proxy", "♻️ Auto", "🚀 Select", "🌍 Прокси"]:
                if g in proxies and proxies[g].get("now"): target = proxies[g]["now"]; break
            if not target:
                for n, d in proxies.items():
                    if d.get("type") in ("Selector", "URLTest", "Fallback") and d.get("now"): target = d["now"]; break
            if not target: raise ValueError("Активная нода не найдена")
            self.inp.setText(target); self.lbl.setText(f"✅ {target}. Загружаю...")
            self._fetch_worker(target)
        except Exception as e:
            self.lbl.setText(f"❌ {str(e)}"); self._set_buttons(True, False)

    def _start_inspect(self):
        if not self.inp.text().strip(): self.lbl.setText("⚠️ Введите имя или нажмите Авто"); return
        self.stop_flag.clear(); self.lbl.setText("⏳ Загрузка..."); self._set_buttons(False, True)
        self._fetch_worker(self.inp.text().strip())

    def _ping_only(self):
        if not self.inp.text().strip(): self.lbl.setText("⚠️ Сначала загрузите прокси"); return
        self.stop_flag.clear(); self.lbl.setText("⏳ Тест пинга..."); self._set_buttons(False, True)
        self.inspector_worker = InspectorWorker(self.inp.text().strip(), only_delay=True, stop_flag=self.stop_flag)
        self.inspector_worker.finished.connect(self._on_ping_done)
        self.inspector_worker.error.connect(self._on_error)
        self.inspector_worker.start()

    def _fetch_geo_update(self):
        if not self.current_proxy_name: self.lbl.setText("️ Сначала загрузите прокси"); return
        self.stop_flag.clear(); self.lbl.setText(" Обновление GEO..."); self._set_buttons(False, True)
        current_geo = self.current_data.get("geo", {})
        self.geo_worker = GeoUpdateWorker(self.current_proxy_name, current_geo, self.stop_flag)
        self.geo_worker.finished.connect(self._on_geo_done)
        self.geo_worker.error.connect(self._on_error)
        self.geo_worker.start()

    def _fetch_worker(self, name: str):
        self.inspector_worker = InspectorWorker(name, stop_flag=self.stop_flag)
        self.inspector_worker.progress.connect(self.lbl.setText)
        self.inspector_worker.finished.connect(self._on_done)
        self.inspector_worker.error.connect(self._on_error)
        self.inspector_worker.start()

    def _update_status_conns(self):
        if not self.current_proxy_name: return
        active = sum(1 for r in self.original_data if r[2] == self.current_proxy_name)
        for r in range(self.details_tbl.rowCount()):
            param = self.details_tbl.item(r, 0)
            if param and "Статус" in param.text():
                val_item = self.details_tbl.item(r, 1)
                if val_item:
                    is_alive = active > 0
                    val_item.setText(f"🟢 В работе ({active})" if is_alive else "🔴 Нет сессий")
                    val_item.setForeground(QBrush(QColor("#27ae60" if is_alive else "#c0392b")))
            elif param and "Активные сессии" in param.text():
                val_item = self.details_tbl.item(r, 1)
                if val_item: val_item.setText(str(active))

    def _update_header_ping(self):
        val = self.current_fresh_ping if self.current_fresh_ping is not None else self.current_avg_ping
        txt = f"{int(val):04d}" if val is not None else "0000"
        self.lbl_ping_val.setText(txt)
        if val is not None:
            self.lbl_ping_val.setStyleSheet(f"color: {'#27ae60' if val < 100 else '#f39c12' if val < 250 else '#c0392b'};")
        else:
            self.lbl_ping_val.setStyleSheet("color: #222222;")

    def _apply_geo_highlight(self, changed_keys: list):
        """Подсвечивает строки с изменёнными GEO-полями на 3 секунды."""
        if not changed_keys: return
        rows_to_highlight = []
        for r in range(self.details_tbl.rowCount()):
            p_item = self.details_tbl.item(r, 0)
            if p_item:
                txt = p_item.text()
                if any(k in txt for k in ["Страна", "Город", "Организация", "ASN"]):
                    rows_to_highlight.append(r)

        if not rows_to_highlight: return
        for r in rows_to_highlight:
            for c in range(self.details_tbl.columnCount()):
                item = self.details_tbl.item(r, c)
                if item: item.setBackground(QBrush(QColor("#f39c12")))

        if self._highlight_timer: self._highlight_timer.stop()
        self._highlight_timer = QTimer()
        self._highlight_timer.setSingleShot(True)
        self._highlight_timer.timeout.connect(lambda: self._reset_highlight(rows_to_highlight))
        self._highlight_timer.start(3000)

    def _reset_highlight(self, rows: list):
        for r in rows:
            for c in range(self.details_tbl.columnCount()):
                item = self.details_tbl.item(r, c)
                if item: item.setBackground(QBrush(Qt.GlobalColor.transparent))

    def _on_done(self, data: dict):
        self._set_buttons(True, False)
        if data.get("action") == "ping": return

        self.current_data = data
        self.current_proxy_name = data["name"]
        self.details_tbl.setRowCount(0)

        self.current_fresh_ping = None
        self.current_avg_ping = data.get("latency_avg") or data.get("latency_db")
        self._update_header_ping()

        g = data.get("geo", {})
        ipv4_val = data.get("ip") if ":" not in str(data.get("ip", "")) else None
        ipv6_val = data.get("ip") if ":" in str(data.get("ip", "")) else None
        self.lbl_ipv4_val.setText(ipv4_val if ipv4_val else "000.000.000.000")
        self.lbl_ipv4_val.setStyleSheet(f"color: {'#27ae60' if ipv4_val else '#222222'};")
        self._load_flag(g.get("code"))

        lat_db = data.get("latency_db")
        lat_avg = data.get("latency_avg")
        opts = " ".join(filter(None, ["🌊UDP" if data.get("udp") else "", "🌀XUDP" if data.get("xudp") else "", "🔥TFO" if data.get("tfo") else ""])) or "—"
        active = sum(1 for r in self.original_data if r[2] == data["name"])

        rows = [
            ("🌍 Страна", g.get("country") or "—"),
            ("🏙️ Город", f"{g.get('city', '')}, {g.get('region', '')}".strip(", ") or "—"),
            ("🏢 Организация", g.get("org") or "—"),
            ("🟢 Статус", f"🟢 В работе ({active})" if active > 0 else "🔴 Нет сессий"),
            ("🔗 Активные сессии", str(active)),
            (" Пинг без нагрузки", f"{lat_db} мс" if lat_db is not None else "⚪ N/A"),
            (" Средний пинг", f"{lat_avg} мс" if lat_avg is not None else "⚪ N/A"),
            ("📥 Источник", data.get("provider") or "—"),
            ("📡 Тип", data.get("type") or "-"),
            ("🔌 Порт", str(data.get("port") or "—")),
            ("🔧 Опции", opts),
            (" ASN", f"AS{g.get('asn') or '—'}"),
            ("🌐 IPv4", ipv4_val or "—"),
            ("🌐 IPv6", ipv6_val or "—")
        ]

        history = data.get("history", [])
        for param, value in rows:
            r = self.details_tbl.rowCount(); self.details_tbl.insertRow(r)
            p_item = QTableWidgetItem(param); p_item.setForeground(QBrush(QColor("#2980b9"))); p_item.setFont(QFont("", 10, QFont.Weight.Bold))
            self.details_tbl.setItem(r, 0, p_item)
            v_item = QTableWidgetItem(str(value)); v_item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

            # Тултип для пинга
            if "Средний пинг" in param and history:
                last_5 = [str(h.get("delay", "?")) for h in history[-5:]]
                v_item.setToolTip(f"📜 Посл. 5 замеров (Mihomo): {', '.join(last_5)} мс")

            if "пинг" in param.lower() and "N/A" not in str(value):
                try: self._color_cell_by_ping(v_item, value)
                except: pass
            elif "Статус" in param:
                is_alive = active > 0
                v_item.setForeground(QBrush(QColor("#27ae60" if is_alive else "#c0392b")))
            self.details_tbl.setItem(r, 1, v_item)
        self.lbl.setText(f"✅ Данные загружены. Обновлено: {time.strftime('%H:%M:%S')}")

    def _on_geo_done(self, data: dict):
        self._set_buttons(True, False)
        if data.get("action") == "geo_updated":
            changes = data.get("changes", {})
            if changes:
                # Формируем сообщение о расхождениях
                diff_msg = []
                for k, v in changes.items():
                    names = {"country": "Страна", "code": "Код", "city": "Город", "region": "Регион", "org": "Организация", "asn": "ASN"}
                    diff_msg.append(f"{names.get(k, k)}: {v['old']} → {v['new']}")
                self.lbl.setText(f"✅ GEO обновлено: {' | '.join(diff_msg)}")
                # Обновляем текущие данные и перерисовываем таблицу
                self.current_data["geo"] = data["new_geo"]
                self._on_done(self.current_data)
                self._apply_geo_highlight(list(changes.keys()))
            else:
                self.lbl.setText("✅ GEO актуально, изменений нет.")
                # Всё равно обновим UI на случай если что-то не синхронизировалось
                self._on_done(self.current_data)

    def _on_ping_done(self, data):
        self._set_buttons(True, False)
        if data.get("delay") is not None:
            self.current_fresh_ping = data["delay"]
            self._update_header_ping()
            self._update_status_conns()
            self.lbl.setText(f"✅ Пинг обновлён: {time.strftime('%H:%M:%S')}")

    def _on_error(self, msg):
        self.lbl.setText(msg); self._set_buttons(True, False)

    def _stop(self):
        if self.conn_worker and self.conn_worker.isRunning(): self.stop_flag.set(); self.lbl.setText("⏹️ Остановка поллера...")
        if self.inspector_worker and self.inspector_worker.isRunning(): self.stop_flag.set()
        if self.geo_worker and self.geo_worker.isRunning(): self.stop_flag.set()

    def _clear(self):
        self.conn_tbl.setRowCount(0); self.details_tbl.setRowCount(0)
        self.current_data = {}; self.current_proxy_name = ""; self.inp.clear()
        self.original_data = []; self.filter_proc = None; self.sort_col = None
        self.current_avg_ping = None; self.current_fresh_ping = None
        self.lbl_ipv4_val.setText("000.000.000.000"); self.lbl_ipv4_val.setStyleSheet("color: #222222;")
        self.lbl_ping_val.setText("0000"); self.lbl_ping_val.setStyleSheet("color: #222222;")
        self._load_flag("un"); self.lbl.setText("🗑️ Очищено. Поллер соединений активен.")

    def _save_json(self):
        if not self.current_data: self.lbl.setText("⚠️ Нечего сохранять"); return
        p = BASE_DIR / f"inspector_{self.current_proxy_name}_{int(time.time())}.json"
        p.write_text(json.dumps(self.current_data, indent=2, ensure_ascii=False), encoding="utf-8")
        self.lbl.setText(f" Сохранено: {p.name}")

    def _color_cell_by_ping(self, item, value):
        try:
            dl = int(str(value).replace(" мс","").replace("ms",""))
            item.setForeground(QBrush(QColor("#27ae60") if dl<100 else QColor("#f39c12") if dl<250 else QColor("#c0392b")))
        except: pass

    def _set_buttons(self, search: bool, stop: bool):
        self.btn_search.setEnabled(search); self.btn_clear.setEnabled(search)
        self.btn_ping.setEnabled(search); self.btn_geo.setEnabled(search); self.btn_yaml.setEnabled(search)
        self.btn_stop.setEnabled(stop)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxyInspectorWidget(); w.resize(1100, 540)
    w.setWindowTitle("MH-CONTROL Inspector v0.17.0 (GEO Diff + History Tooltip)")
    w.show(); sys.exit(app.exec())
