#!/usr/bin/env python3
"""
settings_manager.py v1.0.5 (SRP Refactoring)
✅ Полностью переписан под новую модель "массив пар".
✅ 🆕 v1.0.5: Вынесены переиспользуемые компоненты в ядро:
   - PendingChangesHighlighter → core/yaml_preview.py
   - read_widget_value() → core/yaml_preview.py
   - parse_list_of_int() → core/yaml_preview.py
   - create_yaml_preview_widget() → core/yaml_preview.py
   - ClickableGroupBox → core/gui_utils.py
✅ 3-уровневая подсветка YAML: активная секция (жёлтый), изменённое (красный), сохранённое (зелёный).
✅ Синтаксическая подсветка YAML (ключи, строки, числа, булевы, комментарии).
✅ Динамическая UI-Фабрика на основе mihomo_schema.json + active_setting_ids.
✅ Интеграция с SchemaKeySelectorDialog для управления видимыми настройками.
✅ Автоактивация всех ключей, присутствующих в файле.
✅ Виртуальные пары для ключей схемы, отсутствующих в файле.
✅ Левый YAML = ТОЧНОЕ зеркало правой панели (generate_preview_yaml).
"""
import sys
import time
import threading
import requests
from pathlib import Path
from typing import Dict, Any, List, Optional
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QLabel, QSizePolicy,
    QFormLayout, QScrollArea, QMessageBox,
    QComboBox, QCheckBox, QSpinBox, QPlainTextEdit,
    QGridLayout
)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer, QUrl
from PyQt6.QtGui import QClipboard, QDesktopServices

# === 📡 КОНФИГУРАЦИЯ И ПУТИ ===
API_BASE = "http://127.0.0.1:9090"
API_SECRET = ""
HEADERS_API = {"Authorization": f"Bearer {API_SECRET}"} if API_SECRET else {}
BASE_DIR = Path(__file__).resolve().parent
DIR_PROXY = BASE_DIR / "proxy"
DIR_PROXY.mkdir(parents=True, exist_ok=True)
POLL_INTERVAL = 3000  # ms для live-поллинга

# === 🆕 ИМПОРТ ЯДРА ===
from core.schema_manager import load_schema  # 🆕 v2.2.0: схема теперь здесь
from core.config_manager import (
    get_config, validate_config,
    parse_config_to_pairs, generate_yaml_from_pairs, save_config_from_pairs,
    get_keys_for_group,
    generate_preview_yaml,
    _set_nested_value
)
# 🆕 v1.0.5: Переиспользуемые компоненты из ядра
from core.yaml_preview import (
    PendingChangesHighlighter,
    read_widget_value,
    parse_list_of_int,
    create_yaml_preview_widget
)
from core.gui_utils import (
    SchemaKeySelectorDialog,
    ClickableGroupBox  # 🆕 v1.0.5: перенесён из settings_manager.py
)
from core.mihomo_api import MihomoClient


# === 🔧 УТИЛИТЫ ===
def _api_get(endpoint: str) -> dict:
    try:
        r = requests.get(f"{API_BASE}{endpoint}", headers=HEADERS_API, timeout=3)
        r.raise_for_status()
        return r.json()
    except Exception:
        return {}


# === ⚙️ WORKERS ===
class SettingsPoller(QThread):
    """Поллинг GET /configs для live-режима"""
    config_updated = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, stop_flag: threading.Event, interval_ms: int = POLL_INTERVAL):
        super().__init__()
        self.stop_flag = stop_flag
        self.interval_ms = interval_ms

    def run(self):
        while not self.stop_flag.is_set():
            time.sleep(self.interval_ms / 1000)


# === 🖥️ UI + LOGIC ===
class SettingsManagerWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.stop_flag = threading.Event()
        self.poller = None
        self.api_cache = {}

        # Модель "массив пар"
        self.all_pairs: List[Dict] = []
        self.active_pairs: List[Dict] = []
        self.original_config: Dict = {}

        # Подсветка
        self.active_keys: set = set()
        self.modified_keys: set = set()
        self.saved_keys: set = set()
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self._clear_saved_keys)

        # Справочники
        self.schema = load_schema()
        self.schema_by_id: Dict[int, Dict] = {
            item["id"]: item for item in self.schema if "id" in item
        }
        self.pairs_by_key: Dict[str, Dict] = {}
        self.widgets: Dict[str, Any] = {}
        self.sections: Dict[str, QWidget] = {}

        self._init_ui()
        self._start_poller()
        self._load_and_populate()

    def closeEvent(self, event):
        self.stop_flag.set()
        if self.poller and self.poller.isRunning():
            self.poller.wait(500)
        super().closeEvent(event)

    def _init_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        # === TOP BAR ===
        top = QHBoxLayout()
        self.inp = QLineEdit()
        self.inp.setPlaceholderText("🔍 Поиск настройки по имени...")
        top.addWidget(self.inp, stretch=1)
        self.btn_advanced = QPushButton("⚙️ Продвинутые")
        self.btn_advanced.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        top.addWidget(self.btn_advanced)
        lay.addLayout(top)

        # === DUAL-PANEL LAYOUT ===
        panels = QHBoxLayout()
        panels.setSpacing(8)

        # LEFT: YAML Preview
        yaml_container = QWidget()
        yaml_layout = QVBoxLayout(yaml_container)
        yaml_layout.setContentsMargins(0, 0, 0, 0)
        yaml_layout.setSpacing(4)
        yaml_label = QLabel("config.yaml")
        yaml_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        yaml_label.setStyleSheet("font-weight: bold; font-size: 11pt; color: palette(text); padding: 4px 0;")
        yaml_layout.addWidget(yaml_label)
        # 🆕 v1.0.5: Используем фабрику из ядра
        self.yaml_preview = create_yaml_preview_widget()
        yaml_layout.addWidget(self.yaml_preview, stretch=1)

        # RIGHT: Scrollable Editor Area
        settings_container = QWidget()
        settings_layout = QVBoxLayout(settings_container)
        settings_layout.setContentsMargins(0, 0, 0, 0)
        settings_layout.setSpacing(4)
        settings_label = QLabel("Настройки")
        settings_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        settings_label.setStyleSheet("font-weight: bold; font-size: 11pt; color: palette(text); padding: 4px 0;")
        settings_layout.addWidget(settings_label)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_content = QWidget()
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll_layout.setSpacing(12)
        self.scroll_layout.setContentsMargins(12, 12, 12, 12)
        self.scroll_area.setWidget(self.scroll_content)
        settings_layout.addWidget(self.scroll_area, stretch=1)
        # 🆕 v1.0.6: Односторонняя синхронизация прокрутки (правая → левая)
        # Отключаем ручную прокрутку YAML-превью
        self.yaml_preview.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        def _sync_scroll_from_right():
            """Правая панель прокручена → левая повторяет в процентах."""
            right_bar = self.scroll_area.verticalScrollBar()
            left_bar = self.yaml_preview.verticalScrollBar()
            if right_bar.maximum() > 0:
                percent = right_bar.value() / right_bar.maximum()
                left_bar.setValue(int(percent * left_bar.maximum()))

        self.scroll_area.verticalScrollBar().valueChanged.connect(_sync_scroll_from_right)
        panels.addWidget(yaml_container, stretch=1)
        panels.addWidget(settings_container, stretch=2)
        lay.addLayout(panels, stretch=1)

        # === BOTTOM BAR ===
        bot = QHBoxLayout()
        self.btn_search = QPushButton("🔄 Обновить")
        self.btn_working = QPushButton("💾 В YAML")
        self.btn_yaml = QPushButton("🔁 Reload API")
        self.btn_validate = QPushButton("🛡️ Проверить конфиг")
        self.btn_manual_edit = QPushButton("📝 Править вручную")
        for btn in [self.btn_search, self.btn_working, self.btn_yaml, self.btn_validate, self.btn_manual_edit]:
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            bot.addWidget(btn)
        lay.addLayout(bot)

        # === STATUS LABEL ===
        self.lbl = QLabel("🎯 Режим: Локальный config.yaml | v1.0.5")
        self.lbl.setWordWrap(True)
        self.lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        lay.addWidget(self.lbl)

        # === SIGNALS ===
        self.btn_advanced.clicked.connect(self._open_advanced_settings)
        self.btn_search.clicked.connect(self._load_and_populate)
        self.btn_working.clicked.connect(self._save_to_yaml)
        self.btn_yaml.clicked.connect(self._reload_from_api)
        self.btn_validate.clicked.connect(self._validate_current_config)
        self.btn_manual_edit.clicked.connect(self._open_manual_edit)
        self.inp.returnPressed.connect(lambda: self._stub("Поиск"))

    # =========================================================================
    # 📦 ЗАГРУЗКА И ФИЛЬТРАЦИЯ ПАР
    # =========================================================================
    def _load_and_populate(self):
        """Загружает config.yaml, преобразует в пары и строит UI."""
        self.lbl.setText("⏳ Загрузка config.yaml...")
        self.original_config = get_config()
        self.all_pairs = parse_config_to_pairs()
        # 🆕 v1.1.0: Источник истины — config.yaml. Активны только те, что есть в файле.
        self.active_pairs = list(self.all_pairs)
        self.active_keys.clear()
        self.modified_keys.clear()
        self.saved_keys.clear()
        self._filter_active_pairs()
        self._build_dynamic_sections()
        self._update_yaml_preview()
        self._update_unsaved_indicator()
        self.lbl.setText(f"🟢 Готово. Пар в файле: {len(self.all_pairs)}")

    def _filter_active_pairs(self):
        """Сортирует active_pairs и помечает section_marker."""
        self.active_pairs.sort(key=lambda p: p.get("id", 9999))
        for pair in self.active_pairs:
            schema_item = self.schema_by_id.get(pair.get("id"))
            pair["_is_section_marker"] = (
                schema_item is not None and schema_item.get("type") == "section_marker"
            )
        self.pairs_by_key = {p["key"]: p for p in self.active_pairs if "key" in p}

    # =========================================================================
    # 🏗️ ДИНАМИЧЕСКАЯ UI-ФАБРИКА
    # =========================================================================
    def _build_dynamic_sections(self):
        """Строит UI на основе active_pairs и схемы."""
        while self.scroll_layout.count():
            item = self.scroll_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.sections.clear()
        self.widgets.clear()

        groups: Dict[str, List[Dict]] = {}
        for pair in self.active_pairs:
            schema_item = self.schema_by_id.get(pair.get("id"))
            group_name = (schema_item or {}).get("group", "🌐 Основные")
            groups.setdefault(group_name, []).append((pair, schema_item))

        for group_name, items in groups.items():
            grp = ClickableGroupBox(group_name, group_name)
            grp.section_clicked.connect(self._on_section_clicked)

            lay = QGridLayout(grp)
            lay.setContentsMargins(8, 32, 8, 8)
            lay.setSpacing(8)
            lay.setColumnStretch(0, 1)
            lay.setColumnStretch(1, 0)
            lay.setColumnStretch(2, 1)

            row = 0
            for pair, schema_item in items:
                if not schema_item:
                    continue
                key = pair["key"]
                label = schema_item.get("label", key)
                widget_type = schema_item.get("type")
                default_val = schema_item.get("default")
                tooltip = schema_item.get("tooltip", "")
                current_val = pair.get("value", default_val)
                widget = None

                if widget_type == "bool":
                    widget = QCheckBox()
                    widget.setChecked(bool(current_val))
                    widget.stateChanged.connect(
                        lambda state, k=key: self._on_ui_widget_changed(
                            k, state == Qt.CheckState.Checked.value
                        )
                    )
                elif widget_type == "int":
                    widget = QSpinBox()
                    widget.setRange(schema_item.get("min", 0), schema_item.get("max", 65535))
                    widget.setValue(int(current_val) if current_val is not None else 0)
                    widget.valueChanged.connect(
                        lambda val, k=key: self._on_ui_widget_changed(k, val)
                    )
                elif widget_type == "enum":
                    widget = QComboBox()
                    options = schema_item.get("options", [])
                    widget.addItems(options)
                    current_text = str(current_val) if current_val is not None else ""
                    if current_text in options:
                        widget.setCurrentText(current_text)
                    widget.currentTextChanged.connect(
                        lambda text, k=key: self._on_ui_widget_changed(k, text)
                    )
                elif widget_type == "list_of_int":
                    widget = QLineEdit()
                    val_str = ", ".join(str(x) for x in current_val) if isinstance(current_val, list) else (str(current_val) if current_val else "")
                    widget.setText(val_str)
                    widget.setPlaceholderText("443, 8443, 2053")
                    widget.textChanged.connect(
                        lambda text, k=key: self._on_ui_widget_changed(
                            k, parse_list_of_int(text)  # 🆕 v1.0.5: из ядра
                        )
                    )
                elif widget_type in ("string", "list_of_strings"):
                    widget = QLineEdit()
                    if key == "secret":
                        widget.setEchoMode(QLineEdit.EchoMode.Password)
                    if widget_type == "list_of_strings":
                        val_str = ", ".join(str(x) for x in current_val) if isinstance(current_val, list) else (str(current_val) if current_val else "")
                        widget.setText(val_str)
                        widget.textChanged.connect(
                            lambda text, k=key: self._on_ui_widget_changed(
                                k, [s.strip() for s in text.split(",") if s.strip()]
                            )
                        )
                    else:
                        widget.setText(str(current_val) if current_val is not None else "")
                        widget.textChanged.connect(
                            lambda text, k=key: self._on_ui_widget_changed(k, text)
                        )

                if widget:
                    if tooltip:
                        widget.setToolTip(tooltip)
                    lbl = QLabel(f"{label}:")
                    lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    lbl.setStyleSheet("color: palette(text); padding-right: 4px;")
                    lay.addWidget(lbl, row, 0)
                    separator = QWidget()
                    separator.setFixedWidth(1)
                    separator.setStyleSheet("background-color: transparent;")
                    lay.addWidget(separator, row, 1)
                    lay.addWidget(widget, row, 2,
                                  alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                    self.widgets[key] = widget
                    row += 1

            self.sections[group_name] = grp
            self.scroll_layout.addWidget(grp)

    # =========================================================================
    # 🔄 РЕАКТИВНОСТЬ И ПОДСВЕТКА
    # =========================================================================
    def _on_section_clicked(self, group_name: str):
        """При клике на секцию UI подсвечивает соответствующие ключи в YAML."""
        keys = get_keys_for_group(group_name, self.schema)
        self.active_keys = set(keys)
        self._update_highlighter()

    def _on_ui_widget_changed(self, key: str, value: Any):
        """Обрабатывает изменение виджета."""
        if key not in self.widgets:
            return
        self.modified_keys.add(key)
        self.saved_keys.discard(key)
        self._update_yaml_preview()
        self._update_unsaved_indicator()

    def _update_yaml_preview(self):
        """Читает значения НАПРЯМУЮ из виджетов (единый источник истины)."""
        if not self.active_pairs:
            self.yaml_preview.setPlainText("")
            return

        pairs_for_yaml = []
        for pair in self.active_pairs:
            key = pair.get("key")
            widget = self.widgets.get(key)
            schema_item = self.schema_by_id.get(pair.get("id"))
            widget_type = schema_item.get("type") if schema_item else None

            if widget is not None:
                # 🆕 v1.0.5: Используем read_widget_value из ядра
                value = read_widget_value(widget, widget_type)
            else:
                value = pair.get("value")

            pairs_for_yaml.append({
                "key": key,
                "value": value,
                "_is_section_marker": pair.get("_is_section_marker", False)
            })

        # Запоминаем процент прокрутки правой панели ДО перерисовки
        right_bar = self.scroll_area.verticalScrollBar()
        right_percent = (right_bar.value() / right_bar.maximum()) if right_bar.maximum() > 0 else 0.0

        yaml_string = generate_preview_yaml(pairs_for_yaml)
        self.yaml_preview.setPlainText(yaml_string)
        self._update_highlighter()

        # 🆕 Восстанавливаем прокрутку левой панели после setPlainText (который сбрасывает на 0)
        left_bar = self.yaml_preview.verticalScrollBar()
        if left_bar.maximum() > 0:
            left_bar.setValue(int(right_percent * left_bar.maximum()))

    def _update_highlighter(self):
        """Пересоздаёт и применяет QSyntaxHighlighter."""
        self.highlighter = PendingChangesHighlighter(
            self.yaml_preview.document(),
            self.active_keys,
            self.modified_keys,
            self.saved_keys
        )
        doc = self.yaml_preview.document()
        doc.markContentsDirty(0, doc.characterCount())

    def _update_unsaved_indicator(self):
        """Обновляет статус-бар: есть ли несохранённые изменения."""
        if self.modified_keys:
            self.lbl.setText(f"⚠️ Изменено ключей: {len(self.modified_keys)}")
            self.lbl.setStyleSheet("color: #e74c3c; font-weight: bold;")
        else:
            self.lbl.setText("🎯 Режим: Локальный config.yaml | v1.0.5")
            self.lbl.setStyleSheet("color: palette(text); font-size: 13px;")

    def _clear_saved_keys(self):
        """Очищает зелёную подсветку после таймаута."""
        self.saved_keys.clear()
        self._update_highlighter()

    # =========================================================================
    # ⚙️ ПРОДВИНУТЫЕ НАСТРОЙКИ
    # =========================================================================
    def _open_advanced_settings(self):
        """
        Открывает диалог выбора активных настроек.
        🆕 v1.1.0: Работает с config.yaml как источником истины.
        Добавление/удаление ключей происходит в active_pairs (в памяти).
        Физическая запись в config.yaml — при нажатии "💾 В YAML".
        """
        dlg = SchemaKeySelectorDialog(self.schema, self.original_config, self)
        if dlg.exec() == 1:
            new_keys = dlg.get_result_keys()
            current_keys = {p["key"] for p in self.active_pairs}

            # Добавляем новые ключи (с дефолтами из схемы)
            for key in new_keys:
                if key not in current_keys:
                    schema_item = next((s for s in self.schema if s.get("key") == key), None)
                    if schema_item:
                        self.active_pairs.append({
                            "id": schema_item["id"],
                            "key": key,
                            "value": schema_item.get("default"),
                            "group": schema_item.get("group", "")
                        })

            # Удаляем снятые ключи
            new_keys_set = set(new_keys)
            self.active_pairs = [p for p in self.active_pairs if p.get("key") in new_keys_set]

            self._filter_active_pairs()
            self._build_dynamic_sections()
            self._update_yaml_preview()
            self._update_unsaved_indicator()
            self.lbl.setText(f"🟢 Активных настроек: {len(self.active_pairs)}")

    # =========================================================================
    # 💾 СОХРАНЕНИЕ И ДЕЙСТВИЯ
    # =========================================================================
    def _save_to_yaml(self):
        """Синхронное сохранение active_pairs в config.yaml."""
        self.btn_working.setEnabled(False)
        self.lbl.setText("⏳ Сохранение в YAML...")
        QApplication.processEvents()

        try:
            ok, msg = save_config_from_pairs(self.active_pairs, self.original_config)
        except Exception as e:
            ok, msg = False, f"❌ Исключение при сохранении: {e}"

        if ok:
            self.saved_keys.update(self.modified_keys)
            self.modified_keys.clear()
            self._update_yaml_preview()
            self._update_unsaved_indicator()
            self.save_timer.start(2000)

            try:
                api_payload = {}
                for pair in self.active_pairs:
                    if pair.get("_is_section_marker"):
                        continue
                    key = pair.get("key")
                    widget = self.widgets.get(key)
                    schema_item = self.schema_by_id.get(pair.get("id"))
                    widget_type = schema_item.get("type") if schema_item else None
                    if widget is not None:
                        # 🆕 v1.0.5: Используем read_widget_value из ядра
                        value = read_widget_value(widget, widget_type)
                    else:
                        value = pair.get("value")
                    _set_nested_value(api_payload, key, value)
                api_ok, api_msg = MihomoClient.update_config(api_payload)
                if api_ok:
                    final_msg = f"{msg} и {api_msg.lower()}"
                else:
                    final_msg = f"{msg}. ⚠️ {api_msg} (Для некоторых настроек может потребоваться перезапуск Mihomo)"
            except Exception as e:
                final_msg = f"{msg}. ⚠️ Ошибка применения через API: {e}"

            self.lbl.setText(final_msg)
        else:
            self.lbl.setText(msg)

        self.btn_working.setEnabled(True)

    def _open_manual_edit(self):
        from core.config_manager import MIHOMO_CONFIG
        if MIHOMO_CONFIG.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(MIHOMO_CONFIG)))
        else:
            self.lbl.setText(f"⚠️ Файл не найден: {MIHOMO_CONFIG}")

    def _validate_current_config(self):
        config = get_config()
        if not config:
            QMessageBox.critical(self, "Ошибка чтения конфига",
                                 "Файл config.yaml не найден или содержит критические синтаксические ошибки YAML.")
            return
        is_valid, errors = validate_config(config)
        if is_valid:
            QMessageBox.information(self, "Проверка конфига",
                                    "✅ Конфигурация валидна. Ошибок не обнаружено.")
        else:
            QMessageBox.warning(self, "⚠️ Обнаружены ошибки в конфиге", "\n".join(errors))

    def _start_poller(self):
        self.stop_flag.clear()
        self.poller = SettingsPoller(self.stop_flag)
        self.poller.config_updated.connect(self._apply_api_config)
        self.poller.error.connect(lambda e: self.lbl.setText(e))
        self.poller.start()

    def _apply_api_config(self, cfg: dict):
        self.api_cache = cfg

    def _reload_from_api(self):
        """Перезагружает конфиг из Mihomo API."""
        self.lbl.setText("⏳ Запрос конфигурации из Mihomo API...")
        api_config = MihomoClient.get_config()
        if api_config:
            self._load_and_populate()
            self.lbl.setText("✅ Конфигурация успешно перезагружена из Mihomo API")
        else:
            self.lbl.setText("❌ Не удалось получить конфиг из API. Проверьте, запущен ли Mihomo.")

    def _stub(self, action: str):
        self.lbl.setText(f"⏳ Заглушка: {action} — логика в разработке")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = SettingsManagerWidget()
    w.resize(1100, 600)
    w.setWindowTitle("MH-CONTROL Settings v1.0.5 (SRP Refactoring)")
    w.show()
    sys.exit(app.exec())
