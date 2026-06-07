#!/usr/bin/env python3
"""proxy_monitor.py v0.2.0 | APIClient + Double-Click Routing"""
import sys, time, threading, webbrowser
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem,
                             QHeaderView, QAbstractItemView, QLabel)
from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import QMenu
from core.proxy_utils import APIClient, _fmt_bytes, _fmt_duration, HOST_CHECK_SERVICES, IGNORE_NAMES

class ConnectionsWorker(QThread):
    data_ready = pyqtSignal(list)
    error = pyqtSignal(str)
    def __init__(self, stop_flag: threading.Event):
        super().__init__()
        self.stop_flag = stop_flag
    def run(self):
        while not self.stop_flag.is_set():
            try:
                conns = APIClient.get_connections()
                if not conns: time.sleep(1.5); continue
                rows = []
                now_ts = time.time()
                for c in conns:
                    m = c.get("metadata", {})
                    if not isinstance(m, dict): m = {}
                    proc = m.get("process") or m.get("sourceIP", "?")
                    host = m.get("host") or m.get("destinationIP", "?")
                    chains = c.get("chains") or []
                    proxy = chains[0] if chains else "DIRECT"
                    up = int(c.get("upload") or 0); down = int(c.get("download") or 0)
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
            except Exception as e:
                self.error.emit("⏳ Ожидание API..."); time.sleep(3); continue
            time.sleep(2)

class ProxyMonitorWidget(QWidget):
    inspect_requested = pyqtSignal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.stop_flag = threading.Event()
        self.conn_worker = None
        self.original_data = []
        self.filter_proc = None
        self.sort_col = None
        self.sort_desc = False
        self._init_ui()
        self._start_conn_poller()

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(8)
        self.lbl_status = QLabel("🟢 Готово. Монитор соединений активен.")
        self.lbl_status.setWordWrap(True)
        self.conn_tbl = QTableWidget()
        self.conn_tbl.setColumnCount(6)
        self.conn_tbl.setHorizontalHeaderLabels(["🔄 Процесс", "🌐 Хост/Домен", "🔗 Прокси", "⏱️ Время", "⬆️ Трафик", "⬇️ Трафик"])
        for i in range(6):
            self.conn_tbl.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed if i!=1 else QHeaderView.ResizeMode.Stretch)
        self.conn_tbl.setColumnWidth(0, 100); self.conn_tbl.setColumnWidth(2, 120); self.conn_tbl.setColumnWidth(3, 70)
        for i in range(4, 6): self.conn_tbl.setColumnWidth(i, 75)
        self.conn_tbl.setMinimumWidth(590)
        self.conn_tbl.setAlternatingRowColors(True)
        self.conn_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.conn_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.conn_tbl.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.conn_tbl.cellClicked.connect(self._on_conn_click)
        self.conn_tbl.cellDoubleClicked.connect(self._on_conn_double_click)
        self.conn_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conn_tbl.customContextMenuRequested.connect(self._show_host_menu)
        lay.addWidget(self.lbl_status); lay.addWidget(self.conn_tbl)

    def _start_conn_poller(self):
        self.stop_flag.clear()
        self.conn_worker = ConnectionsWorker(self.stop_flag)
        self.conn_worker.data_ready.connect(self._update_conn_table)
        self.conn_worker.error.connect(lambda e: self.lbl_status.setText(e) if "недоступен" not in e else self.lbl_status.setText("🔄 Ожидание API..."))
        self.conn_worker.start()

    def _update_conn_table(self, rows: list):
        if rows: self.original_data = rows; self._apply_view_state()

    def _apply_view_state(self):
        if not self.original_data: self.conn_tbl.setRowCount(0); return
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
        self.lbl_status.setText(status)

    def _render_conn_table(self, rows: list):
        self.conn_tbl.setRowCount(0)
        for proc, host, proxy, dur_str, up_str, down_str, *_ in rows:
            r = self.conn_tbl.rowCount(); self.conn_tbl.insertRow(r)
            self.conn_tbl.setItem(r, 0, QTableWidgetItem(proc))
            self.conn_tbl.setItem(r, 1, QTableWidgetItem(host))
            pi = QTableWidgetItem(proxy)
            pi.setForeground(QBrush(QColor("#7f8c8d") if proxy in ("DIRECT", "REJECT") else QColor("#2980b9")))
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
        proc_item = self.conn_tbl.item(row, 0)
        if col == 0 and proc_item:
            self.filter_proc = proc_item.text(); self.sort_col = None; self._apply_view_state()

    def _on_conn_double_click(self, row, col):
        if col == 2:
            item = self.conn_tbl.item(row, 2)
            if item and item.text() not in IGNORE_NAMES:
                self.inspect_requested.emit(item.text())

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

    def closeEvent(self, event):
        self.stop_flag.set(); super().closeEvent(event)
