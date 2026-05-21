#!/usr/bin/env python3
"""
proxy_selector.py v0.3.0 (Smart Verification + Batch GEO + Averaged Ping)
✅ _refresh() вызывает reset_cache() → данные подтягиваются без перезапуска
✅ 3 режима: 📞 Новые, 🔁 Выбранные, 🌍 ГЕО (только пропуски)
✅ GEO батчится через ip-api.com/batch с pacing (защита от 429)
✅ Пинг усредняется (latency_avg, min, max, samples)
✅ Умный flush: каждые 2с ИЛИ при накоплении >50 патчей
✅ Воркер защищён try/except, статистика потокобезопасна
"""
import sys, json, socket, re, requests, threading, yaml, time
from pathlib import Path
from typing import Dict, List, Optional, Set
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QTableWidget, QTableWidgetItem, QLabel, QHeaderView,
                             QAbstractItemView, QPushButton, QComboBox, QSpinBox,
                             QLineEdit, QFileDialog, QMessageBox)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QColor, QBrush

try:
    from core.db_proxy import load_master_db, update_proxy, batch_update_proxy, reset_cache
except ImportError:
    print("⚠️ core/db_proxy.py не найден. Использую локальные заглушки.")
    def load_master_db() -> Dict: return {}
    def update_proxy(name: str, patch: Dict): pass
    def batch_update_proxy(u: dict): pass
    def reset_cache(): pass

BASE_DIR = Path(__file__).resolve().parent
DIR_GEN = BASE_DIR / "generated"
DIR_GEN.mkdir(parents=True, exist_ok=True)
FILE_EXPORT = DIR_GEN / "custom-preset.yaml"
IP_PORT_RE = re.compile(r'(\d{1,3}(?:\.\d{1,3}){3})[:\s]+(\d{2,5})')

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

    def __init__(self, db_snapshot: Dict, candidates: List[str], mode: str, stop_flag: threading.Event):
        super().__init__()
        self.db = db_snapshot
        self.candidates = candidates
        self.mode = mode  # "new", "selected", "geo"
        self.stop_flag = stop_flag
        self.stats = {"checked": 0, "alive": 0, "dead": 0, "geo_ok": 0, "geo_fail": 0, "errors": 0}
        self.stats_lock = threading.Lock()

    def run(self):
        total = len(self.candidates)
        if total == 0:
            self.progress.emit("📭 Нет кандидатов", 0, 0)
            self.finished.emit(self.stats)
            return

        # 🌍 Фаза 1: GEO Batch (если режим geo или проверка новых/выбранных без GEO)
        if self.mode == "geo":
            self._run_geo_batch()
            self.finished.emit(self.stats)
            return

        self.progress.emit(f"📦 Начинаю проверку {total} нод...", 0, total)

        def verify_proxy(slug: str) -> Optional[Dict]:
            if self.stop_flag.is_set(): return None
            meta = self.db.get(slug, {})
            ip, port = meta.get("ip"), meta.get("port")
            patch = {"status": "checking", "last_check": datetime.now().isoformat()}
            if not ip or not port: return None

            # TCP
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(1.5)
                s.connect_ex((ip, int(port)))
                s.close()
                patch["status"] = "alive"
                patch["network"] = "tcp"
                with self.stats_lock: self.stats["alive"] += 1
            except Exception:
                patch["status"] = "dead"
                patch["latency"] = None
                with self.stats_lock: self.stats["dead"] += 1
                return slug, patch

            # GEO (если пропущено и не отдельный режим)
            if not meta.get("geo", {}).get("country") and self.mode != "skip_geo":
                try:
                    r = requests.get(f"http://ip-api.com/json/{ip}", timeout=3)
                    if r.status_code == 200 and r.json().get("status") == "success":
                        g = r.json()
                        patch["geo"] = {"country": g["country"], "city": g["city"], "code": g["countryCode"]}
                        with self.stats_lock: self.stats["geo_ok"] += 1
                    else:
                        with self.stats_lock: self.stats["geo_fail"] += 1
                except:
                    with self.stats_lock: self.stats["geo_fail"] += 1

            # Ping + Averaging
            try:
                start = time.time()
                requests.get("http://gstatic.com/generate_204", proxies={"http": f"http://{ip}:{port}"}, timeout=2)
                latency = int((time.time() - start) * 1000)

                avg = meta.get("latency_avg", latency)
                n = meta.get("ping_samples", 0)
                new_avg = (avg * n + latency) / (n + 1)
                if n >= 50: n = 0; avg = latency  # сброс скользящего окна
                else: n += 1

                patch.update({
                    "latency": latency,
                    "latency_avg": round(new_avg, 1),
                    "latency_min": min(meta.get("latency_min", 9999), latency),
                    "latency_max": max(meta.get("latency_max", 0), latency),
                    "ping_samples": n
                })
                with self.stats_lock: self.stats["checked"] += 1
            except Exception:
                patch["latency"] = 9999

            return slug, patch

        # Пул потоков
        with ThreadPoolExecutor(max_workers=16) as ex:
            futs = {ex.submit(verify_proxy, s): s for s in self.candidates}
            for i, f in enumerate(as_completed(futs), 1):
                if self.stop_flag.is_set(): break
                try:
                    res = f.result()
                    if res:
                        slug, patch = res
                        self.proxy_updated.emit(slug, patch)
                except Exception as e:
                    with self.stats_lock: self.stats["errors"] += 1
                    self.error.emit(f"⚠️ Поток: {str(e)[:40]}")
                self.progress.emit(f"⏳ Проверка...", i, total)

        self.finished.emit(self.stats)

    def _run_geo_batch(self):
        """Batch GEO через ip-api.com/batch с pacing."""
        ip_to_slugs: Dict[str, List[str]] = {}
        for s in self.candidates:
            ip = self.db.get(s, {}).get("ip")
            if ip and ":" not in ip:  # IPv4 only
                ip_to_slugs.setdefault(ip, []).append(s)

        ips = list(ip_to_slugs.keys())
        total = len(ips)
        if total == 0:
            self.progress.emit("📭 Нет пропущенных GEO", 0, 0)
            self.finished.emit(self.stats)
            return

        self.progress.emit(f"🌍 GEO Batch: {total} IP...", 0, total)
        processed = 0
        batch_size = 45  # Лимит ip-api

        for i in range(0, len(ips), batch_size):
            if self.stop_flag.is_set(): break
            chunk = ips[i:i+batch_size]
            try:
                r = requests.post("http://ip-api.com/batch", json=chunk, timeout=10)
                r.raise_for_status()
                results = r.json()
                for idx, ip in enumerate(chunk):
                    res = results[idx]
                    patch = {}
                    if res.get("status") == "success":
                        patch["geo"] = {"country": res["country"], "city": res["city"], "code": res["countryCode"]}
                        for slug in ip_to_slugs.get(ip, []):
                            self.proxy_updated.emit(slug, patch)
                            with self.stats_lock: self.stats["geo_ok"] += 1
                    else:
                        with self.stats_lock: self.stats["geo_fail"] += 1
            except Exception as e:
                self.error.emit(f"⚠️ GEO batch: {str(e)[:30]}")
                with self.stats_lock: self.stats["geo_fail"] += len(chunk)

            processed += len(chunk)
            self.progress.emit(f"🌍 GEO {processed}/{total}", processed, total)
            if i + batch_size < len(ips): time.sleep(1.4)  # Pacing

class ProxySelectorWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.db: Dict = {}
        self.slug_to_row: Dict[str, int] = {}
        self.pending_updates: List = []
        self.stop_flag = threading.Event()
        self.worker = None
        self._init_ui()
        self._refresh()

        self._save_timer = QTimer(self)
        self._save_timer.timeout.connect(self._flush_db)
        self._save_timer.start(2000)

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10,10,10,10); lay.setSpacing(8)
        flt = QHBoxLayout()
        self.cmb_country = QComboBox(); self.cmb_type = QComboBox(); self.cmb_status = QComboBox()
        self.spn_min = QSpinBox(); self.spn_min.setRange(0,9999); self.spn_min.setSuffix(" мс")
        self.spn_max = QSpinBox(); self.spn_max.setRange(0,9999); self.spn_max.setValue(9999); self.spn_max.setSuffix(" мс")
        self.inp_search = QLineEdit(); self.inp_search.setPlaceholderText("🔍 Поиск...")
        flt.addWidget(QLabel("Страна:")); flt.addWidget(self.cmb_country)
        flt.addWidget(QLabel("Тип:")); flt.addWidget(self.cmb_type)
        flt.addWidget(QLabel("Пинг:")); flt.addWidget(self.spn_min); flt.addWidget(self.spn_max)
        flt.addWidget(QLabel("Статус:")); flt.addWidget(self.cmb_status)
        flt.addWidget(self.inp_search, stretch=1)
        lay.addLayout(flt)

        self.tbl = QTableWidget()
        cols = ["Имя/Slug", "IP", "Порт", "Тип", "Провайдер", "Страна", "Пинг", "Статус", "Среднее"]
        self.tbl.setColumnCount(len(cols)); self.tbl.setHorizontalHeaderLabels(cols)
        widths = [160, 110, 55, 65, 110, 80, 60, 75, 70]
        for i, w in enumerate(widths): self.tbl.setColumnWidth(i, w)
        self.tbl.setSortingEnabled(True); self.tbl.setAlternatingRowColors(True)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        lay.addWidget(self.tbl)

        btns = QHBoxLayout()
        self.btn_refresh = QPushButton("🔄 Обновить")
        self.btn_verify_new = QPushButton("📞 Проверить новые")
        self.btn_verify_sel = QPushButton("🔁 Перепроверить")
        self.btn_geo = QPushButton("🌍 Заполнить ГЕО")
        self.btn_stop = QPushButton("🛑 Стоп"); self.btn_stop.setEnabled(False)
        self.btn_select_all = QPushButton("⭐ Все")
        self.btn_export = QPushButton("📦 Экспорт YAML")
        self.btn_clear_sel = QPushButton("🗑️ Снять")
        for b in [self.btn_refresh, self.btn_verify_new, self.btn_verify_sel, self.btn_geo,
                  self.btn_stop, self.btn_select_all, self.btn_export, self.btn_clear_sel]:
            btns.addWidget(b)
        lay.addLayout(btns)

        self.lbl = QLabel("🟡 Ожидание данных...")
        lay.addWidget(self.lbl)

        self.btn_refresh.clicked.connect(self._refresh)
        self.btn_verify_new.clicked.connect(lambda: self._start_verification("new"))
        self.btn_verify_sel.clicked.connect(lambda: self._start_verification("selected"))
        self.btn_geo.clicked.connect(lambda: self._start_verification("geo"))
        self.btn_stop.clicked.connect(self._stop_verification)
        self.btn_select_all.clicked.connect(self.tbl.selectAll)
        self.btn_clear_sel.clicked.connect(self.tbl.clearSelection)
        self.btn_export.clicked.connect(self._export)

        for w in [self.inp_search, self.cmb_country, self.cmb_type, self.cmb_status]:
            sig = getattr(w, 'textChanged', None) or getattr(w, 'currentTextChanged', None)
            if sig: sig.connect(self._apply_filters)
        self.spn_min.valueChanged.connect(self._apply_filters)
        self.spn_max.valueChanged.connect(self._apply_filters)

    def _refresh(self):
        reset_cache()  # 🔑 Сброс кэша перед чтением
        self.db = load_master_db()
        self.slug_to_row.clear()
        self._populate_filters()
        self._apply_filters()

    def _populate_filters(self):
        for cmb in [self.cmb_country, self.cmb_type, self.cmb_status]: cmb.blockSignals(True)
        self.cmb_country.clear(); self.cmb_country.addItems(["Все"] + sorted({d.get("geo",{}).get("country","—") for d in self.db.values()}))
        self.cmb_type.clear(); self.cmb_type.addItems(["Все"] + sorted({d.get("type","—") for d in self.db.values()}))
        self.cmb_status.clear(); self.cmb_status.addItems(["Все"] + sorted({d.get("status","unknown") for d in self.db.values()}))
        for cmb in [self.cmb_country, self.cmb_type, self.cmb_status]: cmb.setCurrentText("Все"); cmb.blockSignals(False)

    def _apply_filters(self):
        self.tbl.setSortingEnabled(False); self.tbl.setRowCount(0); self.slug_to_row.clear()
        c = self.cmb_country.currentText(); t = self.cmb_type.currentText()
        s = self.cmb_status.currentText(); mn = self.spn_min.value(); mx = self.spn_max.value()
        q = self.inp_search.text().lower()
        row = 0
        for slug, d in self.db.items():
            geo = d.get("geo", {})
            if c != "Все" and geo.get("country","—") != c: continue
            if t != "Все" and d.get("type","—") != t: continue
            if s != "Все" and d.get("status","unknown") != s: continue
            lat = d.get("latency")
            if lat is not None and (lat < mn or lat > mx): continue
            if q and q not in slug.lower() and q not in str(d.get("ip","")).lower(): continue

            self.tbl.insertRow(row)
            self.tbl.setItem(row, 0, SortableItem(slug))
            self.tbl.setItem(row, 1, SortableItem(d.get("ip") or "—"))
            self.tbl.setItem(row, 2, SortableItem(str(d.get("port") or "—"), d.get("port") or 0))
            self.tbl.setItem(row, 3, SortableItem(d.get("type") or "—"))
            self.tbl.setItem(row, 4, SortableItem(d.get("provider") or "—"))
            self.tbl.setItem(row, 5, SortableItem(geo.get("country","—")))

            ping_str = f"{lat}" if lat is not None else "—"
            p_item = SortableItem(ping_str, lat if lat is not None else 0)
            if lat is not None: self._color_ping(p_item, lat)
            self.tbl.setItem(row, 6, p_item)

            st = d.get("status","unknown")
            s_item = SortableItem(st)
            if st == "alive": s_item.setForeground(QBrush(QColor("#27ae60")))
            elif st in ("dead","fail"): s_item.setForeground(QBrush(QColor("#c0392b")))
            elif st == "checking": s_item.setForeground(QBrush(QColor("#2980b9")))
            self.tbl.setItem(row, 7, s_item)

            avg = d.get("latency_avg", "—")
            avg_str = f"{avg}" if avg != "—" else "—"
            avg_item = SortableItem(avg_str, avg if avg != "—" else 0)
            if avg != "—": self._color_ping(avg_item, avg)
            self.tbl.setItem(row, 8, avg_item)

            self.slug_to_row[slug] = row
            row += 1
        self.tbl.setSortingEnabled(True)
        self.lbl.setText(f"📊 Показано: {row} из {len(self.db)}")

    def _start_verification(self, mode: str):
        if self.worker and self.worker.isRunning(): return
        self.stop_flag.clear()
        self.pending_updates.clear()

        if mode == "selected":
            rows = [i.row() for i in self.tbl.selectionModel().selectedRows()]
            candidates = [self.tbl.item(r, 0).text() for r in rows if self.tbl.item(r, 0)]
        elif mode == "geo":
            candidates = [s for s, d in self.db.items() if not d.get("geo", {}).get("country")]
        else:  # new
            candidates = [s for s, d in self.db.items() if d.get("status") in ("pending", "unknown")]

        if not candidates:
            self.lbl.setText("📭 Нет подходящих кандидатов для этого режима")
            return

        self.btn_verify_new.setEnabled(False); self.btn_verify_sel.setEnabled(False)
        self.btn_geo.setEnabled(False); self.btn_stop.setEnabled(True)
        self.lbl.setText("📞 Запуск...")

        self.worker = VerificationWorker(dict(self.db), candidates, mode, self.stop_flag)
        self.worker.proxy_updated.connect(self._on_proxy_updated)
        self.worker.progress.connect(lambda m,c,t: self.lbl.setText(f"{m} ({c}/{t})"))
        self.worker.finished.connect(self._verification_done)
        self.worker.error.connect(lambda e: self.lbl.setText(e))
        self.worker.start()

    def _on_proxy_updated(self, slug: str, patch: dict):
        if slug in self.db: self.db[slug].update(patch)
        self.pending_updates.append((slug, patch))
        if len(self.pending_updates) > 50: self._flush_db()  # Умный flush

        if slug in self.slug_to_row:
            row = self.slug_to_row[slug]
            if "status" in patch:
                st = patch["status"]; s_item = SortableItem(st)
                if st == "alive": s_item.setForeground(QBrush(QColor("#27ae60")))
                elif st == "dead": s_item.setForeground(QBrush(QColor("#c0392b")))
                elif st == "checking": s_item.setForeground(QBrush(QColor("#2980b9")))
                self.tbl.setItem(row, 7, s_item)
            if "latency" in patch:
                v = patch["latency"]; p_item = SortableItem(str(v) if v is not None else "—", v if v is not None else 0)
                if v is not None: self._color_ping(p_item, v)
                self.tbl.setItem(row, 6, p_item)
            if "geo" in patch:
                self.tbl.setItem(row, 5, SortableItem(patch["geo"].get("country","—")))
            if "latency_avg" in patch:
                v = patch["latency_avg"]; a_item = SortableItem(str(v), v)
                self._color_ping(a_item, v); self.tbl.setItem(row, 8, a_item)

    def _flush_db(self):
        if not self.pending_updates: return
        batch = dict(self.pending_updates)
        self.pending_updates.clear()
        try: batch_update_proxy(batch)
        except Exception as e: self.lbl.setText(f"⚠️ Ошибка записи БД: {e}")

    def _stop_verification(self):
        self.stop_flag.set()
        self.btn_stop.setEnabled(False)
        self.lbl.setText("⏹️ Остановка...")

    def _verification_done(self, stats):
        self._flush_db()
        self.btn_verify_new.setEnabled(True); self.btn_verify_sel.setEnabled(True)
        self.btn_geo.setEnabled(True); self.btn_stop.setEnabled(False)
        self.lbl.setText(f"✅ Завершено: {stats['checked']} пинг, {stats['alive']} alive, {stats['geo_ok']} GEO, ⚠️ {stats['errors']}")
        self._refresh()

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
        selected = [self.db[self.tbl.item(r,0).text()] for r in rows if self.tbl.item(r,0).text() in self.db]
        yaml_proxies = []
        for p in selected:
            obj = {"name": p.get("ip","proxy"), "type": p.get("type","unknown")}
            if p.get("ip"): obj["server"] = p["ip"]
            if p.get("port"): obj["port"] = p["port"]
            for k in ["uuid","password","cipher","network","tls","udp","alterId"]:
                if p.get(k) is not None: obj[k] = p[k]
            yaml_proxies.append(obj)
        try:
            FILE_EXPORT.write_text(yaml.dump({"proxies": yaml_proxies}, allow_unicode=True, sort_keys=False), encoding="utf-8")
            self.lbl.setText(f"💾 Экспортировано {len(selected)} прокси")
            QMessageBox.information(self, "Готово", f"✅ {len(selected)} → ./generated/{FILE_EXPORT.name}")
        except Exception as e: QMessageBox.critical(self, "Ошибка", str(e))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxySelectorWidget(); w.resize(1050, 600)
    w.setWindowTitle("Proxy Selector v0.3.0"); w.show()
    sys.exit(app.exec())
