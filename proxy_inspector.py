#!/usr/bin/env python3
"""
proxy_inspector.py v0.24.3 | Fixed Animations + Robust Sessions + Targeted Errors
✅ Исправлено сжатие кнопок при анимации (добавлен padding)
✅ Убрана глобальная покраска всех кнопок в красный при ошибке
✅ Точечная анимация для каждого типа теста (включая статус и тип)
✅ Защищённый парсинг сессий из API Mihomo
"""
import sys, time, threading, json, requests, re, subprocess
from functools import partial
from datetime import datetime
from pathlib import Path

try: import yaml
except ImportError: yaml = None

from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QLabel, QGroupBox, QSizePolicy)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

try:
    from core.db_proxy import get_proxy, update_proxy
except ImportError:
    def get_proxy(slug: str): return None
    def update_proxy(slug: str, patch: dict): pass

from core.proxy_utils import APIClient

BASE_DIR = Path(__file__).resolve().parent
FLAGS_DIR = BASE_DIR / "assets" / "flags"

# ============================================================================
# 🎨 ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ UI
# ============================================================================
def _clean_value(v):
    if v is None: return None
    if isinstance(v, str):
        v = v.strip()
        if v in ("—", "-", "", "None", "null", "unknown", "pending"): return None
    return v

def create_row(label_text: str) -> tuple[QWidget, QLabel]:
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 2, 0, 2)

    lbl_name = QLabel(label_text)
    lbl_name.setStyleSheet("font-weight: bold;")
    lbl_name.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    lbl_val = QLabel("—")
    lbl_val.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    lbl_val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    lay.addWidget(lbl_name)
    lay.addWidget(lbl_val, stretch=1)
    return row, lbl_val

def create_status_row(label_text: str) -> tuple[QWidget, QLabel, QLabel]:
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 2, 0, 2)

    lbl_name = QLabel(label_text)
    lbl_name.setStyleSheet("font-weight: bold;")
    lbl_name.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    lbl_val = QLabel("—")
    lbl_val.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    lbl_ind = QLabel("⚪")
    lbl_ind.setStyleSheet("font-size: 14pt;")
    lbl_ind.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    lay.addWidget(lbl_name)
    lay.addWidget(lbl_val, stretch=1)
    lay.addWidget(lbl_ind)
    return row, lbl_val, lbl_ind

def create_test_button(text: str) -> QPushButton:
    btn = QPushButton(text)
    btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return btn

def create_groupbox(title: str) -> QGroupBox:
    grp = QGroupBox(title)
    grp.setStyleSheet("QGroupBox { margin-top: 12px; padding-top: 12px; font-weight: bold; }")
    grp.setLayout(QVBoxLayout())
    grp.layout().setContentsMargins(8, 12, 8, 8)
    grp.layout().setSpacing(4)
    return grp

def animate_test_button(btn: QPushButton, success: bool, duration_ms: int = 2000):
    """Анимирует кнопку теста. ✅ ДОБАВЛЕН padding, чтобы кнопка не сжималась по высоте."""
    orig_text = btn.text()
    if success:
        btn.setStyleSheet("background-color: #27ae60; color: white; border-radius: 3px; padding: 5px;")
        btn.setText("✅ Успех")
    else:
        btn.setStyleSheet("background-color: #c0392b; color: white; border-radius: 3px; padding: 5px;")
        btn.setText("❌ Ошибка")
    QTimer.singleShot(duration_ms, partial(_reset_button, btn, orig_text))

def _reset_button(btn: QPushButton, text: str):
    btn.setText(text)
    btn.setStyleSheet("") # Возврат к нативному стилю ОС

def highlight_label(lbl: QLabel, duration_ms: int = 3000):
    orig_style = lbl.styleSheet()
    lbl.setStyleSheet(orig_style + "background-color: #f39c12; color: white; border-radius: 2px; padding: 2px;")
    QTimer.singleShot(duration_ms, partial(lbl.setStyleSheet, orig_style))

# ============================================================================
# ⚙️ WORKERS
# ============================================================================
class InspectorWorker(QThread):
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    progress = pyqtSignal(str)

    def __init__(self, name: str, only_delay: bool = False, stop_flag: threading.Event = None):
        super().__init__()
        self.name, self.only_delay, self.stop_flag = name, only_delay, stop_flag or threading.Event()

    def run(self):
        try:
            if self.stop_flag.is_set(): return
            meta = get_proxy(self.name)
            if not meta or not meta.get("ip") or not meta.get("port"):
                self.finished.emit({"action": "error", "msg": f"⚠️ {self.name}: нет IP:Port"})
                return

            ip, port = str(meta["ip"]), int(meta["port"])

            if self.only_delay:
                if self.stop_flag.is_set(): return
                if not APIClient.check_tcp_alive(ip, port, timeout=1.5):
                    self.finished.emit({"action": "error", "msg": "🔴 Порт закрыт"})
                    return
                delay = APIClient.get_delay(self.name, "http://cp.cloudflare.com", timeout=3)
                if delay:
                    self.finished.emit({"action": "ping", "delay": delay})
                else:
                    self.finished.emit({"action": "error", "msg": "⚠️ Пинг не прошёл"})
                return

            geo = meta.get("geo", {}) or {}
            if not geo.get("country"):
                self.progress.emit("🌐 GEO не в базе, запрос к API...")
                geo_raw = APIClient.fetch_geo(ip)
                asn_raw = str(geo_raw.get("as") or "").split(" ")[0]
                asn_clean = re.sub(r'^[Aa][Ss]', '', asn_raw).strip()
                geo = {
                    "country": _clean_value(geo_raw.get("country")),
                    "code": _clean_value(geo_raw.get("countryCode")),
                    "city": _clean_value(geo_raw.get("city")),
                    "region": _clean_value(geo_raw.get("regionName")),
                    "org": _clean_value(geo_raw.get("org")),
                    "asn": int(asn_clean) if asn_clean.isdigit() else None
                }

            api_resp = APIClient.get_proxy_info(self.name)
            history = api_resp.get("history", [])
            alive_api = api_resp.get("alive", False)

            provider_api = api_resp.get("provider", "")
            if not provider_api:
                providers = APIClient.get_providers()
                for pname, pdata in providers.items():
                    if pname in ("default", "GLOBAL", "COMPATIBLE"): continue
                    if any(p.get("name") == self.name for p in pdata.get("proxies", [])):
                        provider_api = pname
                        break

            provider_api = provider_api or "—"

            self.finished.emit({
                "action": "full", "name": self.name, "ip": ip, "port": port,
                "type": meta.get("type", "-"), "provider": meta.get("provider"),
                "network": meta.get("network", "tcp"), "udp": meta.get("udp"),
                "tfo": meta.get("tfo"), "xudp": meta.get("xudp"),
                "latency_db": meta.get("latency"), "latency_avg": meta.get("latency_avg"),
                "geo": geo, "history": history, "created_at": meta.get("created_at"),
                "status_db": meta.get("status", "—"), "alive_api": alive_api,
                "provider_api": provider_api, "type_api": api_resp.get("type", meta.get("type", "-"))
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
            if not meta or not meta.get("ip"):
                self.error.emit("⚠️ Нет IP для GEO запроса"); return

            d = APIClient.fetch_geo(meta["ip"])
            if d.get("status") != "success":
                self.error.emit("⚠️ GEO API не ответил"); return

            asn_raw = (d.get("as") or "").split(" ")[0]
            asn_clean = re.sub(r'^[Aa][Ss]', '', asn_raw).strip()
            asn_val = int(asn_clean) if asn_clean.isdigit() else None

            new_geo = {
                "country": _clean_value(d.get("country")), "code": _clean_value(d.get("countryCode")),
                "city": _clean_value(d.get("city")), "region": _clean_value(d.get("regionName")),
                "org": _clean_value(d.get("org")), "asn": asn_val
            }

            changes = {
                k: {"old": self.current_geo.get(k) or "—", "new": new_geo.get(k) or "—"}
                for k in ["country", "city", "region", "org", "asn"]
                if str(self.current_geo.get(k)) != str(new_geo.get(k))
            }

            if changes:
                update_proxy(self.name, {"geo": new_geo, "last_check": datetime.now().isoformat()})
                self.finished.emit({"action": "geo_updated", "changes": changes, "new_geo": new_geo})
            else:
                self.finished.emit({"action": "geo_updated", "changes": {}})

        except Exception as e:
            self.error.emit(f"⚠️ Ошибка GEO: {str(e)}")


# ============================================================================
# 🖥️ ГЛАВНЫЙ ВИДЖЕТ
# ============================================================================
class ProxyInspectorWidget(QWidget):
    back_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stop_flag = threading.Event()
        self.inspector_worker = None
        self.geo_worker = None

        self.current_data = {}
        self.current_proxy_name = ""
        self.current_sessions = "0"

        self._init_ui()

    def _load_flag(self, code: str):
        if not code or code == "—": code = "un"
        svg_path = FLAGS_DIR / f"{code.lower()}.svg"
        if not svg_path.exists(): svg_path = FLAGS_DIR / "un.svg"

        if svg_path.exists():
            renderer = QSvgRenderer(str(svg_path))
            pixmap = QPixmap(120, 80)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            self.lbl_flag.setPixmap(pixmap)

    def _init_ui(self):
        main_lay = QVBoxLayout(self)
        main_lay.setContentsMargins(12, 12, 12, 12)
        main_lay.setSpacing(12)

        # 1. ВЕРХНЯЯ ПАНЕЛЬ
        top_lay = QHBoxLayout()
        top_lay.setSpacing(8)
        self.btn_back = QPushButton("⬅️ Назад")
        self.btn_paste = QPushButton("📋 Вставить")
        self.inp_slug = QLineEdit()
        self.inp_slug.setPlaceholderText("Имя ноды (slug) | Enter для загрузки")

        top_lay.addWidget(self.btn_back)
        top_lay.addWidget(self.btn_paste)
        top_lay.addWidget(self.inp_slug, stretch=1)
        main_lay.addLayout(top_lay)

        # =====================================================================
        # ПЕРВАЯ ПАРА: Статус и GEO
        # =====================================================================
        pair1_lay = QHBoxLayout()
        pair1_lay.setSpacing(12)

        self.grp_status = create_groupbox("🟢 СТАТУС И СЕССИИ")
        self.row_status_db, self.lbl_status_db_val, self.lbl_status_db_ind = create_status_row("Статус (База):")
        self.row_status_api, self.lbl_status_api_val, self.lbl_status_api_ind = create_status_row("Статус (Mihomo):")
        self.row_sessions, self.lbl_sessions_val, self.lbl_sessions_ind = create_status_row("Сессии:")
        self.lbl_sessions_ind.setToolTip("🟢 = есть активный трафик прямо сейчас\n🔴 = трафик через эту ноду не идёт")

        self.grp_status.layout().addWidget(self.row_status_db)
        self.grp_status.layout().addWidget(self.row_status_api)
        self.grp_status.layout().addWidget(self.row_sessions)
        self.grp_status.layout().addStretch()
        self.btn_test_status = create_test_button("🛠️ Тест статуса")
        self.btn_test_status.clicked.connect(self._check_status)
        self.grp_status.layout().addWidget(self.btn_test_status)
        pair1_lay.addWidget(self.grp_status, stretch=1)

        self.grp_geo = create_groupbox("🌍 GEO ДАННЫЕ")
        geo_inner_lay = QHBoxLayout()
        geo_inner_lay.setContentsMargins(0, 0, 0, 0)

        geo_rows_lay = QVBoxLayout()
        geo_rows_lay.setSpacing(4)
        self.row_geo_country, self.lbl_geo_country = create_row("Страна:")
        self.row_geo_city, self.lbl_geo_city = create_row("Город:")
        self.row_geo_org, self.lbl_geo_org = create_row("Организация:")
        self.row_geo_asn, self.lbl_geo_asn = create_row("ASN:")

        geo_rows_lay.addWidget(self.row_geo_country)
        geo_rows_lay.addWidget(self.row_geo_city)
        geo_rows_lay.addWidget(self.row_geo_org)
        geo_rows_lay.addWidget(self.row_geo_asn)

        self.lbl_flag = QLabel()
        self.lbl_flag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_flag.setStyleSheet("border: 1px solid palette(mid); border-radius: 4px; background: palette(base);")
        self.lbl_flag.setFixedSize(120, 80)

        geo_inner_lay.addLayout(geo_rows_lay, stretch=1)
        geo_inner_lay.addWidget(self.lbl_flag)

        self.grp_geo.layout().addLayout(geo_inner_lay)
        self.grp_geo.layout().addStretch()
        self.btn_test_geo = create_test_button("🛠️ Тест GEO")
        self.btn_test_geo.clicked.connect(self._fetch_geo_update)
        self.grp_geo.layout().addWidget(self.btn_test_geo)
        pair1_lay.addWidget(self.grp_geo, stretch=1)

        main_lay.addLayout(pair1_lay, stretch=1)

        # =====================================================================
        # ВТОРАЯ ПАРА: Производительность и Техданные
        # =====================================================================
        pair2_lay = QHBoxLayout()
        pair2_lay.setSpacing(12)

        self.grp_perf = create_groupbox("⚡ ПРОИЗВОДИТЕЛЬНОСТЬ")
        self.row_ping_last, self.lbl_ping_last = create_row("Пинг (последний):")
        self.row_ping_avg, self.lbl_ping_avg = create_row("Пинг (средний):")
        self.row_ping_mihomo, self.lbl_ping_mihomo = create_row("Пинг (Mihomo):")
        self.row_source_db, self.lbl_source_db = create_row("Источник*:")
        self.row_provider_api, self.lbl_provider_api = create_row("Подписка*:")

        self.grp_perf.layout().addWidget(self.row_ping_last)
        self.grp_perf.layout().addWidget(self.row_ping_avg)
        self.grp_perf.layout().addWidget(self.row_ping_mihomo)
        self.grp_perf.layout().addWidget(self.row_source_db)
        self.grp_perf.layout().addWidget(self.row_provider_api)
        self.grp_perf.layout().addStretch()
        self.btn_test_ping = create_test_button("🛠️ Тест пинга")
        self.btn_test_ping.clicked.connect(self._ping_only)
        self.grp_perf.layout().addWidget(self.btn_test_ping)
        pair2_lay.addWidget(self.grp_perf, stretch=1)

        self.grp_tech = create_groupbox("🔧 ТЕХНИЧЕСКИЕ ДАННЫЕ")
        self.row_type, self.lbl_type = create_row("Тип:")
        self.row_opts, self.lbl_opts = create_row("Сеть/Опции:")
        self.row_port, self.lbl_port = create_row("Порт:")
        self.row_ipv4, self.lbl_ipv4 = create_row("IPv4:")
        self.row_date, self.lbl_date = create_row("Дата создания:")

        self.grp_tech.layout().addWidget(self.row_type)
        self.grp_tech.layout().addWidget(self.row_opts)
        self.grp_tech.layout().addWidget(self.row_port)
        self.grp_tech.layout().addWidget(self.row_ipv4)
        self.grp_tech.layout().addWidget(self.row_date)
        self.grp_tech.layout().addStretch()
        self.btn_test_type = create_test_button("🛠️ Тест типа / Опций")
        self.btn_test_type.clicked.connect(self._check_type_and_opts)
        self.grp_tech.layout().addWidget(self.btn_test_type)
        pair2_lay.addWidget(self.grp_tech, stretch=1)

        main_lay.addLayout(pair2_lay, stretch=1)

        # =====================================================================
        # НИЖНЯЯ ПАНЕЛЬ ДЕЙСТВИЙ
        # =====================================================================
        bot_lay = QHBoxLayout()
        bot_lay.setSpacing(10)
        self.btn_add = QPushButton("➕ Добавить")
        self.btn_del = QPushButton("🗑️ Удалить")
        self.btn_tag = QPushButton("🏷️ Пометить")

        for btn in [self.btn_add, self.btn_del, self.btn_tag]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setEnabled(False)

        bot_lay.addWidget(self.btn_add)
        bot_lay.addWidget(self.btn_del)
        bot_lay.addWidget(self.btn_tag)
        main_lay.addLayout(bot_lay)

        self.lbl_status_bar = QLabel("🟢 Готово. v0.24.3")
        self.lbl_status_bar.setStyleSheet("font-size: 9pt; margin-top: 4px;")
        main_lay.addWidget(self.lbl_status_bar)

        # Связи
        self.btn_back.clicked.connect(self.back_requested.emit)
        self.btn_paste.clicked.connect(lambda: self.inp_slug.setText(QApplication.clipboard().text().strip()))
        self.inp_slug.returnPressed.connect(self._start_inspect)
        self.btn_del.clicked.connect(self._on_delete_clicked)
        self.btn_del.setEnabled(True)
        self.btn_add.clicked.connect(lambda: self.lbl_status_bar.setText("⏳ Логика добавления в разработке..."))
        self.btn_tag.clicked.connect(lambda: self.lbl_status_bar.setText("⏳ Логика тегирования в разработке..."))

    # =========================================================================
    # 🔄 ОБНОВЛЕНИЕ ДАННЫХ
    # =========================================================================
    def _set_val(self, lbl: QLabel, val: any, color: str = None):
        txt = str(val) if val not in (None, "", "-", "unknown", "pending", "—") else "—"
        lbl.setText(txt)
        if color:
            lbl.setStyleSheet(f"color: {color}; font-weight: bold;")
        else:
            lbl.setStyleSheet("")

    def _on_done(self, data: dict):
        if data.get("action") in ("error", "ping"): return

        self.current_data = data
        self.current_proxy_name = data["name"]
        g = data.get("geo", {})
        ipv4_val = data.get("ip") if ":" not in str(data.get("ip", "")) else None

        self._load_flag(g.get("code"))
        self._set_val(self.lbl_geo_country, g.get("country"))
        city_region = ", ".join(filter(None, [g.get("city"), g.get("region")]))
        self._set_val(self.lbl_geo_city, city_region or "—")
        self._set_val(self.lbl_geo_org, g.get("org"))

        asn_val = g.get("asn")
        asn_display = f"AS{asn_val}" if isinstance(asn_val, int) else (str(asn_val) or "—")
        self._set_val(self.lbl_geo_asn, asn_display)

        status_db = data.get("status_db", "—")
        self._set_val(self.lbl_status_db_val, status_db)
        self.lbl_status_db_ind.setText("🟢" if status_db == "alive" else "🔴" if status_db == "dead" else "🔴")

        alive_api = data.get("alive_api", False)
        self._set_val(self.lbl_status_api_val, "alive" if alive_api else "dead")
        self.lbl_status_api_ind.setText("🟢" if alive_api else "🔴")

        self._set_val(self.lbl_sessions_val, "0")
        self.lbl_sessions_ind.setText("🔴")

        lat_last = data.get("latency_db")
        lat_avg = data.get("latency_avg")
        self._set_val(self.lbl_ping_last, f"{lat_last} мс" if lat_last else "—", "#27ae60" if lat_last and lat_last < 100 else "#f39c12" if lat_last and lat_last < 250 else "#c0392b" if lat_last else None)
        self._set_val(self.lbl_ping_avg, f"{lat_avg} мс" if lat_avg else "—")

        history = data.get("history", [])
        mihomo_ping = history[-1].get("delay") if history else None
        self._set_val(self.lbl_ping_mihomo, f"{mihomo_ping} мс" if mihomo_ping else "—")

        self._set_val(self.lbl_source_db, data.get("provider", "—"))
        self._set_val(self.lbl_provider_api, data.get("provider_api", "—"))

        self._set_val(self.lbl_type, data.get("type") or "—")
        opts = " ".join(filter(None, ["🌊UDP" if data.get("udp") else "", "🌀XUDP" if data.get("xudp") else "", "🔥TFO" if data.get("tfo") else ""])) or "—"
        self._set_val(self.lbl_opts, opts)
        self._set_val(self.lbl_port, data.get("port", "—"))
        self._set_val(self.lbl_ipv4, ipv4_val or "—")

        created = data.get("created_at")
        self._set_val(self.lbl_date, created[:19].replace("T", " ") if created else "—")

        self.lbl_status_bar.setText(f"✅ Данные загружены. Обновлено: {time.strftime('%H:%M:%S')}")
        QTimer.singleShot(0, partial(self._update_conn_count, self.current_proxy_name))

    def _on_geo_done(self, res: dict):
        if res.get("action") == "geo_updated":
            changes = res.get("changes", {})
            if changes:
                diff_msg = " | ".join([f"{k}: {v['old']} → {v['new']}" for k, v in changes.items()])
                self.lbl_status_bar.setText(f"✅ GEO обновлено: {diff_msg}")
                self.current_data["geo"] = res["new_geo"]

                mapping = {"country": self.lbl_geo_country, "city": self.lbl_geo_city, "region": self.lbl_geo_city, "org": self.lbl_geo_org, "asn": self.lbl_geo_asn}
                for key in changes.keys():
                    if key in mapping: highlight_label(mapping[key])

                g = res["new_geo"]
                self._set_val(self.lbl_geo_country, g.get("country"))
                self._set_val(self.lbl_geo_city, ", ".join(filter(None, [g.get("city"), g.get("region")])) or "—")
                self._set_val(self.lbl_geo_org, g.get("org"))
                asn_val = g.get("asn")
                self._set_val(self.lbl_geo_asn, f"AS{asn_val}" if isinstance(asn_val, int) else (str(asn_val) or "—"))
            else:
                self.lbl_status_bar.setText("✅ GEO актуально, изменений нет.")
            animate_test_button(self.btn_test_geo, True)

    # ✅ НОВЫЙ: Точечная обработка ошибок GEO (больше не красит все кнопки)
    def _on_geo_error(self, msg: str):
        self.lbl_status_bar.setText(msg)
        animate_test_button(self.btn_test_geo, False)

    def _on_ping_done(self, res: dict):
        if res.get("delay") is not None:
            delay = res["delay"]
            color = "#27ae60" if delay < 100 else "#f39c12" if delay < 250 else "#c0392b"
            self._set_val(self.lbl_ping_last, f"{delay} мс", color)
            self.lbl_status_bar.setText(f"✅ Пинг обновлён: {delay} мс")
            animate_test_button(self.btn_test_ping, True)
            QTimer.singleShot(0, partial(self._update_conn_count, self.current_proxy_name))
        else:
            animate_test_button(self.btn_test_ping, False)

    # ✅ ИСПРАВЛЕНО: Убрано массовое мигание всех кнопок. Теперь только текст.
    def _on_error(self, msg: str):
        self.lbl_status_bar.setText(msg)

    # =========================================================================
    # 🔧 ЛОГИКА ТЕСТОВ
    # =========================================================================
    def _update_conn_count(self, slug: str):
        def _thread():
            try:
                conns = APIClient.get_connections()
                # ✅ Защита: гарантируем, что conns это список, иначе API мог вернуть ошибку
                if not isinstance(conns, list):
                    conns = []

                count = sum(1 for c in conns if isinstance(c, dict) and (c.get("chains") or [None])[0] == slug)
                self.current_sessions = str(count)

                QTimer.singleShot(0, lambda c=count: self._set_val(self.lbl_sessions_val, str(c)))
                QTimer.singleShot(0, lambda c=count: self.lbl_sessions_ind.setText("🟢" if c > 0 else "🔴"))

                api_resp = APIClient.get_proxy_info(slug)
                alive = bool(api_resp.get("alive", False))
                QTimer.singleShot(0, lambda a=alive: self._set_val(self.lbl_status_api_val, "alive" if a else "dead"))
                QTimer.singleShot(0, lambda a=alive: self.lbl_status_api_ind.setText("🟢" if a else "🔴"))
            except Exception as e:
                # Если API недоступен, просто пишем об этом, не ломая UI
                QTimer.singleShot(0, lambda: self.lbl_status_bar.setText(f"⚠️ Не удалось проверить сессии: API недоступен"))
        threading.Thread(target=_thread, daemon=True).start()

    def _check_status(self):
        if not self.current_proxy_name: return
        self.lbl_status_bar.setText("⏳ Проверка статуса...")
        def _thread():
            try:
                api_resp = APIClient.get_proxy_info(self.current_proxy_name)
                alive = bool(api_resp.get("alive", False))
                new_status = "alive" if alive else "dead"
                update_proxy(self.current_proxy_name, {"status": new_status, "last_check": datetime.now().isoformat()})

                self.current_data["status_db"] = new_status
                self.current_data["alive_api"] = alive

                QTimer.singleShot(0, partial(self._set_val, self.lbl_status_db_val, new_status))
                QTimer.singleShot(0, lambda: self.lbl_status_db_ind.setText("🟢" if new_status == "alive" else "🔴"))
                QTimer.singleShot(0, partial(self._update_conn_count, self.current_proxy_name))
                QTimer.singleShot(0, partial(self.lbl_status_bar.setText, f"✅ Статус: {new_status}"))
                # ✅ Анимация теперь сработает корректно, так как _on_error её не перебивает
                QTimer.singleShot(0, partial(animate_test_button, self.btn_test_status, True))
            except Exception as e:
                QTimer.singleShot(0, partial(self.lbl_status_bar.setText, f"⚠️ Ошибка: {e}"))
                QTimer.singleShot(0, partial(animate_test_button, self.btn_test_status, False))
        threading.Thread(target=_thread, daemon=True).start()

    def _ping_only(self):
        if not self.current_proxy_name: return
        self.lbl_status_bar.setText("⏳ Тест пинга...")
        def _thread():
            try:
                meta = get_proxy(self.current_proxy_name)
                ip, port = meta.get("ip"), meta.get("port")
                if not APIClient.check_tcp_alive(ip, port, timeout=1.5):
                    QTimer.singleShot(0, partial(self.lbl_status_bar.setText, "🔴 Порт закрыт"))
                    QTimer.singleShot(0, partial(animate_test_button, self.btn_test_ping, False)) # ✅ Точечная анимация
                    return
                delay = APIClient.get_delay(self.current_proxy_name, "http://cp.cloudflare.com", timeout=3)
                if not delay:
                    QTimer.singleShot(0, partial(self.lbl_status_bar.setText, "⚠️ Пинг не прошёл"))
                    QTimer.singleShot(0, partial(animate_test_button, self.btn_test_ping, False)) # ✅ Точечная анимация
                    return

                avg = meta.get("latency_avg") or delay
                n = meta.get("ping_samples") or 0
                new_avg = (avg * n + delay) / (n + 1)
                if n >= 50: n, avg = 0, delay
                else: n += 1

                patch = {"latency": delay, "latency_avg": round(new_avg, 1), "latency_min": min(meta.get("latency_min") or 9999, delay), "latency_max": max(meta.get("latency_max") or 0, delay), "ping_samples": n, "last_check": datetime.now().isoformat()}
                update_proxy(self.current_proxy_name, patch)
                QTimer.singleShot(0, partial(self._on_ping_done, {"delay": delay}))
            except Exception as e:
                QTimer.singleShot(0, partial(self.lbl_status_bar.setText, f"⚠️ Ошибка: {e}"))
                QTimer.singleShot(0, partial(animate_test_button, self.btn_test_ping, False)) # ✅ Точечная анимация
        threading.Thread(target=_thread, daemon=True).start()

    def _fetch_geo_update(self):
        if not self.current_proxy_name: return
        self.lbl_status_bar.setText("⏳ Обновление GEO...")
        self.geo_worker = GeoUpdateWorker(self.current_proxy_name, self.current_data.get("geo", {}), self.stop_flag)
        self.geo_worker.finished.connect(self._on_geo_done)
        self.geo_worker.error.connect(self._on_geo_error) # ✅ Подключен точечный обработчик
        self.geo_worker.start()

    def _check_type_and_opts(self):
        if not self.current_proxy_name: return
        self.lbl_status_bar.setText("⏳ Проверка типа и опций...")
        def _thread():
            try:
                api_resp = APIClient.get_proxy_info(self.current_proxy_name)
                meta = get_proxy(self.current_proxy_name)
                patch = {}

                api_type = api_resp.get("type", "")
                db_type = meta.get("type")
                if api_type and api_type not in ["Selector", "URLTest", "Fallback", "LoadBalance"]:
                    if db_type in [None, "", "-", "unknown", "pending"]: patch["type"] = api_type

                if meta.get("udp") is None and api_resp.get("udp") is not None: patch["udp"] = bool(api_resp.get("udp"))
                if meta.get("tfo") is None and api_resp.get("tfo") is not None: patch["tfo"] = bool(api_resp.get("tfo"))
                if meta.get("xudp") is None and api_resp.get("xudp") is not None: patch["xudp"] = bool(api_resp.get("xudp"))

                if patch:
                    patch["last_check"] = datetime.now().isoformat()
                    update_proxy(self.current_proxy_name, patch)
                    if "type" in patch:
                        self.current_data["type"] = patch["type"]
                        QTimer.singleShot(0, partial(self._set_val, self.lbl_type, patch["type"]))
                    if any(k in patch for k in ("udp", "xudp", "tfo")):
                        for k in ("udp", "xudp", "tfo"):
                            if k in patch: self.current_data[k] = patch[k]
                        opts = " ".join(filter(None, ["🌊UDP" if self.current_data.get("udp") else "", "🌀XUDP" if self.current_data.get("xudp") else "", "🔥TFO" if self.current_data.get("tfo") else ""])) or "—"
                        QTimer.singleShot(0, partial(self._set_val, self.lbl_opts, opts))
                    QTimer.singleShot(0, partial(self.lbl_status_bar.setText, "✅ Тип/Опции обновлены"))
                    QTimer.singleShot(0, partial(animate_test_button, self.btn_test_type, True)) # ✅ Анимация успеха
                else:
                    QTimer.singleShot(0, partial(self.lbl_status_bar.setText, "✅ Тип/Опции актуальны"))
                    QTimer.singleShot(0, partial(animate_test_button, self.btn_test_type, True)) # ✅ Анимация успеха
            except Exception as e:
                QTimer.singleShot(0, partial(self.lbl_status_bar.setText, f"⚠️ Ошибка: {e}"))
                QTimer.singleShot(0, partial(animate_test_button, self.btn_test_type, False)) # ✅ Анимация ошибки
        threading.Thread(target=_thread, daemon=True).start()

    # =========================================================================
    # 🚀 УПРАВЛЕНИЕ
    # =========================================================================
    def load_proxy(self, slug: str):
        self.stop_flag.clear()
        self.inp_slug.setText(slug)
        self.lbl_status_bar.setText(f"⏳ Загрузка данных для {slug}...")
        self.inspector_worker = InspectorWorker(slug, stop_flag=self.stop_flag)
        self.inspector_worker.progress.connect(self.lbl_status_bar.setText)
        self.inspector_worker.finished.connect(self._on_done)
        self.inspector_worker.error.connect(self._on_error)
        self.inspector_worker.start()

    def _start_inspect(self):
        text = self.inp_slug.text().strip()
        if not text or not get_proxy(text): return
        self.load_proxy(text)

    def _on_delete_clicked(self):
        if not self.current_proxy_name or not self.current_data:
            self.lbl_status_bar.setText("⚠️ Сначала загрузите прокси"); return
        provider = self.current_data.get("provider_api")
        if not provider or provider == "—":
            self.lbl_status_bar.setText("⚠️ Нода не привязана к подписке"); return
        self.lbl_status_bar.setText(f"⏳ Удаление {self.current_proxy_name} из {provider}...")
        from core.path_manager import get as get_path
        if yaml is None:
            self.lbl_status_bar.setText("❌ Требуется PyYAML: pip install pyyaml"); return
        try:
            prov_dir = get_path("providers_dir")
            yaml_path = prov_dir / f"{provider}.yaml"
            if not yaml_path.exists():
                matches = list(prov_dir.glob(f"**/{provider}*.yaml"))
                yaml_path = matches[0] if matches else None
            if not yaml_path or not yaml_path.exists():
                self.lbl_status_bar.setText("❌ YAML подписки не найден"); return
            with open(yaml_path, "r", encoding="utf-8") as f: config = yaml.safe_load(f) or {}
            proxies = config.get("proxies", [])
            if not proxies:
                self.lbl_status_bar.setText("❌ Список прокси в YAML пуст."); return
            before = len(proxies)
            config["proxies"] = [p for p in proxies if p.get("name") != self.current_proxy_name]
            if len(config["proxies"]) == before:
                self.lbl_status_bar.setText("⚠️ Нода не найдена в YAML"); return
            backup = yaml_path.with_suffix(f".bak.{int(time.time())}")
            yaml_path.rename(backup)
            with open(yaml_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(config, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
            update_proxy(self.current_proxy_name, {"status": "archived", "active": False, "deleted_from": provider, "deleted_at": time.strftime("%Y-%m-%d %H:%M")})
            subprocess.run(["systemctl", "--user", "restart", "mihomo"], check=True, timeout=5)
            self.lbl_status_bar.setText(f"✅ Удалено. Mihomo перезагружается...")
            QTimer.singleShot(2500, self._clear)
        except Exception as e:
            self.lbl_status_bar.setText(f"❌ Ошибка: {str(e)}")

    def _clear(self):
        self.current_data = {}
        self.current_proxy_name = ""
        self.inp_slug.clear()
        self.current_sessions = "0"
        for lbl in [self.lbl_status_db_val, self.lbl_status_api_val, self.lbl_sessions_val, self.lbl_geo_country, self.lbl_geo_city, self.lbl_geo_org, self.lbl_geo_asn, self.lbl_ping_last, self.lbl_ping_avg, self.lbl_ping_mihomo, self.lbl_source_db, self.lbl_provider_api, self.lbl_type, self.lbl_opts, self.lbl_port, self.lbl_ipv4, self.lbl_date]:
            self._set_val(lbl, "—")
        self.lbl_status_db_ind.setText("🔴")
        self.lbl_status_api_ind.setText("🔴")
        self.lbl_sessions_ind.setText("🔴")
        self._load_flag("un")
        self.lbl_status_bar.setText("🗑️ Очищено.")

    def closeEvent(self, event):
        self.stop_flag.set()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxyInspectorWidget()
    w.resize(750, 550)
    w.setWindowTitle("MH-CONTROL Inspector v0.24.3")
    w.show()
    sys.exit(app.exec())
