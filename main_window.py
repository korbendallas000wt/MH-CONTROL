# gui/main_window.py (~85 строк)
import sys
from pathlib import Path
from PyQt6.QtWidgets import QApplication, QMainWindow, QTabWidget, QStatusBar, QMessageBox
from PyQt6.QtCore import QThread, pyqtSignal

# Импорт готовых модулей (логика остаётся в своих файлах!)
from proxy_manager import ProxyManagerWidget
from proxy_selector import ProxySelectorWidget
from proxy_inspector import ProxyInspectorWidget

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MH-CONTROL")
        self.resize(1280, 760)

        # 📑 Вкладки
        self.tabs = QTabWidget()
        self.manager = ProxyManagerWidget()
        self.selector = ProxySelectorWidget()
        self.inspector = ProxyInspectorWidget()

        self.tabs.addTab(self.manager, "📡 Менеджер")
        self.tabs.addTab(self.selector, "🎯 Селектор")
        self.tabs.addTab(self.inspector, "🔍 Инспектор")
        self.setCentralWidget(self.tabs)

        # 📊 Статусбар
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("✅ Готово | v1.0.0-dev")

        # 🔗 Кросс-таб шина (пример: обновление после работы селектора)
        # self.selector.finished.connect(lambda: self.status.showMessage("🔄 Селектор завершил проверку"))
        # Сюда же потом подключишь settings_manager, логгер и т.д.

    def closeEvent(self, event):
        # Гарантированная остановка всех потоков при выходе
        self.manager.stop_flag.set()
        self.selector.stop_flag.set()
        self.inspector.stop_flag.set()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    # app.setStyle("Fusion")  # ← УДАЛИТЬ или ЗАКОММЕНТИРОВАТЬ
    # Если вдруг система не подхватит нативный стиль, раскомментируй строку ниже:
    # app.setStyle("Breeze")

    w = MainWindow()
    w.show()
    sys.exit(app.exec())
