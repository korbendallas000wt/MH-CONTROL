#!/usr/bin/env python3
"""proxy_monitor.py v0.6.0 | apply_column_filter, Range Filters for Time/Traffic"""
import sys, time, threading
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
                             QHeaderView, QAbstractItemView, QLabel, QMenu, QPushButton, QSizePolicy)
from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QBrush, QColor, QPalette

from core.mihomo_api import MihomoClient
from core.proxy_utils import _fmt_bytes, _fmt_duration, IGNORE_NAMES
from core.gui_utils import ColumnFilterDialog, apply_column_filter


class ConnectionsWorker(QThread):
    data_ready = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(self, stop_flag: threading.Event, pause_flag: threading.Event):
        super().__init__()
        self.stop_flag = stop_flag
        self.pause_flag = pause_flag

    def run(self):
        while not self.stop_flag.is_set():
            if self.pause_flag.is_set():
                time.sleep(2)
                continue

            try:
                conns = MihomoClient.get_connections()
                if not conns:
                    time.sleep(1.5)
                    continue

                rows = []
                now_ts = time.time()
                for c in conns:
                    m = c.get("metadata", {})
                    if not isinstance(m, dict):
                        m = {}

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
                    except Exception:
                        pass

                    if up == 0 and down == 0 and raw_sec > 5.0:
                        continue

                    conn_id = c.get("id", "")
                    rows.append((proc, host, proxy, _fmt_duration(c.get("start", "")),
                                 f"↑{_fmt_bytes(up)}", f"↓{_fmt_bytes(down)}", up, down, raw_sec, conn_id))

                self.data_ready.emit(rows)
            except Exception:
                self.error.emit("🔄 Ожидание API...")
                time.sleep(3)
                continue
            time.sleep(2)


class ProxyMonitorWidget(QWidget):
    inspect_requested = pyqtSignal(str)
    active_proxies_requested = pyqtSignal(list)
    group_nodes_requested = pyqtSignal(str, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stop_flag = threading.Event()
        self.pause_flag = threading.Event()
        self.conn_worker = None
        self.original_data = []
        self.sort_col = None
        self.sort_desc = False
        self.column_filters = {}
        self.show_direct = True
        self._init_ui()
        self._start_conn_poller()

    def _init_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        self.conn_tbl = QTableWidget()
        self.conn_tbl.setColumnCount(6)
        self.conn_tbl.setHorizontalHeaderLabels(["🔄 Процесс", "🌐 Хост/Домен", "🔗 Прокси", "⏱️ Время", "⬆️ Трафик", "⬇️ Трафик"])

        for i in range(6):
            self.conn_tbl.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed if i != 1 else QHeaderView.ResizeMode.Stretch)
        self.conn_tbl.setColumnWidth(0, 100)
        self.conn_tbl.setColumnWidth(2, 120)
        self.conn_tbl.setColumnWidth(3, 70)
        for i in range(4, 6):
            self.conn_tbl.setColumnWidth(i, 75)
        self.conn_tbl.setMinimumWidth(590)

        self.conn_tbl.setAlternatingRowColors(True)
        self.conn_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.conn_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

        self.conn_tbl.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.conn_tbl.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conn_tbl.horizontalHeader().customContextMenuRequested.connect(self._on_header_context_menu)
        self.conn_tbl.cellDoubleClicked.connect(self._on_conn_double_click)
        self.conn_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conn_tbl.customContextMenuRequested.connect(self._show_row_context_menu)

        lay.addWidget(self.conn_tbl)

        bot_layout = QVBoxLayout()
        bot_layout.setSpacing(8)

        btn_layout = QHBoxLayout()
        self.btn_pause = QPushButton("⏸️ Пауза полла")
        self.btn_toggle_direct = QPushButton("👁️ DIRECT")
        self.btn_export_proxies = QPushButton("📡 Активные прокси")

        for btn in [self.btn_pause, self.btn_toggle_direct, self.btn_export_proxies]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn_layout.addWidget(btn)

        bot_layout.addLayout(btn_layout)

        self.lbl_status = QLabel("🟢 Готово. Монитор соединений активен.")
        self.lbl_status.setWordWrap(True)
        bot_layout.addWidget(self.lbl_status)

        lay.addLayout(bot_layout)

        self.btn_pause.clicked.connect(self._toggle_pause)
        self.btn_toggle_direct.clicked.connect(self._toggle_direct)
        self.btn_export_proxies.clicked.connect(self._export_active_proxies)

    def _start_conn_poller(self):
        self.stop_flag.clear()
        self.pause_flag.clear()
        self.conn_worker = ConnectionsWorker(self.stop_flag, self.pause_flag)
        self.conn_worker.data_ready.connect(self._update_conn_table)
        self.conn_worker.error.connect(lambda e: self.lbl_status.setText(e))
        self.conn_worker.start()

    def _update_conn_table(self, rows: list):
        if rows:
            self.original_data = rows
            self._apply_view_state()

    def _apply_view_state(self):
        if not self.original_data:
            self.conn_tbl.setRowCount(0)
            return

        data = self.original_data[:]
        filtered_data = []
        raw_map = {3: 8, 4: 6, 5: 7}

        for row in data:
            # 1. DIRECT toggle
            if not self.show_direct and row[2] == "DIRECT":
                continue

            # 2. Column filters
            skip = False
            for col_idx, allowed_vals in self.column_filters.items():
                raw_idx = raw_map.get(col_idx, col_idx)
                if not apply_column_filter(row[raw_idx], allowed_vals):
                    skip = True
                    break

            if not skip:
                filtered_data.append(row)

        data = filtered_data

        # 3. Sorting
        if self.sort_col is not None:
            if self.sort_col == 0: data.sort(key=lambda x: str(x[0]).lower(), reverse=self.sort_desc)
            elif self.sort_col == 1: data.sort(key=lambda x: str(x[1]).lower(), reverse=self.sort_desc)
            elif self.sort_col == 2: data.sort(key=lambda x: str(x[2]).lower(), reverse=self.sort_desc)
            elif self.sort_col == 3: data.sort(key=lambda x: x[8], reverse=self.sort_desc)
            elif self.sort_col == 4: data.sort(key=lambda x: x[6], reverse=self.sort_desc)
            elif self.sort_col == 5: data.sort(key=lambda x: x[7], reverse=self.sort_desc)

        # 4. Render
        self._render_conn_table(data)

        # 5. Status update
        status_parts = []
        if self.column_filters:
            status_parts.append(f"🔍 Фильтры: {len(self.column_filters)}")
        if self.sort_col is not None:
            dir_arrow = "↓" if self.sort_desc else "↑"
            status_parts.append(f"Сорт: {self.conn_tbl.horizontalHeaderItem(self.sort_col).text()} {dir_arrow}")
        if not self.show_direct:
            status_parts.append("🙈 DIRECT скрыт")

        self.lbl_status.setText(" | ".join(status_parts) if status_parts else "🎯 Критерии отбора: не заданы")

    def _render_conn_table(self, rows: list):
        self.conn_tbl.setRowCount(0)
        for proc, host, proxy, dur_str, up_str, down_str, up, down, raw_sec, conn_id in rows:
            r = self.conn_tbl.rowCount()
            self.conn_tbl.insertRow(r)

            proc_item = QTableWidgetItem(proc)
            proc_item.setData(Qt.ItemDataRole.UserRole, conn_id)
            self.conn_tbl.setItem(r, 0, proc_item)

            self.conn_tbl.setItem(r, 1, QTableWidgetItem(host))

            pi = QTableWidgetItem(proxy)
            pi.setForeground(QBrush(QColor("#7f8c8d") if proxy in ("DIRECT", "REJECT") else QColor("#2980b9")))
            self.conn_tbl.setItem(r, 2, pi)

            self.conn_tbl.setItem(r, 3, QTableWidgetItem(dur_str))
            self.conn_tbl.setItem(r, 4, QTableWidgetItem(up_str))
            self.conn_tbl.setItem(r, 5, QTableWidgetItem(down_str))

    def _on_header_clicked(self, logical_index: int):
        if not self.original_data: return
        if self.sort_col == logical_index:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col = logical_index
            self.sort_desc = logical_index in (3, 4, 5)
        self._apply_view_state()

    def _on_header_context_menu(self, pos):
        col = self.conn_tbl.horizontalHeader().logicalIndexAt(pos)
        if col in (0, 1, 2, 3, 4, 5):
            self._show_column_filter(col)

    def _show_column_filter(self, col_idx: int):
        if not self.original_data: return

        raw_map = {3: 8, 4: 6, 5: 7}
        if col_idx in raw_map:
            values = {row[raw_map[col_idx]] for row in self.original_data if row[raw_map[col_idx]] is not None}
            names = {3: "Время (сек)", 4: "Трафик ↑ (байт)", 5: "Трафик ↓ (байт)"}
            dlg = ColumnFilterDialog(names.get(col_idx, f"Колонка {col_idx}"), values, self, is_numeric=True, ranges=8)
        else:
            values = {str(row[col_idx]) or "—" for row in self.original_data}
            names = {0: "Процесс", 1: "Хост/Домен", 2: "Прокси"}
            dlg = ColumnFilterDialog(names.get(col_idx, f"Колонка {col_idx}"), values, self)

        if dlg.exec() == 1:
            if getattr(dlg, 'reset_requested', False):
                self.column_filters.pop(col_idx, None)
            else:
                selected = dlg.get_selected()
                if not selected:
                    self.column_filters.pop(col_idx, None)
                else:
                    self.column_filters[col_idx] = selected

            self._update_header_highlights()
            self._apply_view_state()

    def _update_header_highlights(self):
        palette = self.palette()
        highlight_bg = palette.color(QPalette.ColorRole.Highlight)
        highlight_fg = palette.color(QPalette.ColorRole.HighlightedText)

        for col_idx in range(self.conn_tbl.columnCount()):
            item = self.conn_tbl.horizontalHeaderItem(col_idx)
            if not item: continue

            if col_idx in self.column_filters:
                item.setBackground(QBrush(highlight_bg))
                item.setForeground(QBrush(highlight_fg))
                item.setToolTip("🔍 Активен фильтр. ПКМ для изменения.")
            else:
                item.setData(Qt.ItemDataRole.BackgroundRole, None)
                item.setData(Qt.ItemDataRole.ForegroundRole, None)
                item.setToolTip("")

    def _on_conn_double_click(self, row, col):
        if col != 2: return
        item = self.conn_tbl.item(row, 2)
        if not item: return
        name = item.text()
        if name not in IGNORE_NAMES:
            self.inspect_requested.emit(name)
        else:
            self.lbl_status.setText(f"📦 Запрос состава группы '{name}'...")
            nodes = MihomoClient.get_proxy_group_members(name)
            if nodes:
                self.lbl_status.setText(f"✅ Группа '{name}': {len(nodes)} нод → Селектор")
                self.group_nodes_requested.emit(name, nodes)
            else:
                self.lbl_status.setText(f"⚠️ Группа '{name}' пуста или не найдена в API")

    def _show_row_context_menu(self, pos):
        selected_rows = {item.row() for item in self.conn_tbl.selectedItems()}
        if not selected_rows:
            return

        menu = QMenu(self)
        close_action = menu.addAction(f"🚫 Закрыть выделенные соединения ({len(selected_rows)})")

        def close_selected_connections():
            conn_ids = set()
            for row in selected_rows:
                proc_item = self.conn_tbl.item(row, 0)
                conn_id = proc_item.data(Qt.ItemDataRole.UserRole) if proc_item else None
                if conn_id:
                    conn_ids.add(conn_id)

            if not conn_ids:
                self.lbl_status.setText("⚠️ Не удалось определить ID выделенных соединений")
                return

            closed_count = 0
            for conn_id in conn_ids:
                if MihomoClient.close_connection(conn_id):
                    closed_count += 1

            if closed_count > 0:
                self.lbl_status.setText(f"✅ Успешно закрыто соединений: {closed_count}")
                self._apply_view_state()
            else:
                self.lbl_status.setText("⚠️ Не удалось закрыть выделенные соединения")

        close_action.triggered.connect(close_selected_connections)
        menu.exec(self.conn_tbl.mapToGlobal(pos))

    def _toggle_pause(self):
        if self.pause_flag.is_set():
            self.pause_flag.clear()
            self.btn_pause.setText("⏸️ Пауза полла")
            self.lbl_status.setText("🟢 Готово. Монитор соединений активен.")
        else:
            self.pause_flag.set()
            self.btn_pause.setText("▶️ Продолжить")
            self.lbl_status.setText("⏸️ Полл приостановлен (данные заморожены)")

    def _toggle_direct(self):
        self.show_direct = not self.show_direct
        self.btn_toggle_direct.setText("👁️ DIRECT" if self.show_direct else "🙈 DIRECT")
        self._apply_view_state()

    def _export_active_proxies(self):
        proxies = set()
        for row in self.original_data:
            proxy = row[2]
            if proxy and proxy not in IGNORE_NAMES:
                proxies.add(proxy)

        proxy_list = sorted(list(proxies))
        if proxy_list:
            self.active_proxies_requested.emit(proxy_list)
            self.lbl_status.setText(f"📡 Отправлено {len(proxy_list)} уникальных прокси в Селектор")
        else:
            self.lbl_status.setText("⚠️ Активные прокси не найдены")

    def closeEvent(self, event):
        self.stop_flag.set()
        if self.conn_worker and self.conn_worker.isRunning():
            self.conn_worker.wait(1000)
        super().closeEvent(event)
