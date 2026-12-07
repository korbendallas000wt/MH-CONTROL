#!/usr/bin/env python3
"""proxy_selector.py v1.1.0 | Preset Integration"""
import sys, json, re, threading, yaml
from pathlib import Path
from typing import Dict, List, Optional, Union, Tuple, Set
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
QTableWidget, QTableWidgetItem, QLabel, QHeaderView,
QAbstractItemView, QPushButton, QSizePolicy,
QFileDialog, QMessageBox, QCheckBox, QProgressBar)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QColor, QBrush, QPalette

try:
    from core.db_proxy import load_master_db, update_proxy, batch_update_proxy, reset_cache, get_proxy
    from core.gui_utils import ColumnFilterDialog, apply_column_filter, PresetBuilderDialog
    from core.test_runner import TestWorker
    from core.proxy_exporter import export_to_mihomo_yaml
except ImportError:
    def load_master_db(): return {}
    def update_proxy(name, patch): pass
    def batch_update_proxy(u): pass
    def reset_cache(): pass
    def get_proxy(slug): return {}
    def apply_column_filter(val, filter_val): return True
    def export_to_mihomo_yaml(slugs, path): return False
    class TestWorker: pass
    class ColumnFilterDialog:
        def __init__(self, *a, **k): self.reset_requested = False
        def exec(self): return 0
        def get_selected(self): return set()
    class PresetBuilderDialog:
        def __init__(self, *a, **k): pass
        def exec(self): return 0
        def get_result(self): return None

BASE_DIR = Path(__file__).resolve().parent
DIR_GEN = BASE_DIR / "generated"; DIR_GEN.mkdir(parents=True, exist_ok=True)
FILE_EXPORT = DIR_GEN / "custom-preset.yaml"
VALID_MIHOMO_TYPES = {'http', 'socks5', 'ss', 'vmess', 'trojan', 'vless', 'ssr', 'snell', 'tuic', 'hysteria2', 'hysteria', 'direct', 'reject'}

class SortableItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key=None):
        super().__init__(text)
        self._sort_key = sort_key if sort_key is not None else text
        self.setData(Qt.ItemDataRole.UserRole, self._sort_key)

    def __lt__(self, other):
        try: return float(self._sort_key) < float(other._sort_key)
        except: return str(self._sort_key) < str(other._sort_key)

class ProxySelectorWidget(QWidget):
    inspect_requested = pyqtSignal(str)

    group_nodes_requested = pyqtSignal(str, list)
    active_proxies_requested = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.db: Dict = {}
        self.slug_to_row: Dict[str, int] = {}
        self.column_filters: Dict[int, Union[Set[str], List[Tuple[float, float]]]] = {}
        self.stop_flag = threading.Event()
        self.test_worker = None
        self.current_mode = ""

        self.active_slug_whitelist: Optional[Set[str]] = None

        self._init_ui()
        self._refresh()

        self._save_timer = QTimer(self)
        self._save_timer.timeout.connect(self._flush_db)
        self._save_timer.start(2000)

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10,10,10,10); lay.setSpacing(8)

        top_btns = QHBoxLayout()
        self.btn_refresh = QPushButton("🔄 Сброс / Обновить")
        self.btn_refresh.setToolTip("Сбросить все активные фильтры и перезагрузить данные из БД")
        self.btn_select_all = QPushButton("⭐ Все")
        self.btn_clear_sel = QPushButton("🗑️ Снять")

        # ✅ НОВАЯ КНОПКА: Пресет
        self.btn_preset = QPushButton("📐 Пресет")
        self.btn_preset.setToolTip("Сохранить текущие фильтры и выделение как пресет выборки")

        self.btn_export = QPushButton("💾 Экспорт YAML")
        self.top_ctrl_buttons = [self.btn_refresh, self.btn_select_all, self.btn_clear_sel, self.btn_preset, self.btn_export]
        for b in self.top_ctrl_buttons:
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            top_btns.addWidget(b)
        lay.addLayout(top_btns)

        self.tbl = QTableWidget()
        cols = ["Статус", "Имя/Slug", "Тип", "Страна", "Город", "Регион", "Организация", "ASN", "Пинг", "Среднее", "Источник", "Стек", "Опции", "Порт", "IPv4", "📅 Дата"]
        self.tbl.setColumnCount(len(cols))
        self.tbl.setHorizontalHeaderLabels(cols)
        widths = [80, 150, 65, 80, 90, 90, 100, 70, 60, 70, 110, 60, 85, 55, 110, 110]
        for i, w in enumerate(widths): self.tbl.setColumnWidth(i, w)

        self.tbl.setSortingEnabled(True)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.horizontalHeader().customContextMenuRequested.connect(self._on_header_context_menu)
        self.tbl.cellDoubleClicked.connect(lambda r, c: self._on_double_click(r))
        lay.addWidget(self.tbl)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p% - %v/%m")
        self.progress_bar.setVisible(False)
        lay.addWidget(self.progress_bar)

        bot_btns = QHBoxLayout()
        self.btn_verify = QPushButton("🟢 Проверить статус")
        self.btn_fill_type = QPushButton("🔧 Проверить Тип")
        self.btn_geo = QPushButton("🌍 Проверить ГЕО")
        self.btn_ping = QPushButton("⚡ Проверить Пинг")
        self.btn_stack_valid = QPushButton("🛡️ Валидация Mihomo")
        self.btn_stop = QPushButton("🛑 Стоп"); self.btn_stop.setEnabled(False)

        self.bottom_ctrl_buttons = [self.btn_verify, self.btn_fill_type, self.btn_geo, self.btn_ping, self.btn_stack_valid]
        for b in self.bottom_ctrl_buttons + [self.btn_stop]:
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            bot_btns.addWidget(b)
        lay.addLayout(bot_btns)

        status_lay = QHBoxLayout()
        self.lbl = QLabel("🟡 Ожидание данных...")
        self.chk_overwrite = QCheckBox("Перезапись")
        self.chk_overwrite.setToolTip("Снят: запись только в пустые поля. Отмечен: полная перезапись.")
        status_lay.addWidget(self.lbl, stretch=1)
        status_lay.addWidget(self.chk_overwrite)
        lay.addLayout(status_lay)

        self.btn_refresh.clicked.connect(self._refresh)
        self.btn_select_all.clicked.connect(self.tbl.selectAll)
        self.btn_clear_sel.clicked.connect(self.tbl.clearSelection)
        self.btn_preset.clicked.connect(self._open_preset_builder)  # ✅ ПРИВЯЗКА КНОПКИ ПРЕСЕТА
        self.btn_export.clicked.connect(self._export)
        self.btn_verify.clicked.connect(lambda: self._start_verification("status"))
        self.btn_fill_type.clicked.connect(lambda: self._start_verification("type"))
        self.btn_geo.clicked.connect(lambda: self._start_verification("geo"))
        self.btn_ping.clicked.connect(lambda: self._start_verification("ping"))
        self.btn_stack_valid.clicked.connect(lambda: self._start_verification("mihomo_validation"))
        self.btn_stop.clicked.connect(self._stop_verification)

    def _on_header_context_menu(self, pos):
        col = self.tbl.horizontalHeader().logicalIndexAt(pos)
        if col == -1 or col not in (0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15): return
        self._show_column_filter(col)

    def _show_column_filter(self, col_idx: int):
        values = set()
        visible_slugs = [self.tbl.item(r, 1).text() for r in range(self.tbl.rowCount()) if self.tbl.item(r, 1)]
        for slug in visible_slugs:
            d = self.db.get(slug, {})
            geo = d.get("geo", {})
            if col_idx == 0: values.add(d.get("status", "unknown"))
            elif col_idx == 2: values.add(d.get("type") or "—")
            elif col_idx == 3: values.add(geo.get("country") or "—")
            elif col_idx == 4: values.add(geo.get("city") or "—")
            elif col_idx == 5: values.add(geo.get("region") or "—")
            elif col_idx == 6: values.add(geo.get("org") or "—")
            elif col_idx == 7:
                asn = geo.get("asn")
                values.add(asn if asn is not None else "—")
            elif col_idx == 8:
                lat = d.get("latency")
                values.add(lat if lat is not None else "—")
            elif col_idx == 9:
                avg = d.get("latency_avg")
                values.add(avg if avg is not None else "—")
            elif col_idx == 10: values.add(d.get("provider") or "—")
            elif col_idx == 11:
                stack = d.get("stack_valid")
                values.add("✅" if stack is True else "❌" if stack is False else "—")
            elif col_idx == 12:
                opts = " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—"
                values.add(opts)
            elif col_idx == 13: values.add(d.get("port") or "—")
            elif col_idx == 14: values.add(d.get("ip") or "—")
            elif col_idx == 15:
                created = d.get("created_at")
                values.add((created or "—")[:10])

        if not values:
            if col_idx in self.column_filters:
                values = {"—"}
            else:
                return

        names = {0: "Статус", 2: "Тип", 3: "Страна", 4: "Город", 5: "Регион", 6: "Организация",
                 7: "ASN", 8: "Пинг", 9: "Среднее", 10: "Источник", 11: "Стек", 12: "Опции", 13: "Порт", 14: "IPv4", 15: "Дата"}
        range_config = {
            7: {"is_numeric": True, "ranges": 20}, 8: {"is_numeric": True, "ranges": 20},
            9: {"is_numeric": True, "ranges": 20}, 13: {"is_numeric": True, "ranges": 20}
        }
        cfg = range_config.get(col_idx, {})
        dlg = ColumnFilterDialog(
            names.get(col_idx, f"Колонка {col_idx}"), values, self,
            is_numeric=cfg.get("is_numeric", False), ranges=cfg.get("ranges", 5)
        )
        if dlg.exec() == 1:
            if getattr(dlg, 'reset_requested', False):
                self.column_filters.pop(col_idx, None)
            else:
                selected = dlg.get_selected()
                if not selected or (not cfg.get("is_numeric") and selected == values):
                    self.column_filters.pop(col_idx, None)
                else:
                    self.column_filters[col_idx] = selected
            self._apply_filters()

    def _update_header_highlights(self):
        palette = self.palette()
        highlight_bg = palette.color(QPalette.ColorRole.Highlight)
        highlight_fg = palette.color(QPalette.ColorRole.HighlightedText)
        for col_idx in range(self.tbl.columnCount()):
            item = self.tbl.horizontalHeaderItem(col_idx)
            if not item: continue
            if col_idx in self.column_filters:
                item.setBackground(QBrush(highlight_bg))
                item.setForeground(QBrush(highlight_fg))
                item.setToolTip("🔍 Активен фильтр. Кликните для изменения.")
            else:
                item.setData(Qt.ItemDataRole.BackgroundRole, None)
                item.setData(Qt.ItemDataRole.ForegroundRole, None)
                item.setToolTip("")

    def _refresh(self):
        self.column_filters.clear()
        self.active_slug_whitelist = None
        reset_cache()
        self.db = load_master_db()
        self.slug_to_row.clear()
        self._apply_filters()
        self.lbl.setText("🔄 Данные обновлены, все фильтры сброшены")

    def _apply_filters(self):
        self.tbl.setSortingEnabled(False)
        self.tbl.setRowCount(0)
        self.slug_to_row.clear()
        row = 0

        if self.active_slug_whitelist is not None:
            slugs_to_process = [s for s in self.active_slug_whitelist if s in self.db]
        else:
            slugs_to_process = self.db.keys()

        for slug in slugs_to_process:
            d = self.db[slug]
            geo = d.get("geo", {})
            skip_col = False

            col_map = {
                0: d.get("status", "unknown"),
                2: d.get("type") or "—",
                3: geo.get("country") or "—",
                4: geo.get("city") or "—",
                5: geo.get("region") or "—",
                6: geo.get("org") or "—",
                7: geo.get("asn"),
                8: d.get("latency"),
                9: d.get("latency_avg"),
                10: d.get("provider") or "—",
                11: "✅" if d.get("stack_valid") is True else "❌" if d.get("stack_valid") is False else "—",
                12: " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—",
                13: d.get("port"),
                14: d.get("ip") or "—",
                15: (d.get("created_at") or "—")[:10]
            }

            for c_idx, filter_val in self.column_filters.items():
                if not apply_column_filter(col_map.get(c_idx), filter_val):
                    skip_col = True
                    break

            if skip_col: continue

            self.tbl.insertRow(row)
            self.tbl.setItem(row, 0, SortableItem(d.get("status","unknown")))
            self.tbl.setItem(row, 1, SortableItem(slug))
            self.tbl.setItem(row, 2, SortableItem(d.get("type") or "—"))
            self.tbl.setItem(row, 3, SortableItem(geo.get("country","—")))
            self.tbl.setItem(row, 4, SortableItem(geo.get("city","—")))
            self.tbl.setItem(row, 5, SortableItem(geo.get("region","—")))
            self.tbl.setItem(row, 6, SortableItem(geo.get("org","—")))

            asn = geo.get("asn")
            self.tbl.setItem(row, 7, SortableItem(f"AS{asn}" if asn else "—", asn if isinstance(asn, (int, float)) else 0))

            lat = d.get("latency")
            sort_key_lat = float('inf') if lat is None else float(lat)
            p_item = SortableItem(str(lat) if lat is not None else "—", sort_key_lat)
            if lat is not None: self._color_ping(p_item, lat)
            self.tbl.setItem(row, 8, p_item)

            avg = d.get("latency_avg")
            sort_key_avg = float('inf') if avg is None else float(avg)
            avg_item = SortableItem(str(avg) if avg is not None else "—", sort_key_avg)
            if avg is not None: self._color_ping(avg_item, avg)
            self.tbl.setItem(row, 9, avg_item)

            self.tbl.setItem(row, 10, SortableItem(d.get("provider") or "—"))

            stack_val = col_map[11]
            stack_color = "#27ae60" if d.get("stack_valid") is True else "#c0392b" if d.get("stack_valid") is False else None
            stack_item = SortableItem(stack_val)
            if stack_color:
                stack_item.setForeground(QBrush(QColor(stack_color)))
            self.tbl.setItem(row, 11, stack_item)

            opts = " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—"
            self.tbl.setItem(row, 12, SortableItem(opts))

            self.tbl.setItem(row, 13, SortableItem(str(d.get("port") or "—"), d.get("port") or 0))
            self.tbl.setItem(row, 14, SortableItem(d.get("ip") or "—"))
            self.tbl.setItem(row, 15, SortableItem((d.get("created_at") or "—")[:10]))

            self.slug_to_row[slug] = row
            row += 1

        self.tbl.setSortingEnabled(True)
        self.lbl.setText(f"📊 Показано: {row} из {len(self.db)}")
        self._update_header_highlights()

    def load_from_mihomo_group(self, group_name: str, nodes: list):
        self.column_filters.clear()
        self.active_slug_whitelist = set(nodes)

        missing = [n for n in nodes if n not in self.db]
        if missing:
            QMessageBox.warning(self, "Предупреждение",
                f"{len(missing)} нод из группы '{group_name}' не найдено в локальной БД.")

        self._apply_filters()
        self.lbl.setText(f"📦 Группа '{group_name}': {len(nodes)} нод")

    def load_from_active_connections(self, proxy_list: list):
        self.column_filters.clear()
        self.active_slug_whitelist = set(proxy_list)

        self._apply_filters()
        self.lbl.setText(f"🔗 Активные прокси из соединений: {len(proxy_list)}")

    def _start_verification(self, mode: str):
        if self.test_worker and self.test_worker.isRunning():
            return

        self.stop_flag.clear()
        self.current_mode = mode

        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        candidates = [self.tbl.item(r, 1).text() for r in rows if self.tbl.item(r, 1)] if rows else list(self.slug_to_row.keys())

        if not candidates:
            self.lbl.setText("📭 Нет кандидатов")
            return

        for b in self.top_ctrl_buttons + self.bottom_ctrl_buttons:
            b.setEnabled(False)
        self.btn_stop.setEnabled(True)

        self.progress_bar.setVisible(True)
        self.progress_bar.setMaximum(len(candidates))
        self.progress_bar.setValue(0)
        self.lbl.setText("⚠️ Идёт фоновое обновление БД. Данные в таблице актуализируются по завершении теста.")

        write_mode = 2 if self.chk_overwrite.isChecked() else 1
        self.test_worker = TestWorker(candidates, mode, write_mode, self.stop_flag)

        self.test_worker.progress.connect(self._on_progress)
        self.test_worker.test_finished.connect(self._on_test_finished)
        self.test_worker.all_done.connect(self._verification_done)
        self.test_worker.start()

    def _on_progress(self, current: int, total: int):
        self.progress_bar.setValue(current)
        self.lbl.setText(f"⚠️ Обработано: {current} из {total}. Данные актуализируются по завершении.")

    def _on_test_finished(self, slug: str, success: bool):
        pass

    def _flush_db(self):
        pass

    def _stop_verification(self):
        if self.test_worker and self.test_worker.isRunning():
            self.stop_flag.set()
            self.btn_stop.setEnabled(False)
            self.lbl.setText("⏹️ Остановка... Тест будет прерван, накопленные данные сохранятся.")

    def _verification_done(self, stats: dict):
        self.progress_bar.setVisible(False)

        reset_cache()
        self.db = load_master_db()
        self._apply_filters()

        for b in self.top_ctrl_buttons + self.bottom_ctrl_buttons:
            b.setEnabled(True)
        self.btn_stop.setEnabled(False)

        self.lbl.setText(f"✅ Завершено: проверено {stats['checked']}, успешно {stats['success']}, ошибок {stats['errors']}")

    def _color_ping(self, item, val):
        try:
            v = float(val)
            color = "#27ae60" if v < 100 else "#f39c12" if v < 250 else "#c0392b"
            item.setForeground(QBrush(QColor(color)))
        except: pass

    def _on_double_click(self, row: int):
        item = self.tbl.item(row, 1)
        if item: self.inspect_requested.emit(item.text())

    def _export(self):
        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        if not rows:
            return QMessageBox.warning(self, "Экспорт", "Выделите строки.")

        valid_slugs = []
        for r in rows:
            slug_item = self.tbl.item(r, 1)
            if slug_item:
                slug = slug_item.text()
                proxy = self.db.get(slug)
                if proxy and proxy.get("type") in VALID_MIHOMO_TYPES:
                    valid_slugs.append(slug)

        if not valid_slugs:
            return QMessageBox.warning(self, "Экспорт", "Нет прокси с валидным типом.")

        success = export_to_mihomo_yaml(valid_slugs, str(FILE_EXPORT))

        if success:
            QMessageBox.information(self, "Готово", f"✅ {len(valid_slugs)} нод экспортировано в ./generated/{FILE_EXPORT.name}")
        else:
            QMessageBox.critical(self, "Ошибка", "Не удалось экспортировать прокси. Проверьте права доступа или наличие данных.")

    # ========================================================================
    # ✅ НОВЫЙ МЕТОД: ИНТЕГРАЦИЯ С PRESET BUILDER
    # ========================================================================
    def _open_preset_builder(self):
        """Открывает диалог создания пресета на основе текущих фильтров и выделения."""
        selected_rows_count = len(self.tbl.selectionModel().selectedRows())

        # Инициализируем диалог, передавая текущий контекст Селектора
        dlg = PresetBuilderDialog(self.column_filters, selected_rows_count, self)

        # Если пользователь нажал "💾 Сохранить" или "✅ Применить" (диалог вернул accept)
        if dlg.exec():
            result = dlg.get_result()
            if result:
                preset_name = result.get("name", "unknown")
                self.lbl.setText(f"✅ Пресет '{preset_name}' сохранён в Sources/presets/")

    def closeEvent(self, event):
        self.stop_flag.set()
        if self.test_worker and self.test_worker.isRunning():
            self.test_worker.wait(1000)
        super().closeEvent(event)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxySelectorWidget()
    w.resize(1150, 600)
    w.setWindowTitle("MH-CONTROL Selector v1.1.0 (Preset Integration)")
    w.show()
    sys.exit(app.exec())
