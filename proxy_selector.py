#!/usr/bin/env python3
"""proxy_selector.py v0.9.3 | Fixed Date (14) integration + Safe slicing + Full filter logic"""
import sys, json, re, requests, threading, yaml, time, socket
from pathlib import Path
from typing import Dict, List, Optional, Union, Tuple, Set
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QTableWidget, QTableWidgetItem, QLabel, QHeaderView,
                             QAbstractItemView, QPushButton, QSizePolicy,
                             QFileDialog, QMessageBox, QCheckBox)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QColor, QBrush, QPalette

try:
    from core.db_proxy import load_master_db, update_proxy, batch_update_proxy, reset_cache
    from core.gui_utils import ColumnFilterDialog
except ImportError:
    def load_master_db(): return {}
    def update_proxy(name, patch): pass
    def batch_update_proxy(u): pass
    def reset_cache(): pass
    class ColumnFilterDialog:
        def __init__(self, *a, **k): self.reset_requested = False
        def exec(self): return 0
        def get_selected(self): return set()

from core.proxy_utils import APIClient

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

class VerificationWorker(QThread):
    proxy_updated = pyqtSignal(str, dict)
    progress = pyqtSignal(str, int, int)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, db_snapshot: Dict, candidates: List[str], mode: str, stop_flag: threading.Event, overwrite: bool):
        super().__init__()
        self.db, self.candidates, self.mode, self.stop_flag, self.overwrite = db_snapshot, candidates, mode, stop_flag, overwrite
        self.stats = {"checked": 0, "alive": 0, "dead": 0, "geo_ok": 0, "geo_fail": 0, "errors": 0, "typed": 0, "pinged": 0}
        self.stats_lock = threading.Lock()
        self.empty_vals = {None, "", "-", "unknown", "pending"}

    def _safe_patch(self, slug: str, patch: dict) -> Optional[dict]:
        if self.overwrite: return patch
        meta = self.db.get(slug, {}); filtered = {}
        for k, v in patch.items():
            if k == "created_at": continue
            old = meta.get(k)
            if old in self.empty_vals: filtered[k] = v
            elif k == "geo":
                if not (old or {}).get("country"): filtered[k] = v
            elif k in ("port", "latency", "latency_avg", "latency_min", "latency_max", "ping_samples"):
                if old is None: filtered[k] = v
        return filtered if filtered else None

    def run(self):
        total = len(self.candidates)
        if total == 0: self.progress.emit("📭 Нет кандидатов", 0, 0); self.finished.emit(self.stats); return
        if self.mode == "geo": self._run_geo_batch(); return
        if self.mode == "fill_type": self._run_fill_type(); return
        if self.mode == "ping": self._run_ping_only(); return
        self._run_standard_verification()

    def _run_standard_verification(self):
        total = len(self.candidates)
        self.progress.emit(f"📦 Проверка статуса (TCP): {total} нод...", 0, total)

        def verify_proxy(slug: str) -> Optional[tuple]:
            if self.stop_flag.is_set(): return None
            meta = self.db.get(slug, {})
            ip, port = meta.get("ip"), meta.get("port")
            if not ip or not port: return None

            # Обновляем время последней проверки
            patch = {"last_check": datetime.now().isoformat()}

            # ✅ ТОЛЬКО БЫСТРАЯ TCP ПРОВЕРКА (без GEO и HTTP-пинга)
            if APIClient.check_tcp_alive(ip, port, timeout=1.5):
                patch["status"] = "alive"
                patch["network"] = "tcp"
                with self.stats_lock: self.stats["alive"] += 1
            else:
                patch["status"] = "dead"
                patch["latency"] = None  # Сбрасываем пинг, если нода умерла
                with self.stats_lock: self.stats["dead"] += 1

            safe_p = self._safe_patch(slug, patch)
            return (slug, safe_p) if safe_p else None

        # ✅ Увеличили max_workers до 32, так как запросы стали очень лёгкими и быстрыми
        with ThreadPoolExecutor(max_workers=32) as ex:
            futs = {ex.submit(verify_proxy, s): s for s in self.candidates}
            for i, f in enumerate(as_completed(futs), 1):
                if self.stop_flag.is_set(): break
                try:
                    res = f.result()
                    if res: self.proxy_updated.emit(*res)
                except Exception as e:
                    with self.stats_lock: self.stats["errors"] += 1
                    self.error.emit(f"⚠️ Поток: {str(e)[:40]}")
                self.progress.emit(f"⏳ Проверка статуса...", i, total)
        self.finished.emit(self.stats)

    def _run_fill_type(self):
        total = len(self.candidates); self.progress.emit(f"🔧 Детекция типа: {total}...", 0, total)
        def detect_type(slug: str):
            if self.stop_flag.is_set(): return
            meta = self.db.get(slug, {}); ip, port = meta.get("ip"), meta.get("port")
            if not ip or not port: return
            tp = None; s = None
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(2.5); s.connect((ip, int(port)))
                s.send(b'\x05\x01\x00'); r = s.recv(2)
                if r and len(r)==2 and r[0]==0x05: tp = 'socks5'
                if not tp:
                    s.send(b'GET http://www.gstatic.com/generate_204 HTTP/1.1\r\nHost: gstatic.com\r\n\r\n')
                    r = s.recv(16)
                    if r and b'HTTP/' in r: tp = 'http'
            except: pass
            finally:
                if s: s.close()

            current_type = meta.get("type")
            final_type = tp or (current_type if current_type not in ("-", "unknown", "") else None)
            patch = {"type": final_type}
            safe_p = self._safe_patch(slug, patch)
            if safe_p: self.proxy_updated.emit(slug, safe_p)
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
        total = len(self.candidates); self.progress.emit(f"⚡ Пере-пинг: {total}...", 0, total)
        def ping(slug: str):
            if self.stop_flag.is_set(): return
            meta = self.db.get(slug, {}); ip, port = meta.get("ip"), meta.get("port")
            if not ip or not port: return
            try:
                start = time.time()
                requests.get("http://gstatic.com/generate_204", proxies={"http": f"http://{ip}:{port}"}, timeout=2)
                latency = int((time.time() - start) * 1000)
                avg = meta.get("latency_avg", latency); n = meta.get("ping_samples", 0)
                new_avg = (avg * n + latency) / (n + 1)
                if n >= 50: n = 0; avg = latency
                else: n += 1
                patch = {
                    "latency": latency,
                    "latency_avg": round(new_avg, 1),
                    "latency_min": min(meta.get("latency_min", 9999), latency),
                    "latency_max": max(meta.get("latency_max", 0), latency),
                    "ping_samples": n
                }
                safe_p = self._safe_patch(slug, patch)
                if safe_p: self.proxy_updated.emit(slug, safe_p); self.stats["pinged"] += 1
            except Exception:
                patch = {"latency": None}
                safe_p = self._safe_patch(slug, patch)
                if safe_p: self.proxy_updated.emit(slug, safe_p)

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

        ips = list(ip_to_slugs.keys()); total = len(ips)
        if total == 0: self.progress.emit("📭 Нет пропущенных GEO", 0, 0); self.finished.emit(self.stats); return

        self.progress.emit(f"🌍 GEO Batch: {total} IP...", 0, total)
        processed = 0; batch_size = 45
        for i in range(0, len(ips), batch_size):
            if self.stop_flag.is_set(): break
            chunk = ips[i:i+batch_size]
            try:
                r = requests.post("http://ip-api.com/batch", json=chunk, timeout=10, proxies={"http": None, "https": None})
                r.raise_for_status(); results = r.json()
                for idx, ip in enumerate(chunk):
                    res = results[idx]; patch = {}
                    if res.get("status") == "success":
                        asn_raw = str(res.get("as", "")).split(" ")[0]
                        asn_clean = re.sub(r'^[Aa][Ss]', '', asn_raw).strip()
                        asn_val = int(asn_clean) if asn_clean.isdigit() else None

                        patch["geo"] = {
                            "country": res["country"], "city": res["city"], "code": res["countryCode"],
                            "region": res.get("regionName"), "org": res.get("org"), "asn": asn_val
                        }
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
    inspect_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.db: Dict = {}; self.slug_to_row: Dict[str, int] = {}; self.pending_updates: List = []
        self.column_filters: Dict[int, Union[Set[str], List[Tuple[float, float]]]] = {}
        self.stop_flag = threading.Event()
        self.worker = None; self._init_ui(); self._refresh()
        self._save_timer = QTimer(self); self._save_timer.timeout.connect(self._flush_db); self._save_timer.start(2000)

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10,10,10,10); lay.setSpacing(8)
        top_btns = QHBoxLayout()
        # ✅ ПЕРЕИМЕНОВАНИЕ И НОВЫЙ TOOLTIP
        self.btn_refresh = QPushButton("🔄 Сброс / Обновить")
        self.btn_refresh.setToolTip("Сбросить все активные фильтры и перезагрузить данные из БД")
        self.btn_select_all = QPushButton("⭐ Все")
        self.btn_clear_sel = QPushButton("🗑️ Снять")
        self.btn_export = QPushButton("💾 Экспорт YAML")
        self.top_ctrl_buttons = [self.btn_refresh, self.btn_select_all, self.btn_clear_sel, self.btn_export]
        for b in self.top_ctrl_buttons: b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); top_btns.addWidget(b)
        lay.addLayout(top_btns)

        self.tbl = QTableWidget()
        cols = ["Статус", "Имя/Slug", "Тип", "Страна", "Город", "Регион", "Организация", "ASN", "Пинг", "Среднее", "Источник", "Опции", "Порт", "IPv4", "📅 Дата"]
        self.tbl.setColumnCount(len(cols)); self.tbl.setHorizontalHeaderLabels(cols)
        widths = [80, 150, 65, 80, 90, 90, 100, 70, 60, 70, 110, 85, 55, 110, 110]
        for i, w in enumerate(widths): self.tbl.setColumnWidth(i, w)

        self.tbl.setSortingEnabled(True); self.tbl.setAlternatingRowColors(True)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.horizontalHeader().customContextMenuRequested.connect(self._on_header_context_menu)
        self.tbl.cellDoubleClicked.connect(lambda r, c: self._on_double_click(r))
        lay.addWidget(self.tbl)

        bot_btns = QHBoxLayout()
        self.btn_verify = QPushButton("🟢 Проверить статус")
        # ✅ ПЕРЕМЕЩЕНИЕ: "Проверить Тип" теперь вторая слева
        self.btn_fill_type = QPushButton("🔧 Проверить Тип")
        self.btn_geo = QPushButton("🌍 Проверить ГЕО")
        self.btn_ping = QPushButton("⚡ Проверить Пинг")
        self.btn_stop = QPushButton("🛑 Стоп"); self.btn_stop.setEnabled(False)

        # ✅ НОВЫЙ ПОРЯДОК КНОПОК
        self.bottom_ctrl_buttons = [self.btn_verify, self.btn_fill_type, self.btn_geo, self.btn_ping]
        for b in self.bottom_ctrl_buttons + [self.btn_stop]: b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); bot_btns.addWidget(b)
        lay.addLayout(bot_btns)

        status_lay = QHBoxLayout()
        self.lbl = QLabel("🟡 Ожидание данных..."); self.chk_overwrite = QCheckBox("Перезапись")
        self.chk_overwrite.setToolTip("Снят: запись только в пустые поля. Отмечен: полная перезапись.")
        status_lay.addWidget(self.lbl, stretch=1); status_lay.addWidget(self.chk_overwrite); lay.addLayout(status_lay)

        self.btn_refresh.clicked.connect(self._refresh)
        self.btn_select_all.clicked.connect(self.tbl.selectAll)
        self.btn_clear_sel.clicked.connect(self.tbl.clearSelection)
        self.btn_export.clicked.connect(self._export)
        self.btn_verify.clicked.connect(lambda: self._start_verification("verify"))
        self.btn_fill_type.clicked.connect(lambda: self._start_verification("fill_type"))
        self.btn_geo.clicked.connect(lambda: self._start_verification("geo"))
        self.btn_ping.clicked.connect(lambda: self._start_verification("ping"))
        self.btn_stop.clicked.connect(self._stop_verification)

    def _on_header_context_menu(self, pos):
        col = self.tbl.horizontalHeader().logicalIndexAt(pos)
        # ✅ ИСПРАВЛЕНИЕ 1: Добавлен индекс 14 (Дата)
        if col == -1 or col not in (0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14): return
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
                opts = " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—"
                values.add(opts)
            elif col_idx == 12: values.add(d.get("port") or "—")
            elif col_idx == 13: values.add(d.get("ip") or "—")
            elif col_idx == 14:
                created = d.get("created_at")
                values.add((created or "—")[:10])

        # ✅ ИСПРАВЛЕНИЕ: Если таблица пуста, НО на эту колонку уже наложен фильтр,
        # мы подставляем фейковое значение, чтобы диалог открылся и пользователь мог нажать "Сброс".
        if not values:
            if col_idx in self.column_filters:
                values = {"—"}
            else:
                return # Если таблица пуста и фильтра нет, открывать нечего

        names = {0: "Статус", 2: "Тип", 3: "Страна", 4: "Город", 5: "Регион", 6: "Организация",
                 7: "ASN", 8: "Пинг", 9: "Среднее", 10: "Источник", 11: "Опции", 12: "Порт", 13: "IPv4", 14: "Дата"}

        range_config = {
            7: {"is_numeric": True, "ranges": 20}, 8: {"is_numeric": True, "ranges": 20},
            9: {"is_numeric": True, "ranges": 20}, 12: {"is_numeric": True, "ranges": 20}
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
        self.column_filters.clear()  # ✅ Явный сброс всех фильтров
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
        for slug, d in self.db.items():
            geo = d.get("geo", {})
            skip_col = False

            # ✅ ИСПРАВЛЕНИЕ 4: Добавлен индекс 14 с безопасным срезом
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
                11: " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—",
                12: d.get("port"),
                13: d.get("ip") or "—",
                14: (d.get("created_at") or "—")[:10]
            }

            for c_idx, filter_val in self.column_filters.items():
                row_val = col_map.get(c_idx)

                has_numeric_ranges = any(isinstance(x, tuple) for x in filter_val)
                allow_none = "—" in filter_val

                str_val_check = str(row_val).strip().lower()
                is_empty = row_val is None or str_val_check in ("", "-", "—", "none", "null")

                if is_empty:
                    if not allow_none:
                        skip_col = True
                        break
                    else:
                        continue

                if has_numeric_ranges:
                    try:
                        num_val = float(row_val)
                        numeric_ranges = [x for x in filter_val if isinstance(x, tuple)]
                        if not any(min_v <= num_val <= max_v for min_v, max_v in numeric_ranges):
                            skip_col = True
                            break
                    except (ValueError, TypeError):
                        skip_col = True
                        break
                else:
                    display_val = f"AS{row_val}" if c_idx == 7 and row_val is not None else str(row_val)
                    if display_val not in filter_val:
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

            opts = " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—"
            self.tbl.setItem(row, 11, SortableItem(opts))

            self.tbl.setItem(row, 12, SortableItem(str(d.get("port") or "—"), d.get("port") or 0))
            self.tbl.setItem(row, 13, SortableItem(d.get("ip") or "—"))
            # ✅ Безопасная отрисовка даты
            self.tbl.setItem(row, 14, SortableItem((d.get("created_at") or "—")[:10]))

            self.slug_to_row[slug] = row
            row += 1

        self.tbl.setSortingEnabled(True)
        self.lbl.setText(f"📊 Показано: {row} из {len(self.db)}")
        self._update_header_highlights()

    def _start_verification(self, mode: str):
        if self.worker and self.worker.isRunning(): return
        self.stop_flag.clear(); self.pending_updates.clear()
        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        candidates = [self.tbl.item(r, 1).text() for r in rows if self.tbl.item(r, 1)] if rows else list(self.slug_to_row.keys())
        if not candidates: self.lbl.setText("📭 Нет кандидатов"); return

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
                s_item.setForeground(QBrush(QColor({"alive":"#27ae60","dead":"#c0392b","checking":"#2980b9"}.get(st, "#000"))))
                self.tbl.setItem(row, 0, s_item)
            if "type" in patch: self.tbl.setItem(row, 2, SortableItem(patch["type"]))
            if "geo" in patch:
                g = patch["geo"]; self.tbl.setItem(row, 3, SortableItem(g.get("country","—"))); self.tbl.setItem(row, 4, SortableItem(g.get("city","—")))
                self.tbl.setItem(row, 5, SortableItem(g.get("region","—"))); self.tbl.setItem(row, 6, SortableItem(g.get("org","—")))
                asn = g.get("asn"); self.tbl.setItem(row, 7, SortableItem(f"AS{asn}" if asn else "—", asn if isinstance(asn, (int, float)) else 0))
            if "latency" in patch:
                v = patch["latency"]
                sort_key = float('inf') if v is None else float(v)
                p_item = SortableItem(str(v) if v is not None else "—", sort_key)
                if v is not None: self._color_ping(p_item, v)
                self.tbl.setItem(row, 8, p_item)
            if "latency_avg" in patch:
                v = patch["latency_avg"]
                sort_key = float('inf') if v is None else float(v)
                a_item = SortableItem(str(v) if v is not None else "—", sort_key)
                if v is not None: self._color_ping(a_item, v)
                self.tbl.setItem(row, 9, a_item)
            if any(k in patch for k in ("udp", "xudp", "tfo")):
                d = self.db.get(slug, {})
                opts = " ".join(filter(None, ["🌊UDP" if d.get("udp") else "", "🌀XUDP" if d.get("xudp") else "", "🔥TFO" if d.get("tfo") else ""])) or "—"
                self.tbl.setItem(row, 11, SortableItem(opts))
            if "port" in patch: self.tbl.setItem(row, 12, SortableItem(str(patch["port"]), patch["port"]))
            if "ip" in patch: self.tbl.setItem(row, 13, SortableItem(patch["ip"]))
            if "created_at" in patch:
                self.tbl.setItem(row, 14, SortableItem((patch["created_at"] or "—")[:10]))

    def _flush_db(self):
        if not self.pending_updates: return
        try: batch_update_proxy({s: p for s, p in self.pending_updates})
        except Exception as e: self.lbl.setText(f"⚠️ Ошибка записи БД: {e}")
        self.pending_updates.clear()

    def _stop_verification(self): self.stop_flag.set(); self.btn_stop.setEnabled(False); self.lbl.setText("⏹️ Остановка...")

    def _verification_done(self, stats):
        self._flush_db()
        for b in self.top_ctrl_buttons + self.bottom_ctrl_buttons: b.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.lbl.setText(f"✅ Завершено: {stats['checked']} пинг, {stats['alive']} alive, {stats['geo_ok']} GEO, {stats['typed']} тип, ⚠️ {stats['errors']}")
        self._apply_filters()

    def _color_ping(self, item, val):
        try:
            v = float(val)
            color = "#27ae60" if v<100 else "#f39c12" if v<250 else "#c0392b"
            item.setForeground(QBrush(QColor(color)))
        except: pass

    def _on_double_click(self, row: int):
        item = self.tbl.item(row, 1)
        if item: self.inspect_requested.emit(item.text())

    def _export(self):
        rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
        if not rows: return QMessageBox.warning(self, "Экспорт", "Выделите строки.")

        valid_nodes = []
        for r in rows:
            slug_item = self.tbl.item(r, 1)
            if not slug_item: continue
            slug = slug_item.text(); proxy = self.db.get(slug)
            if proxy and proxy.get("type") in VALID_MIHOMO_TYPES: valid_nodes.append((slug, proxy))

        if not valid_nodes: return QMessageBox.warning(self, "Экспорт", "Нет прокси с валидным типом.")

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
            QMessageBox.information(self, "Готово", f"✅ {len(valid_nodes)} → ./generated/{FILE_EXPORT.name}")
        except Exception as e: QMessageBox.critical(self, "Ошибка", str(e))
