#!/usr/bin/env python3
"""
proxy_inspector.py v0.11.0 (Simplified & Pool-Proxy Driven)
✅ Убраны: GeoIPCache, _extract_ip_from_name, кнопка верификации, regex
✅ Добавлено: авто-создание pool-proxy.json, чтение IP из него
✅ Таблица: фиксированные строки, GEO всегда зелёное при успехе, серое при отсутствии
"""
import sys, time, threading, json, requests
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
                             QLabel, QHeaderView, QAbstractItemView, QMenu, QSizePolicy,
                             QFrame)
from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QClipboard, QAction, QBrush, QColor, QFont

# === 📡 КОНФИГУРАЦИЯ И ПУТИ ===
API_BASE = "http://127.0.0.1:9090"
API_SECRET = ""
HEADERS_API = {"Authorization": f"Bearer {API_SECRET}"} if API_SECRET else {}
BASE_DIR = Path(__file__).resolve().parent
DIR_PROXY = BASE_DIR / "proxy"
DIR_PROXY.mkdir(exist_ok=True)
POOL_PROXY_FILE = DIR_PROXY / "pool-proxy.json"
if not POOL_PROXY_FILE.exists():
    POOL_PROXY_FILE.write_text("{}", encoding="utf-8")

GEO_API = "http://ip-api.com/json/"
GEO_HEADERS = {"User-Agent": "MH-CONTROL/0.11.0"}

# === 🔧 УТИЛИТЫ ===
def _fmt_bytes(b: int) -> str:
    if b < 1024: return f"{b}B"
    if b < 1024**2: return f"{b/1024:.1f}KB"
    if b < 1024**3: return f"{b/1024**2:.1f}MB"
    return f"{b/1024**3:.2f}GB"

def _fmt_duration(iso: str) -> str:
    try:
        start = time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
        diff = int(time.time() - start)
        m, s = divmod(diff, 60)
        return f"{m}m {s}s" if m > 0 else f"{s}s"
    except: return "—"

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
                rows = []
                for c in conns:
                    m = c.get("metadata", {})
                    proc = m.get("process") or m.get("sourceIP", "?")
                    host = m.get("host") or m.get("destinationIP", "?")
                    chains = c.get("chains", [])
                    proxy = chains[0] if chains else "DIRECT"
                    up, down = c.get("upload", 0), c.get("download", 0)
                    dur = _fmt_duration(c.get("start", ""))
                    rows.append((proc, host, proxy, dur, f"↑{_fmt_bytes(up)} ↓{_fmt_bytes(down)}"))
                self.data_ready.emit(rows)
            except requests.exceptions.ConnectionError:
                self.error.emit("⏸️ API недоступен")
                break
            except Exception as e:
                self.error.emit(f"⚠️ {str(e)}")
                break
            time.sleep(2)

class InspectorWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    progress = pyqtSignal(str)
    def __init__(self, name: str = None, only_delay: bool = False, stop_flag: threading.Event = None):
        super().__init__()
        self.name, self.only_delay = name, only_delay
        self.stop_flag = stop_flag or threading.Event()

    def run(self):
        try:
            if not self.name or self.stop_flag.is_set(): return
            if self.only_delay:
                r = requests.get(f"{API_BASE}/proxies/{self.name}/delay?url=https://www.gstatic.com/generate_204&timeout=3000", headers=HEADERS_API, timeout=5)
                r.raise_for_status()
                self.finished.emit({"action": "ping", "delay": r.json().get("delay")})
                return

            # 1. Чтение IP из pool-proxy.json
            pool_data = {}
            try:
                txt = POOL_PROXY_FILE.read_text(encoding="utf-8").strip()
                pool_data = json.loads(txt) if txt else {}
            except: pool_data = {}

            ip = pool_data.get(self.name)
            if not ip:
                self.finished.emit({
                    "action": "full", "name": self.name, "type": "?", "provider": "—",
                    "alive": False, "udp": False, "xudp": False, "tfo": False,
                    "delay": None, "lat_avg": None, "lat_min": None, "lat_max": None,
                    "geo": {"ip": "—", "country_code": "—", "country_name": "—",
                            "city": "—", "region": "—", "org": "—", "asn": "—",
                            "status": "📭 Нет в pool-proxy.json"},
                    "history": []
                })
                return

            # 2. GEO-запрос (прямой, т.к. IP уже верифицирован источником)
            self.progress.emit("🌐 Загрузка GEO...")
            geo = {"ip": ip, "country_code": "—", "country_name": "—", "city": "—",
                   "region": "—", "org": "—", "asn": "—", "status": "⏳ Загрузка..."}
            try:
                r = requests.get(f"{GEO_API}{ip}?fields=status,country,countryCode,regionName,city,isp,org,as,timezone", timeout=6, headers=GEO_HEADERS)
                r.raise_for_status()
                d = r.json()
                if d.get("status") == "success":
                    asn = d.get("as", "")
                    geo = {
                        "ip": d.get("query", ip),
                        "country_code": d.get("countryCode", "—"),
                        "country_name": d.get("country", "—"),
                        "city": d.get("city", "—"),
                        "region": d.get("regionName", "—"),
                        "org": d.get("org") or d.get("isp", "—"),
                        "asn": asn.split(" ")[0] if asn else "—",
                        "status": "✅ Верифицировано"
                    }
            except: geo["status"] = "⚠️ API недоступен"

            # 3. Метаданные и пинг из Mihomo
            self.progress.emit("⏳ Загрузка меты...")
            meta = requests.get(f"{API_BASE}/proxies/{self.name}", headers=HEADERS_API, timeout=5).json()

            self.progress.emit("⏳ Тест задержки...")
            dl = requests.get(f"{API_BASE}/proxies/{self.name}/delay?url=https://www.gstatic.com/generate_204&timeout=3000", headers=HEADERS_API, timeout=5).json().get("delay")

            hist = meta.get("history", [])
            valid = [h["delay"] for h in hist if h.get("delay", 0) > 0]

            self.finished.emit({
                "action": "full", "name": meta.get("name", self.name), "type": meta.get("type","?").upper(),
                "provider": meta.get("provider","—"), "alive": meta.get("alive", False),
                "udp": meta.get("udp", False), "xudp": meta.get("xudp", False), "tfo": meta.get("tfo", False),
                "delay": dl, "lat_avg": int(sum(valid)/len(valid)) if valid else None,
                "lat_min": min(valid) if valid else None, "lat_max": max(valid) if valid else None,
                "geo": geo, "history": hist[-10:]
            })
        except requests.exceptions.ConnectionError:
            self.error.emit("❌ API Mihomo недоступен")
        except Exception as e:
            self.error.emit(f"⚠️ Ошибка: {str(e)}")

# === 🖥️ UI + LOGIC ===
class ProxyInspectorWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.stop_flag = threading.Event()
        self.conn_worker = None
        self.inspector_worker = None
        self.current_data = {}
        self.current_proxy_name = ""
        self._init_ui()
        self._start_conn_poller()

    def closeEvent(self, event):
        self.stop_flag.set()
        super().closeEvent(event)

    def _init_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.btn_file = QPushButton("📂 Импорт")
        self.btn_paste = QPushButton("📋 Вставить")
        self.btn_add = QPushButton("➕ Авто")
        self.inp = QLineEdit()
        self.inp.setPlaceholderText("Имя прокси или оставьте пустым для авто-поиска")
        top.addWidget(self.btn_file); top.addWidget(self.btn_paste); top.addWidget(self.btn_add)
        top.addWidget(self.inp, stretch=1)
        lay.addLayout(top)

        tables_layout = QHBoxLayout()
        tables_layout.setSpacing(10)
        self.conn_tbl = QTableWidget()
        self.conn_tbl.setColumnCount(5)
        self.conn_tbl.setHorizontalHeaderLabels(["🔄 Процесс", "🌐 Хост/Домен", "🔗 Прокси", "⏱️ Время", "📊 Трафик"])
        self.conn_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.conn_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for i in range(2, 5): self.conn_tbl.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
        self.conn_tbl.setColumnWidth(0, 100); self.conn_tbl.setColumnWidth(2, 120)
        self.conn_tbl.setColumnWidth(3, 70); self.conn_tbl.setColumnWidth(4, 90)
        self.conn_tbl.setAlternatingRowColors(True)
        self.conn_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.conn_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.conn_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conn_tbl.customContextMenuRequested.connect(self._show_conn_context_menu)
        tables_layout.addWidget(self.conn_tbl, stretch=1)

        right_side = QVBoxLayout()
        right_side.setSpacing(6)
        self.compliance_frame = QFrame()
        comp_lay = QHBoxLayout(self.compliance_frame)
        comp_lay.setContentsMargins(10, 6, 10, 6)
        self.lbl_compliance = QLabel("🎯 Критерии отбора: не заданы")
        self.lbl_compliance.setStyleSheet("color: #555; font-size: 13px;")
        comp_lay.addWidget(self.lbl_compliance, stretch=1)
        right_side.addWidget(self.compliance_frame)

        self.details_tbl = QTableWidget()
        self.details_tbl.setColumnCount(2)
        self.details_tbl.setHorizontalHeaderLabels(["📋 Параметр", "📊 Значение"])
        self.details_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.details_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.details_tbl.setColumnWidth(0, 200)
        self.details_tbl.setAlternatingRowColors(True)
        self.details_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.details_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.details_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.details_tbl.customContextMenuRequested.connect(self._show_details_context_menu)
        right_side.addWidget(self.details_tbl, stretch=1)
        tables_layout.addLayout(right_side, stretch=1)
        lay.addLayout(tables_layout)

        bot = QHBoxLayout()
        self.btn_search = QPushButton("🔍 Авто-поиск")
        self.btn_stop = QPushButton("🛑 Стоп")
        self.btn_clear = QPushButton("🗑️ Очистить")
        self.btn_working = QPushButton("⚡ Тест пинга")
        self.btn_yaml = QPushButton("💾 Сохранить")
        self.btn_stop.setEnabled(False)
        for btn in [self.btn_search, self.btn_stop, self.btn_clear, self.btn_working, self.btn_yaml]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            bot.addWidget(btn)
        lay.addLayout(bot)

        self.lbl = QLabel("🟢 Готово. v0.11.0 (Simplified)")
        self.lbl.setWordWrap(True)
        self.lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        lay.addWidget(self.lbl)

        self.btn_file.clicked.connect(lambda: self.lbl.setText("⏳ Импорт: заглушка"))
        self.btn_paste.clicked.connect(lambda: self.inp.setText(QApplication.clipboard().text().strip()))
        self.btn_add.clicked.connect(self._start_inspect)
        self.btn_search.clicked.connect(self._auto_detect_and_fetch)
        self.btn_stop.clicked.connect(self._stop)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_working.clicked.connect(self._ping_only)
        self.btn_yaml.clicked.connect(self._save_json)
        self.inp.returnPressed.connect(self._start_inspect)
        self.conn_tbl.cellClicked.connect(self._on_conn_click)

    def _start_conn_poller(self):
        self.stop_flag.clear()
        self.conn_worker = ConnectionsWorker(self.stop_flag)
        self.conn_worker.data_ready.connect(self._update_conn_table)
        self.conn_worker.error.connect(lambda e: self.lbl.setText(e) if "недоступен" not in e else self.lbl.setText("🔄 Ожидание API..."))
        self.conn_worker.start()

    def _update_conn_table(self, rows: list):
        self.conn_tbl.setRowCount(0)
        for proc, host, proxy, dur, traffic in rows:
            r = self.conn_tbl.rowCount()
            self.conn_tbl.insertRow(r)
            self.conn_tbl.setItem(r, 0, QTableWidgetItem(proc))
            self.conn_tbl.setItem(r, 1, QTableWidgetItem(host))
            pi = QTableWidgetItem(proxy)
            if proxy != "DIRECT": pi.setForeground(QBrush(QColor("#2980b9")))
            self.conn_tbl.setItem(r, 2, pi)
            self.conn_tbl.setItem(r, 3, QTableWidgetItem(dur))
            self.conn_tbl.setItem(r, 4, QTableWidgetItem(traffic))
        if rows: self.lbl.setText(f"🌐 Активных сессий: {len(rows)} | Обновлено: {time.strftime('%H:%M:%S')}")

    def _on_conn_click(self, row, col):
        proxy_item = self.conn_tbl.item(row, 2)
        if not proxy_item: return
        name = proxy_item.text()
        if name in ("DIRECT", "REJECT", "—"):
            self.lbl.setText("⚠️ Трафик идёт напрямую или заблокирован")
            return
        self.inp.setText(name)
        self.lbl.setText(f"⏳ Загрузка данных для {name}...")
        self._set_buttons(False, True)
        self._fetch_worker(name)

    def _auto_detect_and_fetch(self):
        self.stop_flag.clear()
        self.lbl.setText("⏳ Поиск активной ноды...")
        self._set_buttons(False, True)
        try:
            proxies = requests.get(f"{API_BASE}/proxies", headers=HEADERS_API, timeout=5).json().get("proxies", {})
            target = None
            for g in ["GLOBAL", "Proxy", "🔰 Proxy", "♻️ Auto", "🚀 Select", "🌍 Прокси"]:
                if g in proxies and proxies[g].get("now"): target = proxies[g]["now"]; break
            if not target:
                for n, d in proxies.items():
                    if d.get("type") in ("Selector", "URLTest", "Fallback") and d.get("now"): target = d["now"]; break
            if not target: raise ValueError("Активная нода не найдена")
            self.inp.setText(target)
            self.lbl.setText(f"✅ {target}. Загружаю...")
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

    def _fetch_worker(self, name: str):
        self.inspector_worker = InspectorWorker(name, stop_flag=self.stop_flag)
        self.inspector_worker.progress.connect(self.lbl.setText)
        self.inspector_worker.finished.connect(self._on_done)
        self.inspector_worker.error.connect(self._on_error)
        self.inspector_worker.start()

    def _on_done(self, data: dict):
        self._set_buttons(True, False)
        if data.get("action") == "ping":
            self._update_delay_cell(data['delay'])
            self.lbl.setText(f"✅ Пинг обновлён: {time.strftime('%H:%M:%S')}")
            return

        self.current_data = data
        self.current_proxy_name = data.get("name", "")
        self.details_tbl.setRowCount(0)

        g = data.get("geo", {})
        is_verified = g.get("status", "").startswith("✅")
        geo_color = "#27ae60" if is_verified else "#95a5a6"

        opts = " ".join(filter(None, ["🌊UDP" if data.get("udp") else "", "🌀XUDP" if data.get("xudp") else "", "🔥TFO" if data.get("tfo") else ""])) or "—"

        rows = [
            ("🏷️ Имя прокси", data["name"]), ("📡 Тип", data.get("type", "—")),
            ("📦 Провайдер", data.get("provider", "—")),
            ("🟢 Статус", "🟢 Alive" if data.get("alive") else "🔴 Down"),
            ("🔧 Опции", opts),
            ("⚡ Текущий пинг", f"{data.get('delay', '—')} мс" if data.get('delay') is not None else "⚪ N/A"),
            ("📉 Средний пинг", f"{data.get('lat_avg', '—')} мс" if data.get('lat_avg') else "⚪ N/A"),
            ("🌍 Страна", f"{g.get('country_code', '—')} {g.get('country_name', '—')}"),
            ("🏙️ Город", f"{g.get('city', '—')}, {g.get('region', '—')}"),
            ("🏢 ISP/Org", g.get("org", "—")),
            ("🔗 ASN", f"AS{g.get('asn', '—')}"),
            ("🌐 Outbound IP", g.get("ip", "—")),
            ("🔍 Статус GEO", g.get("status", "Не определено"))
        ]

        hist = data.get("history", [])
        if hist:
            hist_str = "\n".join([f"• {h.get('time','?').replace('T',' ')[:16]} | {h.get('delay',0)} мс" for h in hist[-5:]])
            rows.append(("📈 Последние тесты", hist_str))
        else: rows.append(("📈 История", "📭 Нет данных"))

        for param, value in rows:
            r = self.details_tbl.rowCount(); self.details_tbl.insertRow(r)
            p_item = QTableWidgetItem(param)
            p_item.setForeground(QBrush(QColor("#2980b9"))); p_item.setFont(QFont("", 10, QFont.Weight.Bold))
            self.details_tbl.setItem(r, 0, p_item)
            v_item = QTableWidgetItem(str(value)); v_item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

            if "пинг" in param.lower() and "N/A" not in str(value):
                self._color_cell_by_ping(v_item, value)
            elif "Статус GEO" in param:
                v_item.setForeground(QBrush(QColor(geo_color)))
            elif is_verified and param in ("🌍 Страна", "🏙️ Город", "🏢 ISP/Org", "🔗 ASN", "🌐 Outbound IP"):
                v_item.setForeground(QBrush(QColor("#27ae60")))
            elif param in ("🌍 Страна", "🏙️ Город", "🏢 ISP/Org", "🔗 ASN", "🌐 Outbound IP"):
                v_item.setForeground(QBrush(QColor("#95a5a6")))

            self.details_tbl.setItem(r, 1, v_item)
        self.lbl.setText(f"✅ Данные загружены. Обновлено: {time.strftime('%H:%M:%S')}")

    def _on_ping_done(self, data):
        self._set_buttons(True, False)
        if data.get("delay") is not None and self.current_data:
            self.current_data["delay"] = data["delay"]
            self._on_done({"action": "ping", "delay": data.get("delay")})

    def _on_error(self, msg):
        self.lbl.setText(msg); self._set_buttons(True, False)

    def _stop(self):
        if self.conn_worker and self.conn_worker.isRunning():
            self.stop_flag.set(); self.lbl.setText("⏹️ Остановка поллера...")
        if self.inspector_worker and self.inspector_worker.isRunning():
            self.stop_flag.set()

    def _clear(self):
        self.conn_tbl.setRowCount(0); self.details_tbl.setRowCount(0)
        self.current_data = {}; self.current_proxy_name = ""; self.inp.clear()
        self.lbl_compliance.setText("🎯 Критерии отбора: не заданы")
        self.lbl.setText("🗑️ Очищено. Поллер соединений активен.")

    def _save_json(self):
        if not self.current_data: self.lbl.setText("⚠️ Нечего сохранять"); return
        p = DIR_PROXY / f"inspector_{self.current_proxy_name}_{int(time.time())}.json"
        p.write_text(json.dumps(self.current_data, indent=2, ensure_ascii=False), encoding="utf-8")
        self.lbl.setText(f"💾 Сохранено: {p.name}")

    def _update_delay_cell(self, delay):
        for r in range(self.details_tbl.rowCount()):
            param = self.details_tbl.item(r, 0)
            if param and "Текущий пинг" in param.text():
                val_item = self.details_tbl.item(r, 1)
                if val_item: val_item.setText(f"{delay} мс" if delay else "⚪ N/A"); self._color_cell_by_ping(val_item, delay)
                break

    def _color_cell_by_ping(self, item, value):
        if value is None or "N/A" in str(value): return
        try:
            dl = int(str(value).replace(" мс","").replace("ms",""))
            item.setForeground(QBrush(QColor("#27ae60") if dl<100 else QColor("#f39c12") if dl<250 else QColor("#c0392b")))
        except: pass

    def _set_buttons(self, search: bool, stop: bool):
        self.btn_search.setEnabled(search); self.btn_clear.setEnabled(search)
        self.btn_working.setEnabled(search); self.btn_yaml.setEnabled(search)
        self.btn_stop.setEnabled(stop)

    def _show_conn_context_menu(self, pos):
        menu = QMenu(self)
        menu.addAction("📋 Копировать прокси", lambda: self._stub())
        menu.addAction("🔍 Инспектировать", lambda: self._stub())
        menu.exec(self.conn_tbl.mapToGlobal(pos))

    def _show_details_context_menu(self, pos):
        menu = QMenu(self)
        menu.addAction("📋 Копировать значение", lambda: self._stub())
        menu.exec(self.details_tbl.mapToGlobal(pos))

    def _stub(self): self.lbl.setText("⏳ Заглушка: логика в разработке")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxyInspectorWidget()
    w.resize(1100, 540)
    w.setWindowTitle("MH-CONTROL Inspector v0.11.0 (Simplified)")
    w.show()
    sys.exit(app.exec())
