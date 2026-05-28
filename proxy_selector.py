#!/usr/bin/env python3
"""
proxy_selector.py v0.7.0 (UI Refactor + Overwrite Toggle + Unified Disable)
✅ ColumnFilterDialog импортируется из core.gui_utils.py
✅ Чекбокс "Перезапись" вынесен в строку статуса (рядом с lbl)
✅ Кнопки внизу растянуты на всю ширину
✅ При запуске проверки блокируются ВСЕ кнопки управления (верхние и нижние), кроме "Стоп"
✅ Колонки: Статус, Имя, Тип, GEO..., Пинг, Источник, Опции, Порт, IPv4
✅ Логика Overwrite: снят = только пустые поля, отмечен = полная перезапись
"""
import sys, json, socket, re, requests, threading, yaml, time
from pathlib import Path
from typing import Dict, List, Optional, Set
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
QTableWidget, QTableWidgetItem, QLabel, QHeaderView,
QAbstractItemView, QPushButton, QSizePolicy,
QFileDialog, QMessageBox, QCheckBox)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QColor, QBrush
try:
    from core.db_proxy import load_master_db, update_proxy, batch_update_proxy, reset_cache
    from core.gui_utils import ColumnFilterDialog
except ImportError as e:
    print(f"⚠️ Ошибка импорта: {e}. Использую локальные заглушки.")
    def load_master_db() -> Dict: return {}
    def update_proxy(name: str, patch: Dict): pass
    def batch_update_proxy(u: dict): pass
    def reset_cache(): pass
    class ColumnFilterDialog:
        def __init__(self, *a, **k): pass
        def exec(self): return 0
        def get_selected(self): return set()

BASE_DIR = Path(__file__).resolve().parent
DIR_GEN = BASE_DIR / "generated"
DIR_GEN.mkdir(parents=True, exist_ok=True)
FILE_EXPORT = DIR_GEN / "custom-preset.yaml"
IP_PORT_RE = re.compile(r'(\d{1,3}(?:\.\d{1,3}){3})[:\s]+(\d{2,5})')

VALID_MIHOMO_TYPES = {'http', 'socks5', 'ss', 'vmess', 'trojan', 'vless', 'ssr', 'snell', 'tuic', 'hysteria2', 'hysteria', 'direct', 'reject'}

class SortableItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key=None):
        super().__init__(text)
        self._sort_key = sort_key if sort_key is not None else text
        self.setData(Qt.ItemDataRole.UserRole, self._sort_key)
    def __lt__(self, other):
        try: return float(self._sort_key) < float(other._sort_key)
        except: return str(self._sort_key) < str(other._sort_key)

def _detect_proxy_type(ip: str, port: int) -> Optional[str]:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.settimeout(2.5)
        s.connect((ip, int(port)))
        s.send(b'\x05\x01\x00')
        r = s.recv(2)
        if r and len(r) == 2 and r[0] == 0x05: return 'socks5'
        s.send(b'GET http://www.gstatic.com/generate_204 HTTP/1.1\r\nHost: gstatic.com\r\n\r\n')
        r = s.recv(16)
        if r and b'HTTP/' in r: return 'http'
    except Exception: pass
    finally: s.close()
    return None

class VerificationWorker(QThread):
    proxy_updated = pyqtSignal(str, dict)
    progress = pyqtSignal(str, int, int)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    def __init__(self, db_snapshot: Dict, candidates: List[str], mode: str, stop_flag: threading.Event, overwrite: bool):
        super().__init__()
        self.db = db_snapshot
        self.candidates = candidates
        self.mode = mode
        self.stop_flag = stop_flag
        self.overwrite = overwrite
        self.stats = {"checked": 0, "alive": 0, "dead": 0, "geo_ok": 0, "geo_fail": 0, "errors": 0, "typed": 0, "pinged": 0}
        self.stats_lock = threading.Lock()
        self.empty_vals = {None, "", "-", "unknown", "pending"}

    def _safe_patch(self, slug: str, patch: dict) -> Optional[dict]:
        if self.overwrite: return patch
        meta = self.db.get(slug, {})
        filtered = {}
        for k, v in patch.items():
            old = meta.get(k)
            if old in self.empty_vals:
                filtered[k] = v
            elif k == "geo":
                old_g = old or {}
                if not old_g.get("country"): filtered[k] = v
            elif k in ("port", "latency", "latency_avg", "latency_min", "latency_max", "ping_samples"):
                if old is None: filtered[k] = v
        return filtered if filtered else None

    def run(self):
        total = len(self.candidates)
        if total == 0:
            self.progress.emit("📭 Нет кандидатов", 0, 0)
            self.finished.emit(self.stats)
            return
        if self.mode == "geo": self._run_geo_batch(); return
        if self.mode == "fill_type": self._run_fill_type(); return
        if self.mode == "ping": self._run_ping_only(); return
        self._run_standard_verification()

    def _run_standard_verification(self):
        total = len(self.candidates)
        self.progress.emit(f"📦 Начинаю проверку {total} нод...", 0, total)
        def verify_proxy(slug: str) -> Optional[tuple]:
            if self.stop_flag.is_set(): return None
            meta = self.db.get(slug, {})
            ip, port = meta.get("ip"), meta.get("port")
            patch = {"status": "checking", "last_check": datetime.now().isoformat()}
            if not ip or not port: return None
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(1.5); s.connect_ex((ip, int(port))); s.close()
                patch["status"] = "alive"; patch["network"] = "tcp"
                with self.stats_lock: self.stats["alive"] += 1
            except Exception:
                patch["status"] = "dead"; patch["latency"] = None
                with self.stats_lock: self.stats["dead"] += 1

            if not meta.get("geo", {}).get("country"):
                try:
                    r = requests.get(f"http://ip-api.com/json/{ip}", timeout=3)
                    if r.status_code == 200 and r.json().get("status") == "success":
                        g = r.json()
                        patch["geo"] = {"country": g["country"], "city": g["city"], "code": g["countryCode"],
                                        "region": g.get("regionName"), "org": g.get("org"),
                                        "asn": g.get("as", "").split(" ")[0] if g.get("as") else None}
                        with self.stats_lock: self.stats["geo_ok"] += 1
                    else:
                        with self.stats_lock: self.stats["geo_fail"] += 1
                except Exception:
                    with self.stats_lock: self.stats["geo_fail"] += 1

            try:
                start = time.time()
                requests.get("http://gstatic.com/generate_204", proxies={"http": f"http://{ip}:{port}"}, timeout=2)
                latency = int((time.time() - start) * 1000)
                avg = meta.get("latency_avg", latency)
                n = meta.get("ping_samples", 0)
                new_avg = (avg * n + latency) / (n + 1)
                if n >= 50: n = 0; avg = latency
                else: n += 1
                patch.update({"latency": latency, "latency_avg": round(new_avg, 1),
                              "latency_min": min(meta.get("latency_min", 9999), latency),
                              "latency_max": max(meta.get("latency_max", 0), latency), "ping_samples": n})
                with self.stats_lock: self.stats["checked"] += 1
            except Exception:
                patch["latency"] = 9999

            safe_p = self._safe_patch(slug, patch)
            if safe_p: return slug, safe_p
            return None

        with ThreadPoolExecutor(max_workers=16) as ex:
            futs = {ex.submit(verify_proxy, s): s for s in self.candidates}
            for i, f in enumerate(as_completed(futs), 1):
                if self.stop_flag.is_set(): break
                try:
                    res = f.result()
                    if res: self.proxy_updated.emit(*res)
                except Exception as e:
                    with self.stats_lock: self.stats["errors"] += 1
                    self.error.emit(f"⚠️ Поток: {str(e)[:40]}")
                self.progress.emit(f"⏳ Проверка...", i, total)
        self.finished.emit(self.stats)

    def _run_fill_type(self):
        total = len(self.candidates)
        self.progress.emit(f"🔧 Детекция типа: {total} нод...", 0, total)
        def detect_type(slug: str):
            if self.stop_flag.is_set(): return
            meta = self.db.get(slug, {})
            ip, port = meta.get("ip"), meta.get("port")
            if not ip or not port: return
            patch = {"type": _detect_proxy_type(ip, port) or meta.get("type", "-")}
            safe_p = self._safe_patch(slug, patch)
            if safe_p:
                self.proxy_updated.emit(slug, safe_p)
                with self.stats_lock: self.stats["typed"] += 1

        with ThreadPoolExecutor(max_workers=20) as ex:
            futs = [ex.submit(detect_type, s) for s in self.candidates]
            for i, f in enumerate(as_completed(futs), 1):
                if self.stop_flag.is_set(): break
                try: f.result()
                except: pass
                self.progress.emit(f"🔧 Тип {i}/{total}", i, total)
        self.finished.emit(self.stats)

    def _run_ping_only(self):
        total = len(self.candidates)
        self.progress.emit(f"⚡ Пере-пинг: {total} нод...", 0, total)
        def ping(slug: str):
            if self.stop_flag.is_set(): return
            meta = self.db.get(slug, {})
            ip, port = meta.get("ip"), meta.get("port")
            if not ip or not port: return
            try:
                start = time.time()
                requests.get("http://gstatic.com/generate_204", proxies={"http": f"http://{ip}:{port}"}, timeout=2)
                latency = int((time.time() - start) * 1000)
                avg = meta.get("latency_avg", latency); n = meta.get("ping_samples", 0)
                new_avg = (avg * n + latency) / (n + 1)
                if n >= 50: n = 0; avg = latency
                else: n += 1
                patch = {"latency": latency, "latency_avg": round(new_avg, 1),
                         "latency_min": min(meta.get("latency_min", 9999), latency),
                         "latency_max": max(meta.get("latency_max", 0), latency), "ping_samples": n}
                safe_p = self._safe_patch(slug, patch)
                if safe_p:
                    self.proxy_updated.emit(slug, safe_p)
                    with self.stats_lock: self.stats["pinged"] += 1
            except: pass
        with ThreadPoolExecutor(max_workers=24) as ex:
            futs = [ex.submit(ping, s) for s in self.candidates]
            for i, f in enumerate(as_completed(futs), 1):
                if self.stop_flag.is_set(): break
                try: f.result()
                except: pass
                self.progress.emit(f"📊 Пинг {i}/{total}", i, total)
        self.finished.emit(self.stats)

    def _run_geo_batch(self):
        ip_to_slugs: Dict[str, List[str]] = {}
        for s in self.candidates:
            ip = self.db.get(s, {}).get("ip")
            if ip and ":" not in ip: ip_to_slugs.setdefault(ip, []).append(s)
        ips = list(ip_to_slugs.keys())
        total = len(ips)
        if total == 0: self.progress.emit("📭 Нет пропущенных GEO", 0, 0); self.finished.emit(self.stats); return
        self.progress.emit(f"🌍 GEO Batch: {total} IP...", 0, total)
        processed = 0; batch_size = 45
        for i in range(0, len(ips), batch_size):
            if self.stop_flag.is_set(): break
            chunk = ips[i:i+batch_size]
            try:
                r = requests.post("http://ip-api.com/batch", json=chunk, timeout=10); r.raise_for_status(); results = r.json()
                for idx, ip in enumerate(chunk):
                    res = results[idx]; patch = {}
                    if res.get("status") == "success":
                        patch["geo"] = {"country": res["country"], "city": res["city"], "code": res["countryCode"],
                                        "region": res.get("regionName"), "org": res.get("org"),
                                        "asn": res.get("as", "").split(" ")[0] if res.get("as") else None}
                    else:
                        with self.stats_lock: self.stats["geo_fail"] += 1
                    for slug in ip_to_slugs.get(ip, []):
                        safe_p = self._safe_patch(slug, patch)
                        if safe_p: self.proxy_updated.emit(slug, safe_p)
                        with self.stats_lock: self.stats["geo_ok"] += 1
            except Exception as e:
                self.error.emit(f"⚠️ GEO batch: {str(e)[:30]}")
                with self.stats_lock: self.stats["geo_fail"] += len(chunk)
            processed += len(chunk); self.progress.emit(f"🌍 GEO {processed}/{total}", processed, total)
            if i + batch_size < len(ips): time.sleep(1.4)
        self.finished.emit(self.stats)

class ProxySelectorWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.db: Dict = {}
        self.slug_to_row: Dict[str, int] = {}
        self.pending_updates: List = []
        self.column_filters: Dict[int, set] = {}
        self.stop_flag = threading.Event()
        self.worker = None
        self._init_ui()
        self._refresh()
        self._save_timer = QTimer(self)
        self._save_timer.timeout.connect(self._flush_db)
        self._save_timer.start(2000)

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10,10,10,10); lay.setSpacing(8)

        # TOP BUTTONS
        top_btns = QHBoxLayout()
        self.btn_refresh = QPushButton("🔄 Обновить")
        self.btn_select_all = QPushButton("⭐ Все")
        self.btn_clear_sel = QPushButton("🗑️ Снять")
        self.btn_export = QPushButton("💾 Экспорт YAML")
        self.top_ctrl_buttons = [self.btn_refresh, self.btn_select_all, self.btn_clear_sel, self.btn_export]
        for b in self.top_ctrl_buttons:
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            top_btns.addWidget(b)
        lay.addLayout(top_btns)

        # TABLE
        self.tbl = QTableWidget()
        cols = ["Статус", "Имя/Slug", "Тип", "Страна", "Город", "Регион", "Организация", "ASN", "Пинг", "Среднее", "Источник", "Опции", "Порт", "IPv4"]
        self.tbl.setColumnCount(len(cols)); self.tbl.setHorizontalHeaderLabels(cols)
        widths = [80, 150, 65, 80, 90, 90, 100, 70, 60, 70, 110, 85, 55, 110]
        for i, w in enumerate(widths): self.tbl.setColumnWidth(i, w)
        self.tbl.setSortingEnabled(True); self.tbl.setAlternatingRowColors(True)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.horizontalHeader().customContextMenuRequested.connect(self._on_header_context_menu)
        lay.addWidget(self.tbl)

        # BOTTOM BUTTONS
        bot_btns = QHBoxLayout()
        self.btn_verify = QPushButton("📞 Проверить")
        self.btn_geo = QPushButton("🌍 Проверить ГЕО")
        self.btn_ping = QPushButton("⚡ Проверить Пинг")
        self.btn_fill_type = QPushButton("🔧 Проверить Тип")
        self.btn_stop = QPushButton("🛑 Стоп"); self.btn_stop.setEnabled(False)
        self.bottom_ctrl_buttons = [self.btn_verify, self.btn_geo, self.btn_ping, self.btn_fill_type]
        for b in self.bottom_ctrl_buttons + [self.btn_stop]:
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            bot_btns.addWidget(b)
        lay.addLayout(bot_btns)

        # STATUS BAR + CHECKBOX
        status_lay = QHBoxLayout()
        self.lbl = QLabel("🟡 Ожидание данных...")
        self.chk_overwrite = QCheckBox("Перезапись")
        self.chk_overwrite.setToolTip("Снят: запись только в пустые поля. Отмечен: полная перезапись.")
        status_lay.addWidget(self.lbl, stretch=1)
        status_lay.addWidget(self.chk_overwrite)
        lay.addLayout(status_lay)

        # CONNECTIONS
        self.btn_refresh.clicked.connect(self._refresh)
        self.btn_select_all.clicked.connect(self.tbl.selectAll)
        self.btn_clear_sel.clicked.connect(self.tbl.clearSelection)
        self.btn_export.clicked.connect(self._export)
        self.btn_verify.clicked.connect(lambda: self._start_verification("verify"))
        self.btn_geo.clicked.connect(lambda: self._start_verification("geo"))
        self.btn_ping.clicked.connect(lambda: self._start_verification("ping"))
        self.btn_fill_type.clicked.connect(lambda: self._start_verification("fill_type"))
        self.btn_stop.clicked.connect(self._stop_verification)

    def _on_header_context_menu(self, pos):
        col = self.tbl.horizontalHeader().logicalIndexAt(pos)
        if col == -1 or col not in (0, 2, 3, 4, 5, 6, 7, 10): return
        self._show_column_filter(col)

    def _show_column_filter(self, col_idx: int):
        values = {self.tbl.item(r, col_idx).text() for r in range(self.tbl.rowCount()) if self.tbl.item(r, col_idx)}
        if not values: return
        names = {0: "Статус", 2: "Тип", 3: "Страна", 4: "Город", 5: "Регион", 6: "Организация", 7: "ASN", 10: "Источник"}
        dlg = ColumnFilterDialog(names.get(col_idx, f"Колонка {col_idx}"), values, self)
        if dlg.exec() == 1:
            selected = dlg.get_selected()
            if selected == values: self.column_filters.pop(col_idx, None)
            else: self.column_filters[col_idx] = selected
            self._apply_filters()

    def _refresh(self):
        self.column_filters.clear(); reset_cache()
        self.db = load_master_db(); self.slug_to_row.clear()
        self._apply_filters()

    def _apply_filters(self):
        self.tbl.setSortingEnabled(False); self.tbl.setRowCount(0); self.slug_to_row.clear()
        row = 0
        for slug, d in self.db.items():
            geo = d.get("geo", {})
            skip_col = False
            for c_idx, allowed in self.column_filters.items():
                if c_idx == 0: val = d.get("status", "unknown")
                elif c_idx == 2: val = d.get("type", "—")
                elif c_idx == 3: val = geo.get("country", "—")
                elif c_idx == 4: val = geo.get("city", "—")
                elif c_idx == 5: val = geo.get("region", "—")
                elif c_idx == 6: val = geo.get("org", "—")
                elif c_idx == 7: val = str(geo.get("asn", "—"))
                elif c_idx == 10: val = d.get("provider", "—")
                else: val = "—"
                if val not in allowed: skip_col = True; break
            if skip_col: continue

            self.tbl.insertRow(row)
            # 0: Статус
            st = d.get("status","unknown")
            s_item = SortableItem(st)
            if st == "alive": s_item.setForeground(QBrush(QColor("#27ae60")))
            elif st in ("dead","fail"): s_item.setForeground(QBrush(QColor("#c0392b")))
            elif st == "checking": s_item.setForeground(QBrush(QColor("#2980b9")))
            self.tbl.setItem(row, 0, s_item)
            # 1: Slug
            self.tbl.setItem(row, 1, SortableItem(slug))
            # 2: Тип
            self.tbl.setItem(row, 2, SortableItem(d.get("type") or "—"))
            # 3-7: GEO
            self.tbl.setItem(row, 3, SortableItem(geo.get("country","—")))
            self.tbl.setItem(row, 4, SortableItem(geo.get("city","—")))
            self.tbl.setItem(row, 5, SortableItem(geo.get("region","—")))
            self.tbl.setItem(row, 6, SortableItem(geo.get("org","—")))
            asn = geo.get("asn")
            self.tbl.setItem(row, 7, SortableItem(f"AS{asn}" if asn else "—", asn if isinstance(asn, int) else 0))
            # 8-9: Пинг
            lat = d.get("latency")
            p_item = SortableItem(str(lat) if lat is not None else "—", lat if lat is not None else 0)
            if lat is not None: self._color_ping(p_item, lat)
            self.tbl.setItem(row, 8, p_item)
            avg = d.get("latency_avg", "—")
            avg_item = SortableItem(str(avg) if avg != "—" else "—", avg if avg != "—" else 0)
            if avg != "—": self._color_ping(avg_item, avg)
            self.tbl.setItem(row, 9, avg_item)
            # 10: Источник
            self.tbl.setItem(row, 10, SortableItem(d.get("provider") or "—"))
            # 11: Опции
            opts = " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—"
            self.tbl.setItem(row, 11, SortableItem(opts))
            # 12: Порт
            self.tbl.setItem(row, 12, SortableItem(str(d.get("port") or "—"), d.get("port") or 0))
            # 13: IPv4
            self.tbl.setItem(row, 13, SortableItem(d.get("ip") or "—"))

            self.slug_to_row[slug] = row; row += 1
        self.tbl.setSortingEnabled(True)
        self.lbl.setText(f"📊 Показано: {row} из {len(self.db)}")

    def _start_verification(self, mode: str):
        if self.worker and self.worker.isRunning(): return
        self.stop_flag.clear(); self.pending_updates.clear()

        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        if rows: candidates = [self.tbl.item(r, 1).text() for r in rows if self.tbl.item(r, 1)]
        else: candidates = list(self.slug_to_row.keys())

        if not candidates: self.lbl.setText("📭 Нет кандидатов"); return

        # Блокируем все контролы кроме Стоп
        for b in self.top_ctrl_buttons + self.bottom_ctrl_buttons: b.setEnabled(False)
        self.btn_stop.setEnabled(True); self.lbl.setText("⏳ Запуск...")

        self.worker = VerificationWorker(dict(self.db), candidates, mode, self.stop_flag, self.chk_overwrite.isChecked())
        self.worker.proxy_updated.connect(self._on_proxy_updated)
        self.worker.progress.connect(lambda m,c,t: self.lbl.setText(f"{m} ({c}/{t})"))
        self.worker.finished.connect(self._verification_done)
        self.worker.error.connect(lambda e: self.lbl.setText(e))
        self.worker.start()

    def _on_proxy_updated(self, slug: str, patch: dict):
        if slug in self.db: self.db[slug].update(patch)
        self.pending_updates.append((slug, patch))
        if len(self.pending_updates) > 50: self._flush_db()

        if slug in self.slug_to_row:
            row = self.slug_to_row[slug]
            if "status" in patch:
                st = patch["status"]; s_item = SortableItem(st)
                if st == "alive": s_item.setForeground(QBrush(QColor("#27ae60")))
                elif st == "dead": s_item.setForeground(QBrush(QColor("#c0392b")))
                elif st == "checking": s_item.setForeground(QBrush(QColor("#2980b9")))
                self.tbl.setItem(row, 0, s_item)
            if "type" in patch: self.tbl.setItem(row, 2, SortableItem(patch["type"]))
            if "provider" in patch: self.tbl.setItem(row, 10, SortableItem(patch["provider"]))
            if "geo" in patch:
                g = patch["geo"]
                self.tbl.setItem(row, 3, SortableItem(g.get("country", "—")))
                self.tbl.setItem(row, 4, SortableItem(g.get("city", "—")))
                self.tbl.setItem(row, 5, SortableItem(g.get("region", "—")))
                self.tbl.setItem(row, 6, SortableItem(g.get("org", "—")))
                asn = g.get("asn")
                self.tbl.setItem(row, 7, SortableItem(f"AS{asn}" if asn else "—", asn if isinstance(asn, int) else 0))
            if "latency" in patch:
                v = patch["latency"]; p_item = SortableItem(str(v) if v is not None else "—", v if v is not None else 0)
                if v is not None: self._color_ping(p_item, v)
                self.tbl.setItem(row, 8, p_item)
            if "latency_avg" in patch:
                v = patch["latency_avg"]; a_item = SortableItem(str(v), v); self._color_ping(a_item, v); self.tbl.setItem(row, 9, a_item)
            if any(k in patch for k in ("udp", "xudp", "tfo")):
                d = self.db.get(slug, {})
                opts = " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—"
                self.tbl.setItem(row, 11, SortableItem(opts))
            if "port" in patch: self.tbl.setItem(row, 12, SortableItem(str(patch["port"]), patch["port"]))
            if "ip" in patch: self.tbl.setItem(row, 13, SortableItem(patch["ip"]))

    def _flush_db(self):
        if not self.pending_updates: return
        batch = {slug: patch for slug, patch in self.pending_updates}
        self.pending_updates.clear()
        try: batch_update_proxy(batch)
        except Exception as e: self.lbl.setText(f"⚠️ Ошибка записи БД: {e}")

    def _stop_verification(self):
        self.stop_flag.set(); self.btn_stop.setEnabled(False); self.lbl.setText("⏹️ Остановка...")

    def _verification_done(self, stats):
        self._flush_db()
        for b in self.top_ctrl_buttons + self.bottom_ctrl_buttons: b.setEnabled(True)
        self.btn_stop.setEnabled(False)
        msg = f"✅ Завершено: {stats['checked']} пинг, {stats['alive']} alive, {stats['geo_ok']} GEO, {stats['typed']} тип, ⚠️ {stats['errors']}"
        self.lbl.setText(msg); self._refresh()

    def _color_ping(self, item, val):
        try:
            v = float(val)
            if v < 100: item.setForeground(QBrush(QColor("#27ae60")))
            elif v < 250: item.setForeground(QBrush(QColor("#f39c12")))
            else: item.setForeground(QBrush(QColor("#c0392b")))
        except: pass

    def _export(self):
        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        if not rows: QMessageBox.warning(self, "Экспорт", "Выделите строки."); return
        valid_nodes = []
        for r in rows:
            slug_item = self.tbl.item(r, 1)
            if not slug_item: continue
            slug = slug_item.text()
            proxy = self.db.get(slug)
            if not proxy: continue
            p_type = proxy.get("type")
            if p_type in VALID_MIHOMO_TYPES: valid_nodes.append((slug, proxy))
        if not valid_nodes:
            QMessageBox.warning(self, "Экспорт", "Нет прокси с валидным типом для экспорта.")
            return
        yaml_proxies = []
        for slug, p in valid_nodes:
            obj = {"name": slug, "type": p.get("type","unknown")}
            if p.get("ip"): obj["server"] = p["ip"]
            if p.get("port"): obj["port"] = p["port"]
            for k in ["uuid","password","cipher","network","tls","udp","alterId"]:
                if p.get(k) is not None: obj[k] = p[k]
            yaml_proxies.append(obj)
        try:
            FILE_EXPORT.write_text(yaml.dump({"proxies": yaml_proxies}, allow_unicode=True, sort_keys=False), encoding="utf-8")
            self.lbl.setText(f"💾 Экспортировано {len(valid_nodes)} валидных прокси")
            QMessageBox.information(self, "Готово", f"✅ {len(valid_nodes)} → ./generated/{FILE_EXPORT.name}")
        except Exception as e: QMessageBox.critical(self, "Ошибка", str(e))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxySelectorWidget(); w.resize(1250, 600)
    w.setWindowTitle("Proxy Selector v0.7.0 (Refactored UI)"); w.show()
    sys.exit(app.exec())
