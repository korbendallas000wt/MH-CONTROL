#!/usr/bin/env python3
"""
proxy_inspector.py v2.2.0 | Надёжный маппинг провайдеров и точная компоновка
✅ UI обновляется ТОЛЬКО после all_done (batch_update завершён в ядре).
✅ Строгий порядок строк: Статус (5 строк), Производительность (5 строк).
✅ Провайдер определяется через get_active_providers_map(), а не из live_info.
✅ Удаление работает через remove_proxy_from_yaml для всех найденных провайдеров ноды.
"""
import sys, time, threading
from functools import partial
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QLabel, QGroupBox, QSizePolicy)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from core.mihomo_api import MihomoClient
from core.test_runner import TestWorker
from core.db_proxy import get_proxy, reset_cache, update_proxy
from core.path_manager import get as get_path

BASE_DIR = Path(__file__).resolve().parent
FLAGS_DIR = BASE_DIR / "assets" / "flags"

# ============================================================================
# 🎨 ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ UI
# ============================================================================
def create_row(label_text: str) -> tuple[QWidget, QLabel]:
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 2, 0, 2)
    lbl_name = QLabel(label_text)
    lbl_name.setStyleSheet("font-weight: bold;")
    lbl_val = QLabel("—")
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
    lbl_val, lbl_ind = QLabel("—"), QLabel("🔴")
    lbl_ind.setStyleSheet("font-size: 14pt;")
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

def animate_test_button(btn: QPushButton, success: bool, duration_ms: int = 1500):
    color = "#27ae60" if success else "#c0392b"
    btn.setStyleSheet(f"background-color: {color}; color: white;")
    QTimer.singleShot(duration_ms, lambda: btn.setStyleSheet(""))

# ============================================================================
# 🖥️ ГЛАВНЫЙ ВИДЖЕТ
# ============================================================================
class ProxyInspectorWidget(QWidget):
    back_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stop_flag = threading.Event()
        self.worker = None
        self.current_proxy_name = ""
        self._init_ui()

    def _load_flag(self, code: str):
        code = (code or "un").lower()
        svg_path = FLAGS_DIR / f"{code}.svg" if (FLAGS_DIR / f"{code}.svg").exists() else FLAGS_DIR / "un.svg"
        if svg_path.exists():
            renderer, pixmap = QSvgRenderer(str(svg_path)), QPixmap(120, 80)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            self.lbl_flag.setPixmap(pixmap)

    def _init_ui(self):
        main_lay = QVBoxLayout(self)
        main_lay.setContentsMargins(12, 12, 12, 12)
        main_lay.setSpacing(12)

        # Верхняя панель
        top_lay = QHBoxLayout()
        self.btn_back = QPushButton("⬅️ Назад")
        self.btn_paste = QPushButton("📋 Вставить")
        self.inp_slug = QLineEdit()
        self.inp_slug.setPlaceholderText("Имя ноды (slug) | Enter для загрузки")
        top_lay.addWidget(self.btn_back)
        top_lay.addWidget(self.btn_paste)
        top_lay.addWidget(self.inp_slug, stretch=1)
        main_lay.addLayout(top_lay)

        # Пара 1: Статус и GEO (строго 5 строк в Статусе, 5 строк в GEO)
        pair1_lay = QHBoxLayout()
        pair1_lay.setSpacing(12)

        self.grp_status = create_groupbox("🟢 СТАТУС")
        # 1. Статус (База)
        self.row_status, self.lbl_status_val, self.lbl_status_ind = create_status_row("Статус (База):")
        # 2. Статус (Mihomo)
        self.row_mihomo, self.lbl_mihomo_val, self.lbl_mihomo_ind = create_status_row("Статус (Mihomo):")
        # 3. Сессии
        self.row_sessions, self.lbl_sessions_val, self.lbl_sessions_ind = create_status_row("Сессии:")
        # 4. Качество
        self.row_quality, self.lbl_quality = create_row("Качество:")
        # 5. Теги
        self.row_tags, self.lbl_tags = create_row("Теги:")

        for r in [self.row_status, self.row_mihomo, self.row_sessions, self.row_quality, self.row_tags]:
            self.grp_status.layout().addWidget(r)
        self.grp_status.layout().addStretch()
        self.btn_test_status = create_test_button("🛠️ Тест статуса")
        self.btn_test_status.clicked.connect(self._test_status)
        self.grp_status.layout().addWidget(self.btn_test_status)

        self.grp_geo = create_groupbox("🌍 GEO ДАННЫЕ")
        geo_inner = QHBoxLayout()
        geo_rows = QVBoxLayout()
        geo_rows.setSpacing(4)
        self.row_country, self.lbl_country = create_row("Страна:")
        self.row_region, self.lbl_region = create_row("Регион:")
        self.row_city, self.lbl_city = create_row("Город:")
        self.row_org, self.lbl_org = create_row("Организация:")
        self.row_asn, self.lbl_asn = create_row("ASN:")
        for r in [self.row_country, self.row_region, self.row_city, self.row_org, self.row_asn]:
            geo_rows.addWidget(r)

        self.lbl_flag = QLabel()
        self.lbl_flag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_flag.setFixedSize(120, 80)
        self.lbl_flag.setStyleSheet("border: 1px solid palette(mid); border-radius: 4px;")

        geo_inner.addLayout(geo_rows, stretch=1)
        geo_inner.addWidget(self.lbl_flag)
        self.grp_geo.layout().addLayout(geo_inner)
        self.grp_geo.layout().addStretch()
        self.btn_test_geo = create_test_button("🛠️ Тест GEO")
        self.btn_test_geo.clicked.connect(self._test_geo)
        self.grp_geo.layout().addWidget(self.btn_test_geo)

        pair1_lay.addWidget(self.grp_status, stretch=1)
        pair1_lay.addWidget(self.grp_geo, stretch=1)
        main_lay.addLayout(pair1_lay, stretch=1)

        # Пара 2: Производительность и Техданные (строго 5 строк в Производительности)
        pair2_lay = QHBoxLayout()
        pair2_lay.setSpacing(12)

        self.grp_perf = create_groupbox("⚡ ПРОИЗВОДИТЕЛЬНОСТЬ")
        # 1. Пинг (последний)
        self.row_ping, self.lbl_ping = create_row("Пинг (последний):")
        # 2. Пинг (средний)
        self.row_avg, self.lbl_avg = create_row("Пинг (средний):")
        # 3. Пинг (Mihomo)
        self.row_mihomo_ping, self.lbl_mihomo_ping = create_row("Пинг (Mihomo):")
        # 4. Источник
        self.row_src, self.lbl_src = create_row("Источник:")
        # 5. Провайдер (Mihomo)
        self.row_provider, self.lbl_provider = create_row("Провайдер (Mihomo):")

        for r in [self.row_ping, self.row_avg, self.row_mihomo_ping, self.row_src, self.row_provider]:
            self.grp_perf.layout().addWidget(r)
        self.grp_perf.layout().addStretch()
        self.btn_test_ping = create_test_button("🛠️ Тест пинга")
        self.btn_test_ping.clicked.connect(self._test_ping)
        self.grp_perf.layout().addWidget(self.btn_test_ping)

        self.grp_tech = create_groupbox("🔧 ТЕХНИЧЕСКИЕ ДАННЫЕ")
        self.row_type, self.lbl_type = create_row("Тип:")
        self.row_opts, self.lbl_opts = create_row("Сеть/Опции:")
        self.row_port, self.lbl_port = create_row("Порт:")
        self.row_ipv4, self.lbl_ipv4 = create_row("IPv4:")
        self.row_date, self.lbl_date = create_row("Дата создания:")
        for r in [self.row_type, self.row_opts, self.row_port, self.row_ipv4, self.row_date]:
            self.grp_tech.layout().addWidget(r)
        self.grp_tech.layout().addStretch()
        self.btn_test_type = create_test_button("🛠️ Тест типа / Опций")
        self.btn_test_type.clicked.connect(self._test_type)
        self.grp_tech.layout().addWidget(self.btn_test_type)

        pair2_lay.addWidget(self.grp_perf, stretch=1)
        pair2_lay.addWidget(self.grp_tech, stretch=1)
        main_lay.addLayout(pair2_lay, stretch=1)

        # Нижняя панель
        bot_lay = QHBoxLayout()
        self.btn_add = QPushButton("➕ Добавить")
        self.btn_mark = QPushButton("🏷️ Пометить")
        self.btn_del = QPushButton("🗑️ Удалить (ЧС)")
        for btn in [self.btn_add, self.btn_mark, self.btn_del]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_del.setEnabled(True)
        bot_lay.addWidget(self.btn_add)
        bot_lay.addWidget(self.btn_mark)
        bot_lay.addWidget(self.btn_del)
        main_lay.addLayout(bot_lay)

        self.lbl_status_bar = QLabel("🟢 Готово. v2.2.0 (Reliable Provider Mapping)")
        main_lay.addWidget(self.lbl_status_bar)

        # Связи
        self.btn_back.clicked.connect(self.back_requested.emit)
        self.btn_paste.clicked.connect(lambda: self.inp_slug.setText(QApplication.clipboard().text().strip()))
        self.inp_slug.returnPressed.connect(self._start_inspect)
        self.btn_del.clicked.connect(self._on_delete_clicked)

        self._load_flag("un")

    def _set_val(self, lbl: QLabel, val: any, color: str = None):
        txt = str(val) if val not in (None, "", "-", "unknown", "pending", "—") else "—"
        lbl.setText(txt)
        lbl.setStyleSheet(f"color: {color}; font-weight: bold;" if color else "")

    def _fill_ui(self, meta: dict, live_info: dict, sessions: int, provider_display: str):
        if not meta: return
        live_info = live_info or {}

        # 1. GEO
        g = meta.get("geo", {}) or {}
        self._load_flag(g.get("code"))
        self._set_val(self.lbl_country, g.get("country"))
        self._set_val(self.lbl_region, g.get("region"))
        self._set_val(self.lbl_city, g.get("city"))
        self._set_val(self.lbl_org, g.get("org"))
        asn = g.get("asn")
        self._set_val(self.lbl_asn, f"AS{asn}" if isinstance(asn, int) else (str(asn) or "—"))

        # 2. СТАТУС (5 строк)
        status = meta.get("status", "—")
        self._set_val(self.lbl_status_val, status)
        self.lbl_status_ind.setText("🟢" if status == "alive" else "🔴")

        is_alive_mihomo = live_info.get("alive", False)
        self.lbl_mihomo_ind.setText("🟢" if is_alive_mihomo else "🔴")
        self._set_val(self.lbl_mihomo_val, "Online" if is_alive_mihomo else "Offline")

        sessions_val = sessions if sessions is not None else 0
        self._set_val(self.lbl_sessions_val, str(sessions_val))
        self.lbl_sessions_ind.setText("🟢" if sessions_val > 0 else "🔴")

        self._set_val(self.lbl_quality, meta.get("score", meta.get("quality", "—")))
        self._set_val(self.lbl_tags, meta.get("tags", "—"))

        # 3. ПРОИЗВОДИТЕЛЬНОСТЬ (5 строк)
        history = live_info.get("history", [])
        if history:
            last_5 = history[-5:]
            ping_str = ", ".join([f"{p} мс" for p in last_5 if p > 0]) or "—"
            self._set_val(self.lbl_mihomo_ping, ping_str)
        else:
            self._set_val(self.lbl_mihomo_ping, "—")

        lat = meta.get("latency")
        color = "#27ae60" if lat and lat < 100 else "#f39c12" if lat and lat < 250 else "#c0392b" if lat else None
        self._set_val(self.lbl_ping, f"{lat} мс" if lat else "—", color)
        self._set_val(self.lbl_avg, f"{meta.get('latency_avg')} мс" if meta.get('latency_avg') else "—")
        self._set_val(self.lbl_src, meta.get("source", "—"))
        self._set_val(self.lbl_provider, provider_display)

        # 4. ТЕХНИЧЕСКИЕ ДАННЫЕ
        base_type = (meta.get("type") or "").lower()
        live_type = (live_info.get("type") or "").lower()

        if not base_type or base_type in ("unknown", "—") or not live_type or live_type in ("unknown", "—"):
            display_type = live_type.capitalize() if live_type and live_type not in ("unknown", "—") else (base_type.capitalize() if base_type else "—")
            self._set_val(self.lbl_type, display_type, "#27ae60")
        elif base_type == live_type:
            self._set_val(self.lbl_type, base_type.capitalize(), "#27ae60")
        else:
            self._set_val(self.lbl_type, f"База: {base_type} | Mihomo: {live_info.get('type')}", "#c0392b")

        if live_info:
            net = live_info.get("network", "tcp").upper()
            tls = "🔒TLS" if live_info.get("tls") else ""
            udp = "🌊UDP" if live_info.get("udp") else "UDP❌"
            xudp = "🌀XUDP" if live_info.get("xudp") else ""
            opts = " + ".join(filter(None, [net, tls, udp, xudp]))
            self._set_val(self.lbl_opts, opts or "—")
        else:
            opts = " ".join(filter(None, ["🌊UDP" if meta.get("udp") else "UDP❌", "🌀XUDP" if meta.get("xudp") else "", "🔒TLS" if meta.get("tls") else ""])) or "—"
            self._set_val(self.lbl_opts, opts)

        self._set_val(self.lbl_port, meta.get("port", "—"))
        ip = meta.get("ip")
        self._set_val(self.lbl_ipv4, ip if ip and ":" not in str(ip) else "—")
        created = meta.get("created_at")
        self._set_val(self.lbl_date, created[:19].replace("T", " ") if created else "—")

    def load_proxy(self, slug: str):
        reset_cache()
        meta = get_proxy(slug)
        if meta:
            self.current_proxy_name = slug
            self.inp_slug.setText(slug)
            try:
                live_info = MihomoClient.get_proxy_live_info(slug)
                sessions = MihomoClient.count_active_sessions(slug)

                # 🆕 Надёжный маппинг провайдеров
                providers_map = MihomoClient.get_active_providers_map()
                target_providers = providers_map.get(slug, [])
                provider_display = ", ".join(target_providers) if target_providers else (live_info.get("provider") or "—")

            except Exception:
                live_info, sessions, provider_display = {}, 0, "—"

            self._fill_ui(meta, live_info, sessions, provider_display)
            self.lbl_status_bar.setText("✅ Загружено из БД + Mihomo API")
        else:
            self.current_proxy_name = ""
            self.lbl_status_bar.setText("⚠️ Нода не найдена в БД")
            self._clear()

    def _start_inspect(self):
        slug = self.inp_slug.text().strip()
        if slug: self.load_proxy(slug)

    # ========================================================================
    # ⚡ ДЕЛЕГИРОВАНИЕ ТЕСТОВ ЯДРУ (FIXED RACE CONDITION)
    # ========================================================================
    def _run_test(self, mode: str, btn: QPushButton, write_mode: int = 1):
        if not self.current_proxy_name: return
        self.lbl_status_bar.setText(f"⏳ Тест {mode} запущен...")
        self.worker = TestWorker([self.current_proxy_name], mode, write_mode=write_mode, stop_flag=self.stop_flag)
        self.worker.all_done.connect(lambda stats: self._on_test_all_done(stats, btn))
        self.worker.start()

    def _on_test_all_done(self, stats: dict, btn: QPushButton):
        animate_test_button(btn, stats.get("success", 0) > 0)
        reset_cache()
        meta = get_proxy(self.current_proxy_name)
        if meta:
            try:
                live_info = MihomoClient.get_proxy_live_info(self.current_proxy_name)
                sessions = MihomoClient.count_active_sessions(self.current_proxy_name)

                # 🆕 Обновляем маппинг провайдеров и после теста
                providers_map = MihomoClient.get_active_providers_map()
                target_providers = providers_map.get(self.current_proxy_name, [])
                provider_display = ", ".join(target_providers) if target_providers else (live_info.get("provider") or "—")

            except Exception:
                live_info, sessions, provider_display = {}, 0, "—"

            self._fill_ui(meta, live_info, sessions, provider_display)
            self.lbl_status_bar.setText("✅ Тест завершён, данные обновлены")
        else:
            self.lbl_status_bar.setText("⚠️ Ошибка чтения БД после теста")

    def _test_status(self): self._run_test("status", self.btn_test_status, write_mode=2)
    def _test_ping(self): self._run_test("ping", self.btn_test_ping, write_mode=2)
    def _test_type(self): self._run_test("type", self.btn_test_type, write_mode=1)
    def _test_geo(self): self._run_test("geo", self.btn_test_geo, write_mode=2)

    # ========================================================================
    # 🗑️ УПРАВЛЕНИЕ (API Mihomo + БД + YAML)
    # ========================================================================
    def _on_delete_clicked(self):
        if not self.current_proxy_name: return
        self.lbl_status_bar.setText(f"⏳ Обработка удаления {self.current_proxy_name}...")
        try:
            # 🆕 Получаем надёжный список провайдеров для этой ноды
            providers_map = MihomoClient.get_active_providers_map()
            target_providers = providers_map.get(self.current_proxy_name, [])

            if not target_providers:
                self.lbl_status_bar.setText("⚠️ Нода не найдена в активных провайдерах Mihomo")
                return

            # 1. Физическое удаление из YAML-файлов всех найденных провайдеров
            for provider in target_providers:
                MihomoClient.remove_proxy_from_yaml(provider, self.current_proxy_name)

            # 2. Тегирование в БД
            update_proxy(self.current_proxy_name, {"tags": "ЧС", "status": "blacklisted"})

            # 3. Закрытие сессий
            closed_count = MihomoClient.close_connections_by_proxy(self.current_proxy_name)

            # 4. Перезагрузка всех затронутых провайдеров
            for provider in target_providers:
                MihomoClient.reload_provider(provider)

            self.lbl_status_bar.setText(f"✅ Удалено из YAML ({len(target_providers)} пров.), сессии закрыты ({closed_count}), провайдеры перезагружены")
            QTimer.singleShot(2000, self._clear)
        except Exception as e:
            self.lbl_status_bar.setText(f"❌ Ошибка API Mihomo: {str(e)}")

    def _clear(self):
        self.current_proxy_name = ""
        self.inp_slug.clear()
        for lbl in [self.lbl_status_val, self.lbl_mihomo_val, self.lbl_sessions_val, self.lbl_quality, self.lbl_tags,
                    self.lbl_country, self.lbl_region, self.lbl_city, self.lbl_org, self.lbl_asn,
                    self.lbl_ping, self.lbl_avg, self.lbl_mihomo_ping, self.lbl_src, self.lbl_provider,
                    self.lbl_type, self.lbl_opts, self.lbl_port, self.lbl_ipv4, self.lbl_date]:
            self._set_val(lbl, "—")
        self.lbl_status_ind.setText("🔴")
        self.lbl_mihomo_ind.setText("🔴")
        self.lbl_sessions_ind.setText("🔴")
        self._load_flag("un")
        self.lbl_status_bar.setText("🗑️ Очищено.")

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.stop_flag.set()
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxyInspectorWidget()
    w.resize(750, 600)
    w.setWindowTitle("MH-CONTROL Inspector v2.2.0 (Reliable Provider Mapping)")
    w.show()
    sys.exit(app.exec())
