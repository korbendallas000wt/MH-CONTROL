#!/usr/bin/env python3
# gui/main_window.py v1.0.2 (Split Inspector -> Monitor + Inspector)
import sys
import socket
import webbrowser
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QMainWindow, QTabWidget, QStatusBar,
                             QWidget, QHBoxLayout, QLabel, QPushButton, QSizePolicy)
from PyQt6.QtCore import Qt, QTimer, QSize
from PyQt6.QtGui import QPixmap, QIcon
from proxy_manager import ProxyManagerWidget
from proxy_selector import ProxySelectorWidget
from proxy_monitor import ProxyMonitorWidget
from proxy_inspector import ProxyInspectorWidget

BASE_DIR = Path(__file__).resolve().parent

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MH-CONTROL")
        self.resize(1280, 760)

        self.tabs = QTabWidget()
        self.manager = ProxyManagerWidget()
        self.selector = ProxySelectorWidget()
        self.monitor = ProxyMonitorWidget()
        self.inspector = ProxyInspectorWidget()

        self.tabs.addTab(self.manager, "📡 Менеджер")
        self.tabs.addTab(self.selector, "🎯 Селектор")
        self.tabs.addTab(self.monitor, "📡 Монитор")
        self.tabs.addTab(self.inspector, "🔍 Инспектор")

        self.setCentralWidget(self.tabs)

        # Подключение сигналов маршрутизации
        self.monitor.inspect_requested.connect(self._open_inspector)
        self.inspector.back_requested.connect(self._return_to_monitor)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("✅ Готово | v1.0.2-dev")

        self._init_mihomo_ctrl()

    def _init_mihomo_ctrl(self):
        self.ctrl_bar = QWidget()
        self.ctrl_bar.setStyleSheet("background: transparent;")
        ctrl_layout = QHBoxLayout(self.ctrl_bar)
        ctrl_layout.setContentsMargins(6, 2, 0, 2)
        ctrl_layout.setSpacing(8)

        self.indicator = QLabel()
        self.indicator.setFixedSize(24, 24)
        self.indicator.setStyleSheet("""
        background: transparent;
        border: 3px solid #c0392b;
        border-radius: 12px;
        """)
        ctrl_layout.addWidget(self.indicator)

        self.btn_start = QPushButton("▶ Старт")
        self.btn_stop = QPushButton("⏹ Стоп")
        self.btn_restart = QPushButton("🔄 Рестарт")
        for btn in [self.btn_start, self.btn_stop, self.btn_restart]:
            btn.setMinimumHeight(22)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            ctrl_layout.addWidget(btn, stretch=1)

        self.logo_btn = QPushButton()
        self.logo_btn.setFixedSize(48, 48)
        self.logo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo_btn.setFlat(True)
        self.logo_btn.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; }")
        logo_path = BASE_DIR / "assets" / "logo.png"
        if logo_path.exists():
            self.logo_btn.setIcon(QIcon(str(logo_path)))
            self.logo_btn.setIconSize(QSize(48, 48))
        else:
            self.logo_btn.setText("🪙")
        self.logo_btn.setToolTip("Открыть GitHub")
        self.logo_btn.clicked.connect(lambda: webbrowser.open("https://github.com/korbendallas000wt/MH-CONTROL"))
        ctrl_layout.addWidget(self.logo_btn)

        self.status.addPermanentWidget(self.ctrl_bar, stretch=1)
        self.btn_start.clicked.connect(self._mihomo_start)
        self.btn_stop.clicked.connect(self._mihomo_stop)
        self.btn_restart.clicked.connect(self._mihomo_restart)
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self._check_mihomo_status)
        self.status_timer.start(2000)
        self._check_mihomo_status()

    def _run_systemctl(self, action: str):
        import subprocess
        from PyQt6.QtCore import QProcess
        cmd = ["systemctl", "--user", action, "mihomo"]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                self.status.showMessage(f"⚙️ Mihomo {action}-ed", 2000)
                QTimer.singleShot(1000, self._check_mihomo_status)
                return
        except Exception: pass
        self.status.showMessage("⚠️ systemctl недоступен, пробую прямой запуск...", 3000)
        proc = QProcess()
        if action == "start": proc.start("/usr/bin/mihomo", ["-d", str(Path.home() / ".config" / "mihomo")])
        elif action in ("stop", "restart"): proc.start("pkill", ["-x", "mihomo"])
        proc.waitForFinished(3000)
        QTimer.singleShot(1000, self._check_mihomo_status)

    def _check_mihomo_status(self):
        try:
            with socket.create_connection(("127.0.0.1", 9090), timeout=0.5) as _:
                self.indicator.setStyleSheet("background: #27ae60; border: 2px solid #ffdf00; border-radius: 12px;")
                self.btn_start.setEnabled(False)
                self.btn_stop.setEnabled(True)
                self.btn_restart.setEnabled(True)
                return
        except Exception: pass
        self.indicator.setStyleSheet("background: #c0392b; border: 2px solid #ffdf00; border-radius: 12px;")
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.btn_restart.setEnabled(False)

    def _mihomo_start(self): self._run_systemctl("start")
    def _mihomo_stop(self): self._run_systemctl("stop")
    def _mihomo_restart(self): self._run_systemctl("restart")

    def _open_inspector(self, name: str):
        self.tabs.setCurrentWidget(self.inspector)
        self.inspector.load_proxy(name)

    def _return_to_monitor(self):
        self.tabs.setCurrentWidget(self.monitor)

    def closeEvent(self, event):
        self.manager.stop_flag.set()
        self.selector.stop_flag.set()
        self.monitor.stop_flag.set()
        self.inspector.stop_flag.set()
        self.status_timer.stop()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
