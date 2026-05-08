#!/usr/bin/env python3
"""
proxy_manager_module.py v1.4.1 (Regex Fix + Transparency)
✅ Исправлен парсинг txt | ✅ Явный статус загрузки pool.json | ✅ Монолит
"""
import sys, re, json, base64, urllib.parse, socket, threading, yaml, shutil
from pathlib import Path
from typing import Set, List, Dict, Optional
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
                             QLabel, QHeaderView, QAbstractItemView, QMessageBox,
                             QFileDialog, QMenu, QSizePolicy)
from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QClipboard, QAction

# === 📁 КОНФИГУРАЦИЯ И ПУТИ ===
BASE_DIR = Path(__file__).resolve().parent
DIR_PROXY = BASE_DIR / "proxy"
DIR_GEN = BASE_DIR / "generated"
DIR_SOURCES = BASE_DIR / "Sources"
for d in [DIR_PROXY, DIR_GEN, DIR_SOURCES]: d.mkdir(parents=True, exist_ok=True)

FILE_POOL_TXT = DIR_PROXY / "pool.txt"
FILE_POOL_JSON = DIR_PROXY / "pool.json"
FILE_BLACK = DIR_PROXY / "black.txt"
FILE_DEAD = DIR_PROXY / "dead.txt"
FILE_REGISTRY = DIR_SOURCES / "sources_registry.json"
FILE_YAML = DIR_GEN / "mihomo-pool.yaml"
MIHOMO_TARGET = Path.home() / ".config" / "mihomo" / "cleaned-proxies.yaml"

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
# ✅ Исправлен regex: ищет IP:PORT внутри текста, без якорей ^$
IP_PORT_RE = re.compile(r'(\d{1,3}(?:\.\d{1,3}){3})[:\s]+(\d{2,5})')

# === 🗃️ УТИЛИТЫ ===
def load_set(p: Path) -> Set[str]:
    if p.exists(): return {l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip()}
    return set()

def save_set(p: Path, s: Set[str]):
    p.write_text("\n".join(sorted(s)) + "\n", encoding="utf-8")

def load_pool_json() -> Dict[str, Dict]:
    if FILE_POOL_JSON.exists():
        try: return json.loads(FILE_POOL_JSON.read_text(encoding="utf-8"))
        except: pass
    return {}

def save_pool_json(data: Dict[str, Dict]):
    tmp = FILE_POOL_JSON.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE_POOL_JSON)

def migrate_txt_to_json():
    if FILE_POOL_TXT.exists() and not FILE_POOL_JSON.exists():
        keys = load_set(FILE_POOL_TXT)
        data = {k: {"score": 0, "meta": {}} for k in keys}
        save_pool_json(data)
        print("🔄 Миграция pool.txt → pool.json завершена")

def load_registry() -> dict:
    if FILE_REGISTRY.exists():
        try: return json.loads(FILE_REGISTRY.read_text(encoding="utf-8"))
        except: pass
    return {"next_id": 1, "sources": {}}

def save_registry(reg: dict):
    tmp = FILE_REGISTRY.with_suffix('.tmp')
    tmp.write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE_REGISTRY)

def register_source(reg: dict, src: str, new_count: int) -> dict:
    for idx, data in reg["sources"].items():
        if data["url"] == src:
            data["total_scrapes"] += 1
            if new_count > 0: data["success_count"] += 1; data["last_yield"] = new_count
            return reg
    new_id = reg["next_id"]
    reg["sources"][str(new_id)] = {
        "url": src, "added_at": datetime.now().isoformat(),
        "total_scrapes": 1, "success_count": 1 if new_count > 0 else 0,
        "last_yield": new_count
    }
    reg["next_id"] += 1
    return reg

def sanitize_name(name: str) -> str:
    return re.sub(r'[^a-zA-Z0-9\-_]', '_', str(name))

def trigger_mihomo_update(name: str = "free-list", secret: str = ""):
    try:
        url = f"http://127.0.0.1:9090/providers/proxies/{name}"
        headers = {"Authorization": f"Bearer {secret}"} if secret else {}
        requests.put(url, headers=headers, timeout=5)
    except: pass

# === 🧩 ПАРСЕРЫ ===
def parse_vmess(uri: str) -> Optional[Dict]:
    try:
        b64 = uri.replace('vmess://', '').strip()
        b64 += '=' * (-len(b64) % 4)
        c = json.loads(base64.b64decode(b64))
        p = {
            'name': sanitize_name(c.get('ps', 'vmess')), 'type': 'vmess',
            'server': c.get('add'), 'port': int(c.get('port')),
            'uuid': c.get('id'), 'alterId': int(c.get('aid', 0)),
            'cipher': c.get('scy', 'auto'), 'network': c.get('net', 'tcp'),
            'tls': c.get('tls') == 'tls', 'udp': True
        }
        if c.get('net') == 'ws':
            p['ws-opts'] = {'path': c.get('path', '/'), 'headers': {'Host': c.get('host', '')}}
        if c.get('sni'): p['servername'] = c['sni']
        return p
    except: return None

def parse_ss(uri: str) -> Optional[Dict]:
    try:
        rest = uri.replace('ss://', '').strip()
        name = 'ss-proxy'
        if '#' in rest:
            rest, name = rest.rsplit('#', 1)
            name = sanitize_name(urllib.parse.unquote(name))
        if '@' in rest:
            maybe_b64, hp = rest.split('@', 1)
            try: method, password = base64.b64decode(maybe_b64).decode().split(':', 1)
            except: method, password = maybe_b64, ''
        else:
            decoded = base64.b64decode(rest).decode()
            method_pass, hp = decoded.rsplit('@', 1)
            method, password = method_pass.split(':', 1)
        host, port = hp.rsplit(':', 1)
        return {'name': name, 'type': 'ss', 'server': host, 'port': int(port), 'cipher': method, 'password': password, 'udp': True}
    except: return None

def parse_trojan(uri: str) -> Optional[Dict]:
    try:
        rest = uri.replace('trojan://', '').strip()
        name = 'trojan-proxy'
        if '#' in rest:
            rest, name = rest.rsplit('#', 1)
            name = sanitize_name(urllib.parse.unquote(name))
        params = {}
        if '?' in rest:
            addr, q = rest.split('?', 1)
            params = dict(urllib.parse.parse_qsl(q))
        else: addr = rest
        password, hp = addr.split('@', 1)
        host, port = hp.rsplit(':', 1)
        return {
            'name': name, 'type': 'trojan', 'server': host, 'port': int(port),
            'password': password, 'sni': params.get('sni', ''),
            'skip-cert-verify': params.get('allowInsecure', '0') == '1', 'udp': True
        }
    except: return None

def parse_uri_line(line: str) -> Optional[Dict]:
    line = line.strip()
    if line.startswith('vmess://'): return parse_vmess(line)
    if line.startswith('ss://'): return parse_ss(line)
    if line.startswith('trojan://'): return parse_trojan(line)
    return None

# === 🔍 TCP-ХЕНДШЕЙК ===
def check_proxy_type(ip: str, port: int, timeout: float = 1.5) -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        if s.connect_ex((ip, int(port))) != 0: s.close(); return ''
        s.close()
    except: return ''
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout); s.connect((ip, int(port)))
        s.send(b'\x05\x01\x00'); r = s.recv(2); s.close()
        if r and r[0] == 0x05: return 'socks5'
    except: pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout); s.connect((ip, int(port)))
        s.send(f"CONNECT http://www.gstatic.com:80 HTTP/1.1\r\nHost: gstatic.com:80\r\n\r\n".encode())
        r = s.recv(16); s.close()
        if b"HTTP/1" in r and b"200" in r: return 'http'
    except: pass
    return ''

# === ⚙️ WORKERS ===
class SearchWorker(QThread):
    row_done = pyqtSignal(int, int, int, int, int)
    progress = pyqtSignal(str)
    finished = pyqtSignal(dict)

    def __init__(self, tasks: list, pool_keys: set, black: set, dead: set, stop_flag: threading.Event):
        super().__init__()
        self.tasks, self.pool_keys, self.black, self.dead = tasks, pool_keys.copy(), black.copy(), dead.copy()
        self.stop_flag = stop_flag
        self.session_seen: Set[str] = set()

    def run(self):
        task_stats = []
        for idx, (src, is_url) in enumerate(self.tasks):
            if self.stop_flag.is_set(): break
            try:
                content = requests.get(src, headers=HEADERS, timeout=12).text if is_url else Path(src).read_text(encoding="utf-8")
                found = set()
                # ✅ Теперь regex ищет IP:PORT внутри любого текста
                for m in IP_PORT_RE.finditer(content): found.add(f"{m.group(1)}:{m.group(2)}")
                for line in content.splitlines():
                    if line.strip().startswith(("vmess://", "ss://", "trojan://")): found.add(line.strip())

                new, dup, blk, dead_s = 0, 0, 0, 0
                for p in found:
                    if p in self.black: blk += 1
                    elif p in self.pool_keys or p in self.session_seen: dup += 1
                    elif p in self.dead: dead_s += 1
                    else: self.pool_keys.add(p); self.session_seen.add(p); new += 1
                
                task_stats.append({"src": src, "new": new, "dup": dup, "blk": blk, "dead": dead_s})
                self.row_done.emit(idx, new, dup, blk, dead_s)
                self.progress.emit(f"✅ {Path(src).name if not is_url else src.split('/')[-1][:30]}")
            except Exception as e:
                self.progress.emit(f"❌ {str(e)[:50]}")
                task_stats.append({"src": src, "new": 0, "dup": 0, "blk": 0, "dead": 0})

        self.finished.emit({"pool_keys": self.pool_keys, "tasks": task_stats})

class YAMLWorker(QThread):
    progress = pyqtSignal(str)
    finished = pyqtSignal(int, int, int)

    def run(self):
        pool = load_pool_json()
        if not pool:
            self.progress.emit("📭 pool.json пуст. Сначала запустите Поиск."); 
            self.finished.emit(0, 0, 0); return

        total = len(pool)
        self.progress.emit(f"📦 Загружено из pool.json: {total} записей. Начинаю скоринг...")
        
        valid, invalid, moved_dead, processed = [], 0, 0, 0
        dead_updates = set()
        
        uri_items = {k:v for k,v in pool.items() if k.startswith(('vmess://','ss://','trojan://'))}
        ip_items = {k:v for k,v in pool.items() if IP_PORT_RE.match(k)}

        # 1. URI
        for key, meta in uri_items.items():
            p = parse_uri_line(key)
            if p and p.get('server'):
                valid.append(p); meta["score"] = meta.get("score", 0) + 1
            else:
                meta["score"] = meta.get("score", 0) - 1; invalid += 1
            processed += 1
            if meta["score"] < -10: dead_updates.add(key)
            if processed % 200 == 0: self.progress.emit(f"📦 URI: {processed}/{total} ({processed*100//total}%)")

        # 2. IP:PORT
        def check_ip(key, meta):
            try:
                ip, port = key.rsplit(':', 1)
                t = check_proxy_type(ip, int(port), 1.5)
                if t:
                    return {'name': f"{t}-{ip.replace('.','-')}-{port}", 'type': t, 'server': ip, 'port': int(port), 'udp': True}, meta.get("score", 0) + 1
                return None, meta.get("score", 0) - 1
            except: return None, meta.get("score", 0) - 1

        with ThreadPoolExecutor(max_workers=20) as ex:
            futs = {ex.submit(check_ip, k, v): k for k, v in ip_items.items()}
            for f in as_completed(futs):
                res, new_score = f.result()
                key = futs[f]
                pool[key]["score"] = new_score
                if res: valid.append(res)
                else: invalid += 1
                if new_score < -10: dead_updates.add(key)
                processed += 1
                if processed % 200 == 0: self.progress.emit(f"📦 TCP: {processed}/{total} ({processed*100//total}%)")

        for k in dead_updates:
            pool.pop(k, None); moved_dead += 1
        if dead_updates:
            existing_dead = load_set(FILE_DEAD)
            existing_dead.update(dead_updates)
            save_set(FILE_DEAD, existing_dead)

        save_pool_json(pool)
        self.progress.emit(f"✅ Скоринг завершён. Перемещено в dead: {moved_dead}")
        
        if valid:
            with open(FILE_YAML, 'w', encoding='utf-8') as out:
                yaml.dump({'proxies': valid}, out, allow_unicode=True, sort_keys=False, default_flow_style=False)
            shutil.copy2(FILE_YAML, MIHOMO_TARGET)
            trigger_mihomo_update("free-list")
            self.progress.emit(f"💾 YAML сохранён, скопирован в mihomo/ и обновлён через API")
        
        self.finished.emit(len(valid), invalid, moved_dead)

# === 🖥️ UI ===
class ProxyManagerWidget(QWidget):
    def __init__(self):
        super().__init__()
        migrate_txt_to_json()
        for f in [FILE_BLACK, FILE_DEAD]:
            if not f.exists(): f.touch()
        self.pool_keys = set(load_pool_json().keys())
        self.black = load_set(FILE_BLACK)
        self.dead = load_set(FILE_DEAD)
        self.registry = load_registry()
        self.tasks = []
        self.stop_flag = threading.Event()
        self.worker = None
        self.last_dir = str(Path.home())
        self._init_ui()

    def _init_ui(self):
        lay = QVBoxLayout(self); lay.setContentsMargins(10,10,10,10); lay.setSpacing(8)
        top = QHBoxLayout()
        self.btn_file = QPushButton("📂 Файл"); self.btn_paste = QPushButton("📋 Вставить")
        self.btn_add = QPushButton("➕ Добавить"); self.inp = QLineEdit()
        self.inp.setPlaceholderText("https://... или /путь/к/файлу.txt")
        top.addWidget(self.btn_file); top.addWidget(self.btn_paste); top.addWidget(self.btn_add)
        top.addWidget(self.inp, stretch=1); lay.addLayout(top)

        self.tbl = QTableWidget(); self.tbl.setColumnCount(6)
        self.tbl.setHorizontalHeaderLabels(["URL/папка", "Источник", "Прокси", "Дубль", "ЧС", "НД"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for i in range(2, 6): self.tbl.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
        self.tbl.setColumnWidth(0, 40); 
        for i in range(2, 6): self.tbl.setColumnWidth(i, 75)
        self.tbl.setAlternatingRowColors(True); self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.customContextMenuRequested.connect(self._show_context_menu)
        lay.addWidget(self.tbl)

        bot = QHBoxLayout()
        self.btn_search = QPushButton("🔍 Поиск"); self.btn_stop = QPushButton("🛑 Стоп")
        self.btn_clear = QPushButton("🗑️ Очистить"); self.btn_working = QPushButton("⭐ Рабочие URL")
        self.btn_yaml = QPushButton("📦 Собрать YAML")
        self.btn_stop.setEnabled(False)
        for btn in [self.btn_search, self.btn_stop, self.btn_clear, self.btn_working, self.btn_yaml]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); bot.addWidget(btn)
        lay.addLayout(bot)
        self.lbl = QLabel("Готово. v1.4.1 (Regex Fixed + Transparent)"); lay.addWidget(self.lbl)

        self.btn_file.clicked.connect(self._pick_file)
        self.btn_paste.clicked.connect(lambda: self.inp.setText(QApplication.clipboard().text().strip()))
        self.btn_add.clicked.connect(self._add_source)
        self.btn_search.clicked.connect(self._start_search)
        self.btn_stop.clicked.connect(self._stop_search)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_working.clicked.connect(self._load_working)
        self.btn_yaml.clicked.connect(self._build_yaml)

    def _add_source(self, path=None):
        src = path or self.inp.text().strip()
        if not src: return
        is_url = src.startswith(("http://", "https://"))
        if not is_url and not Path(src).exists(): self.lbl.setText("❌ Файл не найден"); return
        if any(t[0] == src for t in self.tasks): self.lbl.setText("⚠️ Уже в очереди"); return
        self.tasks.append((src, is_url)); r = self.tbl.rowCount(); self.tbl.insertRow(r)
        self.tbl.setItem(r, 0, QTableWidgetItem("🌐" if is_url else "📁"))
        self.tbl.setItem(r, 1, QTableWidgetItem(src))
        for i in range(2, 6): self.tbl.setItem(r, i, QTableWidgetItem("0"))
        self.inp.clear(); self.lbl.setText(f"✅ Добавлено. Источников: {len(self.tasks)}")

    def _pick_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Выбрать файл", self.last_dir, "All (*.txt *.yaml *.json *.html *.log)")
        if p: self.last_dir = str(Path(p).parent); self._add_source(p)

    def _start_search(self):
        if not self.tasks: QMessageBox.information(self, "Инфо", "Список пуст"); return
        self.stop_flag.clear(); self.pool_keys = set(load_pool_json().keys())
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_yaml]: btn.setEnabled(False)
        self.btn_stop.setEnabled(True); self.lbl.setText("⏳ Поиск...")
        self.worker = SearchWorker(self.tasks, self.pool_keys, self.black, self.dead, self.stop_flag)
        self.worker.row_done.connect(self._update_row); self.worker.progress.connect(self.lbl.setText)
        self.worker.finished.connect(self._finalize); self.worker.start()

    def _stop_search(self):
        if self.worker and self.worker.isRunning(): self.stop_flag.set(); self.lbl.setText("⏹️ Остановка...")

    def _clear(self):
        if self.worker and self.worker.isRunning(): QMessageBox.warning(self, "Внимание", "Сначала остановите"); return
        self.tasks.clear(); self.tbl.setRowCount(0); self.lbl.setText("🗑️ Очередь очищена")

    def _load_working(self):
        if self.worker and self.worker.isRunning(): return
        self._clear(); added = 0
        for data in self.registry.get("sources", {}).values():
            if data.get("success_count", 0) > 0: self._add_source(data["url"]); added += 1
        self.lbl.setText(f"⭐ Загружено {added} рабочих источников")

    def _update_row(self, idx, n, d, b, ds):
        if idx < self.tbl.rowCount():
            for i, v in enumerate([n,d,b,ds], 2): self.tbl.setItem(idx, i, QTableWidgetItem(str(v)))

    def _finalize(self, data):
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_yaml]: btn.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.pool_keys = data["pool_keys"]
        current = load_pool_json()
        for k in self.pool_keys:
            if k not in current: current[k] = {"score": 0, "meta": {}}
        save_pool_json(current)
        for t in data["tasks"]: self.registry = register_source(self.registry, t["src"], t.get("new",0))
        save_registry(self.registry)
        self.lbl.setText(f"💾 Поиск завершён. В pool.json: {len(self.pool_keys)}")

    def _build_yaml(self):
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_yaml]: btn.setEnabled(False)
        self.lbl.setText("📦 Генерация YAML + скоринг...")
        self.yaml_worker = YAMLWorker()
        self.yaml_worker.progress.connect(self.lbl.setText)
        self.yaml_worker.finished.connect(self._yaml_done)
        self.yaml_worker.start()

    def _yaml_done(self, valid, invalid, dead):
        for btn in [self.btn_search, self.btn_clear, self.btn_working, self.btn_yaml]: btn.setEnabled(True)
        self.lbl.setText(f"✅ YAML: {valid} валидных, {invalid} пропущено, {dead} в dead.txt")
        if valid > 0: QMessageBox.information(self, "Готово", f"✅ Успешно: {valid}\n❌ Пропущено: {invalid}\n♻️ В dead: {dead}")
        else: QMessageBox.warning(self, "Пусто", "Ни одна запись не прошла проверку.")

    def _show_context_menu(self, pos):
        row = self.tbl.rowAt(pos.y())
        if row < 0: return
        menu = QMenu(self)
        menu.addAction("📋 Копировать URL", lambda: QApplication.clipboard().setText(self.tbl.item(row, 1).text()))
        menu.addAction("🗑️ Удалить строку", lambda: self._delete_row(row))
        menu.exec(self.tbl.mapToGlobal(pos))

    def _delete_row(self, row):
        self.tbl.removeRow(row)
        if row < len(self.tasks): self.tasks.pop(row)
        self.lbl.setText(f"🗑️ Строка {row+1} удалена")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = ProxyManagerWidget(); w.resize(850, 420)
    w.setWindowTitle("Proxy Manager v1.4.1 (Fixed)")
    w.show(); sys.exit(app.exec())
