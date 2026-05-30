#!/usr/bin/env python3
"""
proxy_inspector.py v0.19.0 (Refactored UI: 3-col table, focused layout)
Детальный инспектор прокси, пинг, GEO.
"""
import sys, time, threading, json, requests, re
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
                             QTableWidget, QTableWidgetItem, QLabel, QHeaderView,
                             QAbstractItemView, QSizePolicy, QFrame, QGridLayout)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

try:
    from core.db_proxy import get_proxy, update_proxy
except ImportError:
    def get_proxy(slug: str): return None
    def update_proxy(slug: str, patch: dict): pass

API_BASE = "http://127.0.0.1:9090"
API_SECRET = ""
HEADERS_API = {"Authorization": f"Bearer {API_SECRET}"} if API_SECRET else {}
BASE_DIR = Path(__file__).resolve().parent
FLAGS_DIR = BASE_DIR / "assets" / "flags"

def _clean_value(v):
    if v is None: return None
    if isinstance(v, str):
        v = v.strip()
        if v in ("—", "-", "", "None", "null"): return None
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
                r = requests.get(f"{API_BASE}/proxies/{self.name}/delay?url=https://www.gstatic.com/generate_204&timeout=3000", headers=HEADERS_API, timeout=5)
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
                        geo = {"country": _clean_value(d.get("country")), "code": _clean_value(d.get("countryCode")),
                               "city": _clean_value(d.get("city")), "region": _clean_value(d.get("regionName")),
                               "org": _clean_value(d.get("org")), "asn": _clean_value((d.get("as") or "").split(" ")[0])}
                except: geo = {"country": None, "code": None, "city": None, "region": None, "org": None, "asn": None}
            history = []
            try:
                r_hist = requests.get(f"{API_BASE}/proxies/{self.name}", headers=HEADERS_API, timeout=2)
                if r_hist.status_code == 200: history = r_hist.json().get("history", [])
            except: pass
            self.finished.emit({"action": "full", "name": self.name, "ip": ip, "port": port, "type": meta.get("type", "-"),
                                "provider": meta.get("provider"), "network": meta.get("network", "tcp"), "udp": meta.get("udp", False),
                                "tfo": meta.get("tfo", False), "xudp": meta.get("xudp", False), "latency_db": meta.get("latency"),
                                "latency_avg": meta.get("latency_avg"), "geo": geo, "history": history, "created_at": meta.get("created_at")})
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
            if not meta: self.error.emit("❌ Прокси не найден в БД"); return
            ip = meta.get("ip")
            if not ip: self.error.emit("⚠️ Нет IP для GEO запроса"); return
            r = requests.get(f"http://ip-api.com/json/{ip}?fields=status,country,countryCode,city,regionName,org,as", timeout=5)
            r.raise_for_status()
            d = r.json()
            if d.get("status") != "success": self.error.emit("⚠️ GEO API не ответил"); return
            new_geo = {"country": _clean_value(d.get("country")), "code": _clean_value(d.get("countryCode")),
                       "city": _clean_value(d.get("city")), "region": _clean_value(d.get("regionName")),
                       "org": _clean_value(d.get("org")), "asn": _clean_value((d.get("as") or "").split(" ")[0])}
            asn_val = new_geo["asn"]
            if asn_val and re.match(r'^\d+$', str(asn_val)): new_geo["asn"] = int(asn_val)
            changes = {}
            for k in ["country", "code", "city", "region", "org", "asn"]:
                old_v, new_v = self.current_geo.get(k), new_geo.get(k)
                if old_v != new_v: changes[k] = {"old": old_v or "—", "new": new_v or "—"}
            if changes:
                update_proxy(self.name, {"geo": new_geo})
                self.finished.emit({"action": "geo_updated", "changes": changes, "new_geo": new_geo})
        except Exception as e:
            self.error.emit(f"⚠️ Ошибка GEO: {str(e)}")

class ProxyInspectorWidget(QWidget):
    back_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stop_flag = threading.Event()
        self.inspector_worker = None
        self.geo_worker = None
        self.current_data = {}
        self.current_proxy_name = ""
        self.current_avg_ping = None
        self.current_fresh_ping = None
        self._highlight_timer = None
        self._btn_geo, self._btn_ping, self._btn_type = None, None, None
        self._row_status, self._row_sessions, self._row_ping_val = None, None, None
        self._init_ui()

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
        lay = QVBoxLayout(self); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(10)

        # Верхняя панель: Назад + Инпут
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0); top.setSpacing(6)
        self.btn_back = QPushButton("⬅️")
        self.btn_back.setFixedWidth(36); self.btn_back.setFlat(True)
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setToolTip("Вернуться к монитору")
        self.inp = QLineEdit(); self.inp.setPlaceholderText("Имя прокси (slug из БД) | Enter для загрузки")
        top.addWidget(self.btn_back)
        top.addWidget(self.inp, stretch=1)
        lay.addLayout(top)

        # Инфо-фрейм (IPv4 / Пинг / Флаг)
        self.info_frame = QFrame()
        info_lay = QGridLayout(self.info_frame); info_lay.setContentsMargins(8, 4, 8, 4)
        info_lay.setHorizontalSpacing(12); info_lay.setVerticalSpacing(2)
        self.lbl_ipv4_title = QLabel("IPv4"); self.lbl_ipv4_title.setStyleSheet("color: #ffffff; font-size: 11pt;")
        self.lbl_ipv4_title.setAlignment(Qt.AlignmentFlag.AlignCenter); info_lay.addWidget(self.lbl_ipv4_title, 0, 0)
        self.lbl_ping_title = QLabel("Пинг"); self.lbl_ping_title.setStyleSheet("color: #ffffff; font-size: 11pt;")
        self.lbl_ping_title.setAlignment(Qt.AlignmentFlag.AlignCenter); info_lay.addWidget(self.lbl_ping_title, 0, 1)
        self.lbl_ipv4_val = QLabel("000.000.000.000"); self.lbl_ipv4_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ipv4_val.setFont(QFont("DejaVu Sans Mono", 18, QFont.Weight.Bold)); self.lbl_ipv4_val.setStyleSheet("color: #222222;")
        info_lay.addWidget(self.lbl_ipv4_val, 1, 0)
        self.lbl_ping_val = QLabel("0000"); self.lbl_ping_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ping_val.setFont(QFont("DejaVu Sans Mono", 18, QFont.Weight.Bold)); self.lbl_ping_val.setStyleSheet("color: #222222;")
        info_lay.addWidget(self.lbl_ping_val, 1, 1)
        self.lbl_flag = QLabel(); self.lbl_flag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_flag.setFixedSize(80, 60); self._load_flag("un"); info_lay.addWidget(self.lbl_flag, 0, 2, 2, 1, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        lay.addWidget(self.info_frame)

        # 3-колоночная таблица
        self.details_tbl = QTableWidget()
        self.details_tbl.setColumnCount(3)
        self.details_tbl.setHorizontalHeaderLabels(["📋 Параметр", "⚙️ Значение", "🛠️ Тест"])
        self.details_tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.details_tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.details_tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.details_tbl.setColumnWidth(0, 170); self.details_tbl.setColumnWidth(2, 85)
        self.details_tbl.setAlternatingRowColors(True)
        self.details_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.details_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        lay.addWidget(self.details_tbl, stretch=1)

        # Нижняя панель (заглушки)
        bot = QHBoxLayout(); bot.setSpacing(10)
        self.btn_add = QPushButton("➕ Добавить"); self.btn_add.setObjectName("btn_add_node")
        self.btn_del = QPushButton("🗑️ Удалить"); self.btn_del.setObjectName("btn_del_node")
        self.btn_tag = QPushButton("🏷️ Пометить"); self.btn_tag.setObjectName("btn_tag_node")
        for btn in [self.btn_add, self.btn_del, self.btn_tag]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setEnabled(False)
            bot.addWidget(btn)
        lay.addLayout(bot)

        self.lbl = QLabel("🟢 Готово. v0.19.0"); self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)

        # Сигналы
        self.btn_back.clicked.connect(self.back_requested.emit)
        self.inp.returnPressed.connect(self._start_inspect)
        self.btn_add.clicked.connect(lambda: self.lbl.setText("⏳ Логика добавления в разработке..."))
        self.btn_del.clicked.connect(lambda: self.lbl.setText("⏳ Логика удаления из подписки в разработке..."))
        self.btn_tag.clicked.connect(lambda: self.lbl.setText("⏳ Логика тегирования в разработке..."))

    def _update_header_ping(self):
        val = self.current_fresh_ping if self.current_fresh_ping is not None else self.current_avg_ping
        txt = f"{int(val):04d}" if val is not None else "0000"
        self.lbl_ping_val.setText(txt)
        if val is not None:
            self.lbl_ping_val.setStyleSheet(f"color: {'#27ae60' if val < 100 else '#f39c12' if val < 250 else '#c0392b'};")
        else: self.lbl_ping_val.setStyleSheet("color: #222222;")

    def _apply_geo_highlight(self, changed_keys: list):
        if not changed_keys: return
        rows_to_highlight = []
        for r in range(self.details_tbl.rowCount()):
            p_item = self.details_tbl.item(r, 0)
            if p_item and any(k in p_item.text() for k in ["Страна", "Город", "Организация", "ASN"]):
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

    def _add_detail_row(self, icon_label, value, action_btn=None):
        r = self.details_tbl.rowCount(); self.details_tbl.insertRow(r)
        p_item = QTableWidgetItem(icon_label); p_item.setForeground(QBrush(QColor("#2980b9"))); p_item.setFont(QFont("", 9, QFont.Weight.Bold))
        self.details_tbl.setItem(r, 0, p_item)
        v_item = QTableWidgetItem(str(value)); v_item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if "пинг" in icon_label.lower() and "N/A" not in str(value):
            try: self._color_cell_by_ping(v_item, value)
            except: pass
        self.details_tbl.setItem(r, 1, v_item)
        if action_btn:
            action_btn.setFixedHeight(22); action_btn.setFlat(True)
            self.details_tbl.setCellWidget(r, 2, action_btn)
        return r

    def _on_done(self, data: dict):
        if data.get("action") == "error": self.lbl.setText(data.get("msg", "❌ Ошибка загрузки")); return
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
        lat_db, lat_avg = data.get("latency_db"), data.get("latency_avg")
        opts = " ".join(filter(None, ["🌊UDP" if data.get("udp") else "", "🌀XUDP" if data.get("xudp") else "", "🔥TFO" if data.get("tfo") else ""])) or "—"
        history = data.get("history", [])

        self._btn_geo = QPushButton("🌍 GEO")
        self._btn_ping = QPushButton("⚡ Пинг")
        self._btn_type = QPushButton("🔍 Тип")
        self._btn_geo.clicked.connect(self._fetch_geo_update)
        self._btn_ping.clicked.connect(self._ping_only)
        self._btn_type.clicked.connect(self._stub_type_check)

        self._row_status = self._add_detail_row("🟢 Статус", "🟢 В работе", None)
        self._row_sessions = self._add_detail_row("🔗 Активные сессии", "⏳ Проверка...", None)
        self._add_detail_row("🌍 Страна", g.get("country") or "—", self._btn_geo)
        self._add_detail_row("🏙️ Город", f"{g.get('city', '')}, {g.get('region', '')}".strip(", ") or "—")
        self._add_detail_row("🏢 Организация", g.get("org") or "—")
        self._add_detail_row(" ASN", f"AS{g.get('asn') or '—'}")
        self._row_ping_val = self._add_detail_row("📊 Средний пинг", f"{lat_avg} мс" if lat_avg is not None else "⚪ N/A", self._btn_ping)
        if self._row_ping_val is not None and history:
            r_hist = self._add_detail_row("📝 Посл. 5 замеров", f"{', '.join([str(h.get('delay', '?')) for h in history[-5:]])} мс")
            hist_item = self.details_tbl.item(r_hist, 1)
            if hist_item:
                hist_item.setToolTip("📜 Замеры из истории Mihomo")
        self._add_detail_row("📡 Тип", data.get("type") or "-", self._btn_type)
        self._add_detail_row("🌐 IPv4", ipv4_val or "—")
        self._add_detail_row("🌐 IPv6", ipv6_val or "—")
        self._add_detail_row("📥 Источник", data.get("provider") or "—")
        self._add_detail_row("📅 Дата", data.get("created_at", "—")[:19].replace("T", " ") if data.get("created_at") else "—")
        self._add_detail_row("🔧 Опции", opts)
        self._add_detail_row("🔌 Порт", str(data.get("port") or "—"))

        self.lbl.setText(f"✅ Данные загружены. Обновлено: {time.strftime('%H:%M:%S')}")
        QTimer.singleShot(0, lambda: self._update_conn_count(self.current_proxy_name))

    def _on_geo_done(self, data: dict):
        if data.get("action") == "geo_updated":
            changes = data.get("changes", {})
            if changes:
                diff_msg = []
                names = {"country": "Страна", "code": "Код", "city": "Город", "region": "Регион", "org": "Организация", "asn": "ASN"}
                for k, v in changes.items(): diff_msg.append(f"{names.get(k, k)}: {v['old']} → {v['new']}")
                self.lbl.setText(f"✅ GEO обновлено: {' | '.join(diff_msg)}")
                self.current_data["geo"] = data["new_geo"]
                self._on_done(self.current_data)
                self._apply_geo_highlight(list(changes.keys()))
            else:
                self.lbl.setText("✅ GEO актуально, изменений нет.")
                self._on_done(self.current_data)

    def _on_ping_done(self, data):
        if data.get("delay") is not None:
            self.current_fresh_ping = data["delay"]
            self._update_header_ping()
            if self._row_ping_val is not None:
                v_item = self.details_tbl.item(self._row_ping_val, 1)
                if v_item:
                    v_item.setText(f"{self.current_fresh_ping} мс")
                    self._color_cell_by_ping(v_item, self.current_fresh_ping)
            self.lbl.setText(f"✅ Пинг обновлён: {time.strftime('%H:%M:%S')}")
            if self.current_proxy_name: QTimer.singleShot(0, lambda: self._update_conn_count(self.current_proxy_name))

    def _on_error(self, msg):
        self.lbl.setText(msg)

    def _stop(self):
        if self.inspector_worker and self.inspector_worker.isRunning(): self.stop_flag.set()
        if self.geo_worker and self.geo_worker.isRunning(): self.stop_flag.set()

    def _clear(self):
        self.details_tbl.setRowCount(0)
        self.current_data = {}; self.current_proxy_name = ""; self.inp.clear()
        self.current_avg_ping = None; self.current_fresh_ping = None
        self.lbl_ipv4_val.setText("000.000.000.000"); self.lbl_ipv4_val.setStyleSheet("color: #222222;")
        self.lbl_ping_val.setText("0000"); self.lbl_ping_val.setStyleSheet("color: #222222;")
        self._load_flag("un"); self.lbl.setText("🗑️ Очищено.")
        self._btn_geo, self._btn_ping, self._btn_type = None, None, None

    def _save_json(self):
        if not self.current_data: self.lbl.setText("⚠️ Нечего сохранять"); return
        p = BASE_DIR / f"inspector_{self.current_proxy_name}_{int(time.time())}.json"
        p.write_text(json.dumps(self.current_data, indent=2, ensure_ascii=False), encoding="utf-8")
        self.lbl.setText(f"💾 Сохранено: {p.name}")

    def _color_cell_by_ping(self, item, value):
        try:
            dl = int(str(value).replace(" мс","").replace("ms",""))
            item.setForeground(QBrush(QColor("#27ae60") if dl<100 else QColor("#f39c12") if dl<250 else QColor("#c0392b")))
        except: pass

    def load_proxy(self, slug: str):
        self.stop_flag.clear()
        self.inp.setText(slug)
        self.lbl.setText(f"⏳ Загрузка данных для {slug}...")
        self.inspector_worker = InspectorWorker(slug, stop_flag=self.stop_flag)
        self.inspector_worker.progress.connect(self.lbl.setText)
        self.inspector_worker.finished.connect(self._on_done)
        self.inspector_worker.error.connect(self._on_error)
        self.inspector_worker.start()

    def _start_inspect(self):
        text = self.inp.text().strip()
        if not text: return
        if not get_proxy(text):
            self.lbl.setText("")
            return
        self.load_proxy(text)

    def _ping_only(self):
        if not self.inp.text().strip(): return
        self.stop_flag.clear(); self.lbl.setText("⏳ Тест пинга...")
        self.inspector_worker = InspectorWorker(self.inp.text().strip(), only_delay=True, stop_flag=self.stop_flag)
        self.inspector_worker.finished.connect(self._on_ping_done)
        self.inspector_worker.error.connect(self._on_error)
        self.inspector_worker.start()

    def _fetch_geo_update(self):
        if not self.current_proxy_name: return
        self.stop_flag.clear(); self.lbl.setText(" Обновление GEO...")
        current_geo = self.current_data.get("geo", {})
        self.geo_worker = GeoUpdateWorker(self.current_proxy_name, current_geo, self.stop_flag)
        self.geo_worker.finished.connect(self._on_geo_done)
        self.geo_worker.error.connect(self._on_error)
        self.geo_worker.start()

    def _stub_type_check(self):
        if not self.current_proxy_name: return
        self.lbl.setText("⏳ Проверка типа ноды (в разработке)...")

    def _update_conn_count(self, slug: str):
        def _thread():
            try:
                r = requests.get(f"{API_BASE}/connections", headers=HEADERS_API, timeout=2)
                r.raise_for_status()
                conns = r.json().get("connections") or []
                count = sum(1 for c in conns if (c.get("chains") or [None])[0] == slug)
                txt = f"🟢 {count}" if count > 0 else "🔴 Нет сессий"
            except: txt = "⚪ N/A"
            QTimer.singleShot(0, lambda: self._set_session_text(txt))
        threading.Thread(target=_thread, daemon=True).start()

    def _set_session_text(self, txt: str):
        if self._row_sessions is not None:
            item = self.details_tbl.item(self._row_sessions, 1)
            if item: item.setText(txt)

    def closeEvent(self, event):
        self.stop_flag.set()
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxyInspectorWidget(); w.resize(750, 520)
    w.setWindowTitle("MH-CONTROL Inspector v0.19.0")
    w.show(); sys.exit(app.exec())
