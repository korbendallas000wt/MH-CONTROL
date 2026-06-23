#!/usr/bin/env python3
# gui/main_window.py v1.0.9 (Settings Manager Integration)
import sys, webbrowser, subprocess
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QMainWindow, QTabWidget, QStatusBar,
                             QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
                             QSizePolicy, QProgressBar)
from PyQt6.QtCore import Qt, QTimer, QSize, QProcess, QCoreApplication
from PyQt6.QtGui import QPixmap, QIcon, QFont, QMovie

from core.mihomo_api import MihomoClient
from settings_manager import SettingsManagerWidget

BASE_DIR = Path(__file__).resolve().parent

# ============================================================================
# 🚀 SPLASH SCREEN (Экран загрузки)
# ============================================================================
class LoadingSplash(QWidget):
    def __init__(self):
        super().__init__()
        # Делаем окно без рамок и поверх всех окон
        self.setWindowFlags(Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.resize(420, 280)
        self.setStyleSheet("background-color: #1e1e1e; border: 2px solid #2980b9; border-radius: 12px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 30, 30, 30)
        lay.setSpacing(20)

        # Анимация (GIF или запасной вариант)
        self.lbl_gif = QLabel()
        self.lbl_gif.setAlignment(Qt.AlignmentFlag.AlignCenter)
        gif_path = BASE_DIR / "assets" / "loading.gif"
        if gif_path.exists():
            self.movie = QMovie(str(gif_path))
            self.lbl_gif.setMovie(self.movie)
            self.movie.start()
        else:
            self.lbl_gif.setText("🚀")
            self.lbl_gif.setFont(QFont("Arial", 64))
            self.lbl_gif.setStyleSheet("color: #2980b9;")
        lay.addWidget(self.lbl_gif)

        # Текст статуса
        self.lbl_text = QLabel("Запуск MH-CONTROL...\nИнициализация модулей...")
        self.lbl_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_text.setStyleSheet("color: #ecf0f1; font-size: 14pt; font-weight: bold;")
        lay.addWidget(self.lbl_text)

        # Бесконечный прогресс-бар (marquee)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(8)
        self.progress.setStyleSheet("""
            QProgressBar { border: none; border-radius: 4px; background-color: #34495e; }
            QProgressBar::chunk { background-color: #2980b9; border-radius: 4px; }
        """)
        lay.addWidget(self.progress)

    def set_message(self, text: str):
        self.lbl_text.setText(text)
        # КРИТИЧЕСКИ ВАЖНО: обрабатываем события, чтобы ОС не помечала приложение как "Не отвечает"
        QApplication.processEvents()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        from core.path_manager import resolve
        resolve()

        self.setWindowTitle("MH-CONTROL")
        self.resize(1280, 760)
        self._last_tab = 0

        self.tabs = QTabWidget()

        # Импорт модулей
        from proxy_sources import ProxySourcesWidget
        from proxy_selector import ProxySelectorWidget
        from proxy_monitor import ProxyMonitorWidget
        from proxy_inspector import ProxyInspectorWidget

        # Создание экземпляров
        self.sources = ProxySourcesWidget()
        self.selector = ProxySelectorWidget()
        self.monitor = ProxyMonitorWidget()
        self.inspector = ProxyInspectorWidget()
        self.settings = SettingsManagerWidget()

        # ✅ ИСПРАВЛЕННЫЕ ЭМОДЗИ (📡 -> 📊 для Монитора) + НОВАЯ ВКЛАДКА
        self.tabs.addTab(self.sources, "📡 Источники")
        self.tabs.addTab(self.selector, "🎯 Селектор")
        self.tabs.addTab(self.monitor, "📊 Монитор")
        self.tabs.addTab(self.inspector, "🔍 Инспектор")
        self.tabs.addTab(self.settings, "🔧 Конфигуратор")

        self.setCentralWidget(self.tabs)

        # ====================================================================
        # 🛣️ МАРШРУТИЗАЦИЯ СИГНАЛОВ
        # ====================================================================
        # Базовая навигация
        self.monitor.inspect_requested.connect(self._open_inspector)
        self.selector.inspect_requested.connect(self._open_inspector)
        self.inspector.back_requested.connect(self._go_back)

        # Передача данных из Монитора в Селектор
        if hasattr(self.monitor, 'group_nodes_requested'):
            self.monitor.group_nodes_requested.connect(self.selector.load_from_mihomo_group)

        def _route_to_selector_and_switch(proxy_list):
            self.tabs.setCurrentWidget(self.selector)
            self.selector.load_from_active_connections(proxy_list)
        self.monitor.active_proxies_requested.connect(_route_to_selector_and_switch)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("✅ Готово | v1.0.9-dev")

        self._init_mihomo_ctrl()

    def _init_mihomo_ctrl(self):
        self.ctrl_bar = QWidget()
        self.ctrl_bar.setStyleSheet("background: transparent;")
        ctrl_layout = QHBoxLayout(self.ctrl_bar)
        ctrl_layout.setContentsMargins(6, 2, 0, 2)
        ctrl_layout.setSpacing(8)

        self.indicator = QLabel()
        self.indicator.setFixedSize(24, 24)
        self.indicator.setStyleSheet("background: #c0392b; border: 3px solid #ffdf00; border-radius: 12px;")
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
        cmd = ["systemctl", "--user", action, "mihomo"]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                self.status.showMessage(f"⚙️ Mihomo {action}-ed", 2000)
                QTimer.singleShot(1000, self._check_mihomo_status)
                return
        except Exception:
            pass

        self.status.showMessage("⚠️ systemctl недоступен, пробую прямой запуск...", 3000)
        proc = QProcess()
        if action == "start":
            proc.start("/usr/bin/mihomo", ["-d", str(Path.home() / ".config" / "mihomo")])
        elif action in ("stop", "restart"):
            proc.start("pkill", ["-x", "mihomo"])
        proc.waitForFinished(3000)
        QTimer.singleShot(1000, self._check_mihomo_status)

    def _check_mihomo_status(self):
        try:
            ver = MihomoClient.get_version()
            alive = bool(ver and ver.get("version"))
        except Exception:
            alive = False

        if alive:
            self.indicator.setStyleSheet("background: #27ae60; border: 2px solid #ffdf00; border-radius: 12px;")
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self.btn_restart.setEnabled(True)
        else:
            self.indicator.setStyleSheet("background: #c0392b; border: 2px solid #ffdf00; border-radius: 12px;")
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)
            self.btn_restart.setEnabled(False)

    def _mihomo_start(self):
        self._run_systemctl("start")

    def _mihomo_stop(self):
        self._run_systemctl("stop")

    def _mihomo_restart(self):
        self._run_systemctl("restart")

    def _open_inspector(self, name: str):
        self._last_tab = self.tabs.currentIndex()
        self.tabs.setCurrentWidget(self.inspector)
        self.inspector.load_proxy(name)

    def _go_back(self):
        self.tabs.setCurrentIndex(self._last_tab)

    def closeEvent(self, event):
        # Остановка всех фоновых потоков виджетов
        self.sources.stop_flag.set()
        self.selector.stop_flag.set()
        self.monitor.stop_flag.set()
        self.inspector.stop_flag.set()
        self.settings.stop_flag.set()  # ✅ Остановка поллера и воркеров настроек

        self.status_timer.stop()
        event.accept()


if __name__ == "__main__":
    # ✅ КРИТИЧЕСКИ ВАЖНО для WebEngine: до создания QApplication
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

    app = QApplication(sys.argv)

    # 1. Показываем красивый экран загрузки
    splash = LoadingSplash()
    splash.show()
    splash.set_message("Инициализация путей и конфигурации...")

    # 2. Создаем главное окно (здесь происходит чтение записей)
    splash.set_message("Загрузка базы данных прокси...\nПожалуйста, подождите.")
    w = MainWindow()

    # 3. Убираем заставку и показываем приложение
    splash.close()
    w.show()

    sys.exit(app.exec())
