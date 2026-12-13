#!/usr/bin/env python3
"""
core/test_runner.py v1.1.0 (Mihomo Validation Mode)
Единый тестовый диспетчер ядра. Вынесенная логика проверок из inspector и selector.
✅ Поддержка режимов: status, ping, type, geo, mihomo_validation
✅ Поддержка режимов записи: 0 (только тест), 1 (заполнить пустые), 2 (перезаписать всё)
✅ Потокобезопасная работа, batch-обновления GEO, rolling-average для пинга.
✅ ОПТИМИЗАЦИЯ: Накопление патчей в памяти и ЕДИНОРАЗОВАЯ запись batch_update_proxy в конце.
"""
import json
import re
import requests
import threading
import time
import socket
from pathlib import Path
from typing import List, Optional, Dict
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

from PyQt6.QtCore import QThread, pyqtSignal

from core.db_proxy import load_master_db, batch_update_proxy
from core.mihomo_api import MihomoClient


def _safe_patch(slug: str, patch: dict, db: dict, write_mode: int) -> Optional[dict]:
    """
    Фильтрация патча перед записью в БД.
    write_mode == 1: заполняет только пустые/неопределенные поля.
    write_mode == 2: возвращает полный патч (кроме защищенного created_at).
    """
    if write_mode == 2:
        return {k: v for k, v in patch.items() if k != "created_at"}

    meta = db.get(slug, {})
    filtered = {}
    empty_vals = {None, "", "-", "unknown", "pending"}

    for k, v in patch.items():
        if k == "created_at":
            continue

        old = meta.get(k)
        if old in empty_vals:
            filtered[k] = v
        elif k == "geo":
            if not (old or {}).get("country"):
                filtered[k] = v
        elif k in ("port", "latency", "latency_avg", "latency_min", "latency_max", "ping_samples"):
            if old is None:
                filtered[k] = v

    return filtered if filtered else None


class TestWorker(QThread):
    """
    Универсальный воркер для тестирования прокси.
    """
    progress = pyqtSignal(int, int)
    test_finished = pyqtSignal(str, bool)
    all_done = pyqtSignal(dict)

    def __init__(self, slugs: List[str], mode: str, write_mode: int, stop_flag: threading.Event):
        super().__init__()
        self.slugs = slugs
        self.mode = mode
        self.write_mode = write_mode
        self.stop_flag = stop_flag
        self.db: Dict[str, dict] = {}
        self.pending_patches: Dict[str, dict] = {}
        self.stats = {"checked": 0, "success": 0, "failed": 0, "errors": 0}

    def run(self):
        self.db = load_master_db()
        total = len(self.slugs)

        if total == 0:
            self.all_done.emit({"checked": 0, "success": 0, "failed": 0, "errors": 0})
            return

        if self.mode == "geo":
            self._run_geo_batch()
        elif self.mode == "mihomo_validation":
            self._run_mihomo_validation()
        else:
            self._run_threaded_checks()

        # ЕДИНОРАЗОВАЯ пакетная запись всех накопленных изменений в конце теста
        # (Для mihomo_validation запись также гарантируется внутри самого метода)
        if self.pending_patches:
            batch_update_proxy(self.pending_patches)

        self.all_done.emit({
            "checked": self.stats.get("checked", 0),
            "success": self.stats.get("success", 0),
            "failed": self.stats.get("failed", 0),
            "errors": self.stats.get("errors", 0)
        })

    def _run_threaded_checks(self):
        total = len(self.slugs)
        stats_lock = threading.Lock()
        max_workers = 32 if self.mode == "status" else (24 if self.mode == "ping" else 20)

        def process_slug(slug: str):
            if self.stop_flag.is_set():
                return

            meta = self.db.get(slug, {})
            ip, port = meta.get("ip"), meta.get("port")

            if not ip or not port:
                with stats_lock:
                    self.stats["checked"] += 1
                    self.stats["errors"] += 1
                self.test_finished.emit(slug, False)
                return

            success = False
            patch = {}

            try:
                if self.mode == "status":
                    if MihomoClient.check_tcp_alive(ip, port, timeout=1.5):
                        patch = {
                            "status": "alive",
                            "network": "tcp",
                            "last_check": datetime.now().isoformat()
                        }
                        success = True
                    else:
                        patch = {
                            "status": "dead",
                            "latency": None,
                            "last_check": datetime.now().isoformat()
                        }
                        success = False

                elif self.mode == "ping":
                    start = time.time()
                    requests.get(
                        "http://gstatic.com/generate_204",
                        proxies={"http": f"http://{ip}:{port}"},
                        timeout=2
                    )
                    latency = int((time.time() - start) * 1000)

                    avg = meta.get("latency_avg", latency)
                    n = meta.get("ping_samples", 0)
                    new_avg = (avg * n + latency) / (n + 1)

                    if n >= 50:
                        n = 0
                        avg = latency
                    else:
                        n += 1

                    patch = {
                        "latency": latency,
                        "latency_avg": round(new_avg, 1),
                        "latency_min": min(meta.get("latency_min", 9999), latency),
                        "latency_max": max(meta.get("latency_max", 0), latency),
                        "ping_samples": n,
                        "last_check": datetime.now().isoformat()
                    }
                    success = True

                elif self.mode == "type":
                    tp = None
                    s = None
                    try:
                        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                        s.settimeout(2.5)
                        s.connect((ip, int(port)))

                        # Проверка SOCKS5
                        s.send(b'\x05\x01\x00')
                        r = s.recv(2)
                        if r and len(r) == 2 and r[0] == 0x05:
                            tp = 'socks5'

                        # Проверка HTTP
                        if not tp:
                            s.send(b'GET http://www.gstatic.com/generate_204 HTTP/1.1\r\nHost: gstatic.com\r\n\r\n')
                            r = s.recv(16)
                            if r and b'HTTP/' in r:
                                tp = 'http'
                    except Exception:
                        pass
                    finally:
                        if s:
                            s.close()

                    current_type = meta.get("type")
                    final_type = tp or (current_type if current_type not in ("-", "unknown", "") else None)

                    patch = {
                        "type": final_type,
                        "last_check": datetime.now().isoformat()
                    }
                    success = tp is not None

            except Exception:
                success = False
                patch = {"last_check": datetime.now().isoformat()}

            with stats_lock:
                self.stats["checked"] += 1
                if success:
                    self.stats["success"] += 1
                else:
                    self.stats["failed"] += 1

            self.test_finished.emit(slug, success)

            if self.write_mode > 0:
                safe_p = _safe_patch(slug, patch, self.db, self.write_mode)
                if safe_p:
                    self.pending_patches[slug] = safe_p

            with stats_lock:
                current = self.stats["checked"]
            self.progress.emit(current, total)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(process_slug, slug): slug for slug in self.slugs}
            for future in as_completed(futures):
                if self.stop_flag.is_set():
                    break
                try:
                    future.result()
                except Exception:
                    with stats_lock:
                        self.stats["errors"] += 1

    def _run_geo_batch(self):
        ip_to_slugs: Dict[str, List[str]] = {}
        for s in self.slugs:
            ip = self.db.get(s, {}).get("ip")
            if ip and ":" not in str(ip):
                ip_to_slugs.setdefault(str(ip), []).append(s)

        ips = list(ip_to_slugs.keys())
        total = len(ips)

        if total == 0:
            self.stats = {"checked": 0, "success": 0, "failed": 0, "errors": 0}
            return

        self.stats = {"checked": total, "success": 0, "failed": 0, "errors": 0}
        processed = 0
        from core.geo_services import get_active_service, fetch_single
        _svc = get_active_service()
        batch_url = _svc.get("batch")
        batch_size = int(_svc.get("batch_size") or 45)
        pause = float(_svc.get("pause") or 0)

        for i in range(0, len(ips), batch_size):
            if self.stop_flag.is_set():
                break

            chunk = ips[i:i+batch_size]
            try:
                if batch_url:
                    r = requests.post(
                        batch_url,
                        json=chunk,
                        timeout=int(_svc.get("timeout") or 10),
                        proxies={"http": None, "https": None}
                    )
                    r.raise_for_status()
                    results = r.json()
                else:
                    results = []
                    for _ip in chunk:
                        if self.stop_flag.is_set():
                            results.append({"status": "fail"})
                            continue
                        results.append(fetch_single(_ip, _svc) or {"status": "fail"})

                for idx, ip in enumerate(chunk):
                    res = results[idx] if idx < len(results) else {"status": "fail"}
                    if res.get("status") == "success":
                        asn_raw = str(res.get("as", "")).split(" ")[0]
                        asn_clean = re.sub(r'^[Aa][Ss]', '', asn_raw).strip()
                        asn_val = int(asn_clean) if asn_clean.isdigit() else None

                        patch = {
                            "geo": {
                                "country": res.get("country"),
                                "city": res.get("city"),
                                "code": res.get("countryCode"),
                                "region": res.get("regionName"),
                                "org": res.get("org"),
                                "asn": asn_val
                            },
                            "last_check": datetime.now().isoformat()
                        }

                        for slug in ip_to_slugs.get(ip, []):
                            self.test_finished.emit(slug, True)
                            self.stats["success"] += 1

                            if self.write_mode > 0:
                                safe_p = _safe_patch(slug, patch, self.db, self.write_mode)
                                if safe_p:
                                    self.pending_patches[slug] = safe_p
                    else:
                        for slug in ip_to_slugs.get(ip, []):
                            self.test_finished.emit(slug, False)
                        self.stats["failed"] += 1

            except Exception:
                self.stats["errors"] += len(chunk)
                for ip in chunk:
                    for slug in ip_to_slugs.get(ip, []):
                        self.test_finished.emit(slug, False)

            processed += len(chunk)
            self.progress.emit(processed, total)

            if i + batch_size < len(ips):
                time.sleep(pause)

    def _run_mihomo_validation(self):
        """
        E2E-валидация нод (метод E8, подтверждён 2026-12-12/13).
        socks5/http: GET http://ip-api.com/json/ ЧЕРЕЗ ноду (БЕЗ IP в URL!):
          200+success => нода рабочая; query = реальный exit-IP; geo = гео ноды.
        Остальные типы: пропуск без записи (свой валидатор — отдельная задача).
        Пишет: stack_valid, geo, socks_exit_ip, geo_status/attempts/last_attempt.
        API Mihomo не используется — движок не дёргаем.
        """
        import requests
        from datetime import datetime
        from core.db_proxy import load_master_db

        db = load_master_db()
        total = len(self.slugs)
        stats_lock = threading.Lock()
        geo_url = "http://ip-api.com/json/"
        timeout = (5, 8)

        def process_slug(slug: str):
            if self.stop_flag.is_set():
                return
            d = db.get(slug) or {}
            ntype = d.get("type")
            ip = str(d.get("ip") or "")

            # Пока поддерживаем только socks5/http с валидным IPv4
            if ntype not in ("socks5", "http") or not ip or ":" in ip or not d.get("port"):
                with stats_lock:
                    self.stats["checked"] += 1
                    self.stats["skipped"] = self.stats.get("skipped", 0) + 1
                    current = self.stats["checked"]
                self.test_finished.emit(slug, False)
                self.progress.emit(current, total)
                return

            auth = ""
            if d.get("username"):
                auth = f"{d['username']}:{d.get('password', '')}@"
            px_url = f"socks5h://{auth}{ip}:{d['port']}"
            proxies = {"http": px_url, "https": px_url}

            ok = False
            geo = None
            try:
                r = requests.get(geo_url, proxies=proxies, timeout=timeout)
                if r.status_code == 200:
                    j = r.json()
                    if j.get("status") == "success":
                        ok = True
                        asn_raw = str(j.get("as", "")).split()[0].replace("AS", "") if j.get("as") else ""
                        geo = {
                            "country": j.get("country"),
                            "code": j.get("countryCode"),
                            "region": j.get("regionName"),
                            "city": j.get("city"),
                            "org": j.get("org") or j.get("isp"),
                            "asn": int(asn_raw) if asn_raw.isdigit() else None,
                            "exit_ip": j.get("query"),
                        }
            except Exception:
                ok = False

            patch = {
                "stack_valid": ok,
                "geo_status": "ok" if ok else "failed",
                "geo_attempts": int(d.get("geo_attempts", 0)) + 1,
                "geo_last_attempt": datetime.now().isoformat(timespec="seconds"),
            }
            if ok and geo:
                patch["geo"] = geo
                patch["socks_exit_ip"] = geo.get("exit_ip")

            with stats_lock:
                self.stats["checked"] += 1
                if ok:
                    self.stats["success"] += 1
                else:
                    self.stats["failed"] += 1
                current = self.stats["checked"]

            self.test_finished.emit(slug, ok)
            self.pending_patches[slug] = patch
            self.progress.emit(current, total)

        # 12 потоков: наружные прокси, не API Mihomo
        with ThreadPoolExecutor(max_workers=12) as executor:
            futures = {executor.submit(process_slug, slug): slug for slug in self.slugs}
            for future in as_completed(futures):
                if self.stop_flag.is_set():
                    break
                try:
                    future.result()
                except Exception:
                    with stats_lock:
                        self.stats["errors"] += 1

        if self.pending_patches:
            batch_update_proxy(self.pending_patches)
