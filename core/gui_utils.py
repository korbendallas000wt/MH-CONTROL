#!/usr/bin/env python3
"""
core/gui_utils.py v0.7.0 (ClickableGroupBox + Pairs Model Integration)
Общие UI-компоненты для MH-CONTROL.
✅ ClickableGroupBox — QGroupBox с сигналом клика и авто-шириной QLineEdit.
✅ ColumnFilterDialog — умные числовые диапазоны + приоритетный вывод "—" + поиск.
✅ apply_column_filter — универсальная функция применения фильтров для устранения дублирования.
✅ SchemaKeySelectorDialog адаптирован под модель "массив пар": принимает pairs и автоматически расставляет галочки по id.
"""
import math
from PyQt6.QtWidgets import (
    QDialog, QListWidget, QAbstractItemView,
    QPushButton, QLabel, QVBoxLayout, QHBoxLayout,
    QListWidgetItem, QLineEdit, QTreeWidget, QTreeWidgetItem,
    QGroupBox, QFormLayout, QPlainTextEdit, QSpinBox,
    QRadioButton, QButtonGroup, QMessageBox
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from typing import Union, List, Tuple, Set, Any, Dict


# ============================================================================
# 🖱️ КЛИКАБЕЛЬНАЯ СЕКЦИЯ (ПЕРЕНОС ИЗ settings_manager.py)
# ============================================================================

class ClickableGroupBox(QGroupBox):
    """
    QGroupBox, который эмитирует сигнал при клике + управляет шириной QLineEdit.
    Используется в settings_manager.py для группировки настроек по секциям.
    ✅ Сигнал section_clicked(str) при клике на заголовок секции.
    ✅ Автоматическая подстройка ширины QLineEdit = 1/3 ширины секции.
    """
    section_clicked = pyqtSignal(str)

    def __init__(self, title: str, section_name: str, parent=None):
        super().__init__(title, parent)
        self.section_name = section_name
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QGroupBox { font-weight: bold; margin-top: 16px; }")

    def mousePressEvent(self, event):
        self.section_clicked.emit(self.section_name)
        super().mousePressEvent(event)

    # Динамическая ширина QLineEdit = 1/3 ширины секции
    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._adjust_lineedits_width)

    def _adjust_lineedits_width(self):
        """Устанавливает всем QLineEdit внутри секции ширину = 1/3 ширины секции."""
        target_width = max(100, int(self.width() / 3))
        for le in self.findChildren(QLineEdit):
            if le.width() != target_width:
                le.setFixedWidth(target_width)


# ============================================================================
# 🔍 ФИЛЬТР КОЛОНОК (ЧИСЛОВЫЕ ДИАПАЗОНЫ + ПОИСК)
# ============================================================================

class ColumnFilterDialog(QDialog):
    def __init__(self, title: str, values: Set[Any], parent=None,
                 is_numeric: bool = False, ranges: int = 5):
        super().__init__(parent)
        self.setWindowTitle(f"Фильтр: {title}")
        self.setModal(True)
        self.resize(320, 400)
        self.reset_requested = False
        self.is_numeric = is_numeric
        self.ranges_config = ranges

        self.list_w = QListWidget()
        self.list_w.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("🔍 Поиск по значениям...")
        self.search_box.textChanged.connect(self._apply_search)

        self._populate_list(values)

        btns = QHBoxLayout()
        self.btn_all = QPushButton("🔘 Всё")
        self.btn_none = QPushButton("⬜ Ничего")
        self.btn_reset = QPushButton("🔄 Сброс")
        self.btn_apply = QPushButton("✅ Применить")
        for b in [self.btn_all, self.btn_none, self.btn_reset, self.btn_apply]:
            btns.addWidget(b)

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Настройте фильтр для: {title}"))
        lay.addWidget(self.search_box)
        lay.addWidget(self.list_w)
        lay.addLayout(btns)

        self.btn_all.clicked.connect(lambda: self._toggle_all(Qt.CheckState.Checked))
        self.btn_none.clicked.connect(lambda: self._toggle_all(Qt.CheckState.Unchecked))
        self.btn_reset.clicked.connect(self._on_reset)
        self.btn_apply.clicked.connect(self.accept)

    def _get_nice_bounds(self, min_val: float, max_val: float, num_ranges: int) -> list:
        """Генерирует 'красивые' границы диапазонов (кратные 1, 2, 5, 10, 50...)."""
        raw_range = max_val - min_val
        if raw_range == 0:
            return [(min_val, max_val)]

        raw_step = raw_range / num_ranges
        magnitude = 10 ** math.floor(math.log10(raw_step))
        residual = raw_step / magnitude
        if residual <= 1.0: nice_step = 1.0 * magnitude
        elif residual <= 2.0: nice_step = 2.0 * magnitude
        elif residual <= 5.0: nice_step = 5.0 * magnitude
        else: nice_step = 10.0 * magnitude

        nice_min = math.floor(min_val / nice_step) * nice_step
        nice_max = math.ceil(max_val / nice_step) * nice_step

        steps = []
        current = nice_min
        while current < nice_max:
            next_val = current + nice_step
            steps.append((current, next_val))
            current = next_val
        return steps

    def _populate_list(self, values: Set[Any]):
        self.list_w.clear()
        if self.is_numeric:
            numeric_vals = []
            has_none = False
            for v in values:
                if v in (None, "", "-", "—", "None", "null"):
                    has_none = True
                else:
                    try:
                        numeric_vals.append(float(v))
                    except (ValueError, TypeError):
                        continue

            if has_none:
                item = QListWidgetItem("— (Нет данных)")
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                item.setData(Qt.ItemDataRole.UserRole, "—")
                self.list_w.addItem(item)

            if not numeric_vals:
                if not has_none:
                    self.list_w.addItem("Нет числовых данных")
                return

            min_val = min(numeric_vals)
            max_val = max(numeric_vals)

            steps = self._get_nice_bounds(min_val, max_val, self.ranges_config)
            for i, (start, end) in enumerate(steps):
                start_fmt = int(start) if start.is_integer() else round(start, 2)
                end_fmt = int(end) if end.is_integer() else round(end, 2)
                if i == len(steps) - 1:
                    label = f"≥ {start_fmt}"
                else:
                    label = f"{start_fmt} – {end_fmt}"
                item = QListWidgetItem(label)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                item.setData(Qt.ItemDataRole.UserRole, (start, end))
                self.list_w.addItem(item)
        else:
            clean_values = [str(x) for x in values if x not in (None, "", "None", "null")]
            dashes = [v for v in clean_values if v in ("—", "-")]
            others = sorted([v for v in clean_values if v not in ("—", "-")])
            for v in dashes + others:
                item = QListWidgetItem(v)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                item.setData(Qt.ItemDataRole.UserRole, v)
                self.list_w.addItem(item)

    def _apply_search(self, text: str):
        text = text.lower()
        for i in range(self.list_w.count()):
            item = self.list_w.item(i)
            val = item.data(Qt.ItemDataRole.UserRole)
            label = item.text().lower()
            if text in label or (isinstance(val, str) and text in val.lower()):
                item.setHidden(False)
            else:
                item.setHidden(True)

    def _on_reset(self):
        self._toggle_all(Qt.CheckState.Checked)
        self.search_box.clear()
        self.reset_requested = True
        self.accept()

    def _toggle_all(self, state: Qt.CheckState):
        for i in range(self.list_w.count()):
            item = self.list_w.item(i)
            if not item.isHidden():
                item.setCheckState(state)

    def get_selected(self) -> List[Any]:
        result = []
        for i in range(self.list_w.count()):
            item = self.list_w.item(i)
            if not item.isHidden() and item.checkState() == Qt.CheckState.Checked:
                result.append(item.data(Qt.ItemDataRole.UserRole))
        return result


# ============================================================================
# 🎬 АНИМАЦИЯ ЯЧЕЕК
# ============================================================================

def animate_test_cell(
    table, row: int, col: int, success: bool, duration_ms: int = 5000,
    icon_idle: Union[str, QIcon] = "🔁", icon_success: Union[str, QIcon] = "✅", icon_error: Union[str, QIcon] = "❌"
):
    item = table.item(row, col)
    if not item: return
    result_icon = icon_success if success else icon_error
    if isinstance(result_icon, QIcon):
        item.setIcon(result_icon)
        item.setText("")
    else:
        item.setText(result_icon)
        item.setIcon(QIcon())
    QTimer.singleShot(duration_ms, lambda r=row, c=col: _reset_test_cell(table, r, c, icon_idle))


def _reset_test_cell(table, row: int, col: int, icon_idle: Union[str, QIcon]):
    item = table.item(row, col)
    if not item: return
    if isinstance(icon_idle, QIcon):
        item.setIcon(icon_idle)
        item.setText("")
    else:
        item.setText(icon_idle)
        item.setIcon(QIcon())


# ============================================================================
# 🆕 УНИВЕРСАЛЬНАЯ ФИЛЬТРАЦИЯ
# ============================================================================

def apply_column_filter(raw_val: Any, allowed_vals: Union[Set[Any], List[Any]]) -> bool:
    """
    Универсальная проверка значения против фильтра.
    Поддерживает диапазоны (min, max) и пропуск отсутствующих значений через "—".
    """
    if raw_val is None or str(raw_val).strip().lower() in ("", "-", "—", "none", "null"):
        return "—" in allowed_vals

    has_ranges = any(isinstance(v, tuple) for v in allowed_vals)
    if has_ranges:
        try:
            num = float(raw_val)
        except (ValueError, TypeError):
            return False
        for v in allowed_vals:
            if isinstance(v, tuple) and len(v) == 2:
                lo, hi = v
                if isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo <= num <= hi:
                    return True
        return False

    return str(raw_val) in allowed_vals


# ============================================================================
# 🆕 ВЫБОР АКТИВНЫХ КЛЮЧЕЙ НАСТРОЕК (SCHEMA KEY SELECTOR) - PAIRS MODEL
# ============================================================================

class SchemaKeySelectorDialog(QDialog):
    """
    Чистый UI-компонент для управления списком активных ключей конфигурации.
    🆕 v0.8.0: Работает с config.yaml напрямую.
    Галочки расставляются по наличию ключа в current_config (источник истины).
    Возвращает список ключей через get_result_keys().
    """
    def __init__(self, schema: list, current_config: Dict, parent=None):
        super().__init__(parent)
        self.schema = schema
        self.current_config = current_config
        self.result_keys = []
        self.setWindowTitle("Выбор активных настроек")
        self.resize(450, 550)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("🔍 Поиск по названию или ключу...")
        self.search_box.textChanged.connect(self._apply_search)
        lay.addWidget(self.search_box)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        lay.addWidget(self.tree)

        btns = QHBoxLayout()
        self.btn_apply = QPushButton("✅ Применить")
        self.btn_cancel = QPushButton("❌ Отмена")
        btns.addWidget(self.btn_apply)
        btns.addWidget(self.btn_cancel)
        lay.addLayout(btns)

        self.btn_apply.clicked.connect(self._apply_and_accept)
        self.btn_cancel.clicked.connect(self.reject)

        # 🆕 v0.8.0: Определяем активные ключи по наличию в config.yaml
        self.current_active_keys = set()
        for item in schema:
            key_path = item.get("key")
            if not key_path:
                continue
            # Проверяем наличие ключа в current_config через точечный путь
            if self._key_exists_in_config(key_path):
                self.current_active_keys.add(key_path)

        self._build_tree()

    def _key_exists_in_config(self, key_path: str) -> bool:
        """
        Проверяет наличие ключа в current_config по точечному пути.
        Например: "tun.enable" → current_config["tun"]["enable"]
        """
        keys = key_path.split('.')
        current = self.current_config
        for k in keys:
            if isinstance(current, dict) and k in current:
                current = current[k]
            else:
                return False
        return True

    def _build_tree(self):
        """
        Строит дерево с группировкой по секциям и чекбоксами на основе config.yaml.
        🆕 v0.8.1: Секции свёрнуты по умолчанию. Section_marker пропускаются (не чекбоксы).
        """
        self.tree.clear()
        groups = {}
        for item in self.schema:
            # 🆕 v0.8.1: Пропускаем section_marker на уровне группировки
            if item.get("type") == "section_marker":
                continue
            g = item.get("group", "🌐 Основные")
            if g not in groups:
                groups[g] = []
            groups[g].append(item)

        for group_name, items in groups.items():
            # 🆕 v0.8.1: Пропускаем пустые группы (если все item'ы были section_marker)
            if not items:
                continue

            parent = QTreeWidgetItem(self.tree, [group_name])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            parent.setExpanded(False)  # 🆕 v0.8.1: Свёрнуты по умолчанию

            for item in items:
                child = QTreeWidgetItem(parent, [item.get("label", item.get("key"))])
                child.setData(0, Qt.ItemDataRole.UserRole, {
                    "id": item.get("id"),
                    "key": item.get("key", "")
                })
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                # 🆕 v0.8.0: Галочка по наличию ключа в config.yaml
                if item.get("key") in self.current_active_keys:
                    child.setCheckState(0, Qt.CheckState.Checked)
                else:
                    child.setCheckState(0, Qt.CheckState.Unchecked)

    def _apply_search(self, text: str):
        text = text.lower().strip()
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            parent_visible = False
            for j in range(parent.childCount()):
                child = parent.child(j)
                label = child.text(0).lower()
                user_data = child.data(0, Qt.ItemDataRole.UserRole)
                key = user_data.get("key", "").lower() if isinstance(user_data, dict) else ""
                if not text or text in label or text in key:
                    child.setHidden(False)
                    parent_visible = True
                else:
                    child.setHidden(True)
            parent.setHidden(not parent_visible)

    def _apply_and_accept(self):
        self.result_keys = []
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            for j in range(parent.childCount()):
                child = parent.child(j)
                if child.checkState(0) == Qt.CheckState.Checked:
                    user_data = child.data(0, Qt.ItemDataRole.UserRole)
                    if isinstance(user_data, dict) and "key" in user_data:
                        self.result_keys.append(user_data["key"])
        self.accept()

    def get_result_keys(self) -> list:
        """Возвращает список ключей (строк), выбранных пользователем."""
        return self.result_keys


# ============================================================================
# 🆕 v0.7.0: ДИАЛОГ СОЗДАНИЯ ПРЕСЕТА (PRESET BUILDER)
# ============================================================================

class PresetBuilderDialog(QDialog):
    """
    🆕 v0.7.0: Диалог создания пресета выборки нод.
    Собирает текущие фильтры Селектора и формирует JSON-пресет для preset_manager.

    Входные параметры:
    - column_filters: dict {col_idx: set/list} — текущие фильтры Селектора
    - selected_rows: int — количество выделенных строк (для дефолта диапазона)
    - parent: QWidget

    Возвращает:
    - get_result() → dict с полным пресетом (после accept())
    """

    # Маппинг индексов колонок Селектора → ключей filter_cfg
    _COL_TO_FILTER_KEY = {
        0: "status",        # Статус
        2: "type",          # Тип
        3: "geo_country",   # Страна
        8: "latency_range", # Пинг (числовой диапазон)
        9: "avg_latency_range",  # Средний пинг
        10: "provider",     # Источник
    }

    def __init__(self, column_filters: dict, selected_rows: int, parent=None):
        super().__init__(parent)
        self.column_filters = column_filters or {}
        self.selected_rows = max(0, selected_rows)
        self.result_preset = None

        self.setWindowTitle("📐 Создание пресета выборки")
        self.resize(520, 620)
        self.setModal(True)

        self._init_ui()
        self._populate_from_filters()
        self._connect_signals()

    def _init_ui(self):
        """Инициализация UI-компонентов."""
        from PyQt6.QtWidgets import (
            QVBoxLayout, QFormLayout, QLineEdit, QPlainTextEdit,
            QSpinBox, QRadioButton, QButtonGroup, QDialogButtonBox
        )
        from PyQt6.QtCore import Qt

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # === Блок 1: Основные поля ===
        grp_main = QGroupBox("📝 Основные параметры")
        grp_main.setStyleSheet("QGroupBox { font-weight: bold; margin-top: 8px; padding-top: 16px; }")
        form = QFormLayout(grp_main)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.inp_name = QLineEdit()
        self.inp_name.setPlaceholderText("Автогенерируется из фильтров...")
        self.inp_name.setToolTip("Имя пресета (без расширения). Допустимы: a-z, 0-9, _, -")
        form.addRow("Имя пресета:", self.inp_name)

        self.inp_desc = QLineEdit()
        self.inp_desc.setPlaceholderText("Опциональное описание...")
        form.addRow("Описание:", self.inp_desc)

        lay.addWidget(grp_main)

        # === Блок 2: Текущие фильтры (read-only) ===
        grp_filters = QGroupBox("🔍 Текущие фильтры (автоматически)")
        grp_filters.setStyleSheet("QGroupBox { font-weight: bold; margin-top: 8px; padding-top: 16px; }")
        filters_lay = QVBoxLayout(grp_filters)

        self.txt_filters = QPlainTextEdit()
        self.txt_filters.setReadOnly(True)
        self.txt_filters.setMaximumHeight(100)
        self.txt_filters.setStyleSheet("QPlainTextEdit { background: #2b2b2b; color: #a9b7c6; font-family: Consolas; }")
        filters_lay.addWidget(self.txt_filters)

        lay.addWidget(grp_filters)

        # === Блок 3: Диапазон строк ===
        grp_range = QGroupBox("📊 Диапазон строк (после сортировки)")
        grp_range.setStyleSheet("QGroupBox { font-weight: bold; margin-top: 8px; padding-top: 16px; }")
        range_form = QFormLayout(grp_range)

        default_end = max(10, self.selected_rows) if self.selected_rows > 0 else 10

        self.spn_start = QSpinBox()
        self.spn_start.setRange(0, 999999)
        self.spn_start.setValue(0)
        self.spn_start.setToolTip("Начальный индекс (0 = первая строка)")
        range_form.addRow("Start:", self.spn_start)

        self.spn_end = QSpinBox()
        self.spn_end.setRange(1, 999999)
        self.spn_end.setValue(default_end)
        self.spn_end.setToolTip("Конечный индекс (не включительно). 10 = первые 10 строк")
        range_form.addRow("End:", self.spn_end)

        lay.addWidget(grp_range)

        # === Блок 4: Назначение ===
        grp_purpose = QGroupBox("🎯 Назначение пресета")
        grp_purpose.setStyleSheet("QGroupBox { font-weight: bold; margin-top: 8px; padding-top: 16px; }")
        purpose_lay = QVBoxLayout(grp_purpose)

        self.radio_selector = QRadioButton("🔍 Только для выборки (показать в Селекторе)")
        self.radio_selector.setChecked(True)
        self.radio_provider = QRadioButton("📦 Для создания провайдера (дополнительные настройки)")

        self.purpose_group = QButtonGroup(self)
        self.purpose_group.addButton(self.radio_selector, 1)
        self.purpose_group.addButton(self.radio_provider, 2)

        purpose_lay.addWidget(self.radio_selector)
        purpose_lay.addWidget(self.radio_provider)

        lay.addWidget(grp_purpose)

        # === Блок 5: Опции провайдера (скрыт по умолчанию) ===
        self.grp_provider_opts = QGroupBox("⚙️ Опции провайдера")
        self.grp_provider_opts.setStyleSheet("QGroupBox { font-weight: bold; margin-top: 8px; padding-top: 16px; }")
        self.grp_provider_opts.setVisible(False)  # Скрыт по умолчанию
        prov_form = QFormLayout(self.grp_provider_opts)

        self.inp_provider_name = QLineEdit()
        self.inp_provider_name.setPlaceholderText("Совпадает с именем пресета")
        self.inp_provider_name.setToolTip("Имя провайдера в config.yaml (латиница, _, -)")
        prov_form.addRow("Имя провайдера:", self.inp_provider_name)

        self.inp_hc_url = QLineEdit()
        self.inp_hc_url.setText("http://www.gstatic.com/generate_204")
        self.inp_hc_url.setToolTip("URL для health-check запросов")
        prov_form.addRow("Health-check URL:", self.inp_hc_url)

        self.spn_hc_interval = QSpinBox()
        self.spn_hc_interval.setRange(0, 86400)
        self.spn_hc_interval.setValue(300)
        self.spn_hc_interval.setSuffix(" сек")
        self.spn_hc_interval.setToolTip("Интервал health-check (0 = отключить)")
        prov_form.addRow("Интервал HC:", self.spn_hc_interval)

        lay.addWidget(self.grp_provider_opts)

        # === Кнопки ===
        self.btn_save = QPushButton("💾 Сохранить")
        self.btn_apply = QPushButton("✅ Применить и закрыть")
        self.btn_cancel = QPushButton("❌ Отмена")

        for btn in [self.btn_save, self.btn_apply, self.btn_cancel]:
            btn.setMinimumHeight(32)

        btn_lay = QHBoxLayout()
        btn_lay.addWidget(self.btn_save)
        btn_lay.addWidget(self.btn_apply)
        btn_lay.addWidget(self.btn_cancel)
        lay.addLayout(btn_lay)

    def _connect_signals(self):
        """Подключение сигналов."""
        self.radio_selector.toggled.connect(self._on_purpose_changed)
        self.btn_save.clicked.connect(self._on_save)
        self.btn_apply.clicked.connect(self._on_apply)
        self.btn_cancel.clicked.connect(self.reject)
        self.inp_name.textChanged.connect(self._sync_provider_name)

    def _on_purpose_changed(self, is_selector: bool):
        """Показ/скрытие блока опций провайдера."""
        self.grp_provider_opts.setVisible(not is_selector)

    def _sync_provider_name(self, text: str):
        """Синхронизация имени провайдера с именем пресета (если поле пустое)."""
        if not self.inp_provider_name.text():
            self.inp_provider_name.setPlaceholderText(text or "Совпадает с именем пресета")

    def _populate_from_filters(self):
        """Заполнение UI из текущих column_filters."""
        # 1. Конвертация column_filters → filter_cfg
        filter_cfg = self._convert_filters_to_cfg()

        # 2. Генерация имени пресета
        try:
            from core.preset_manager import generate_preset_filename
            suggested_name = generate_preset_filename(filter_cfg)
        except Exception:
            suggested_name = f"preset_{len(self.column_filters)}filters"

        self.inp_name.setText(suggested_name)

        # 3. Формирование читаемого текста фильтров
        self.txt_filters.setPlainText(self._format_filters_text())

        # 4. Установка диапазона строк
        if self.selected_rows > 0:
            self.spn_end.setValue(self.selected_rows)

    def _convert_filters_to_cfg(self) -> dict:
        """
        Конвертация column_filters (UI) → filter_cfg (preset_manager).
        Поддерживает текстовые списки и числовые диапазоны.
        """
        cfg = {}

        for col_idx, values in self.column_filters.items():
            key = self._COL_TO_FILTER_KEY.get(col_idx)
            if not key:
                continue

            # Числовые диапазоны (latency_range, avg_latency_range)
            if key in ("latency_range", "avg_latency_range"):
                min_val, max_val = self._extract_numeric_bounds(values)
                if min_val is not None and max_val is not None:
                    cfg[key] = [min_val, max_val]
                continue

            # Текстовые списки (status, type, geo_country, provider)
            clean_values = self._extract_text_values(values)
            if clean_values:
                cfg[key] = clean_values

        return cfg

    def _extract_numeric_bounds(self, values) -> tuple:
        """Извлекает общие min/max из списка кортежей (диапазонов)."""
        min_val = float('inf')
        max_val = float('-inf')

        for v in values:
            if isinstance(v, (tuple, list)) and len(v) == 2:
                try:
                    a, b = float(v[0]), float(v[1])
                    min_val = min(min_val, a)
                    max_val = max(max_val, b)
                except (ValueError, TypeError):
                    continue

        if min_val == float('inf') or max_val == float('-inf'):
            return None, None
        return int(min_val), int(max_val)

    def _extract_text_values(self, values) -> list:
        """Извлекает текстовые значения, исключая плейсхолдеры."""
        result = []
        for v in values:
            if isinstance(v, str) and v not in ("—", "-", "None", "null", ""):
                result.append(v)
        return result

    def _format_filters_text(self) -> str:
        """Формирует читаемое представление текущих фильтров."""
        if not self.column_filters:
            return "⚠️ Фильтры не заданы. Пресет будет применяться ко всем нодам."

        lines = []
        col_names = {
            0: "Статус", 2: "Тип", 3: "Страна", 4: "Город",
            5: "Регион", 6: "Организация", 7: "ASN",
            8: "Пинг", 9: "Средний пинг", 10: "Источник",
            11: "Стек", 12: "Опции", 13: "Порт", 14: "IPv4", 15: "Дата"
        }

        for col_idx, values in sorted(self.column_filters.items()):
            name = col_names.get(col_idx, f"Колонка {col_idx}")

            # Числовые диапазоны
            if any(isinstance(v, (tuple, list)) for v in values):
                ranges = []
                for v in values:
                    if isinstance(v, (tuple, list)) and len(v) == 2:
                        ranges.append(f"{v[0]}-{v[1]}")
                lines.append(f"• {name}: {', '.join(ranges)}")
            else:
                # Текстовые значения (показываем максимум 5)
                clean = [str(v) for v in values if v not in ("—", "-", None)]
                if len(clean) > 5:
                    preview = ", ".join(clean[:5]) + f" ... (+{len(clean)-5})"
                else:
                    preview = ", ".join(clean)
                lines.append(f"• {name}: {preview}")

        return "\n".join(lines)

    def _collect_preset(self) -> dict:
        """Собирает полный dict пресета из UI."""
        filter_cfg = self._convert_filters_to_cfg()

        preset = {
            "name": self.inp_name.text().strip(),
            "description": self.inp_desc.text().strip(),
            "filter_cfg": filter_cfg,
            "row_range": [self.spn_start.value(), self.spn_end.value()],
            "purpose": "provider" if self.radio_provider.isChecked() else "selector",
        }

        # Добавляем опции провайдера, если выбрано
        if preset["purpose"] == "provider":
            provider_name = self.inp_provider_name.text().strip() or preset["name"]
            preset["provider_options"] = {
                "create_provider": True,
                "provider_name": provider_name,
                "health_check_url": self.inp_hc_url.text().strip(),
                "health_check_interval": self.spn_hc_interval.value(),
            }

        return preset

    def _on_save(self):
        """Обработчик кнопки '💾 Сохранить'."""
        preset = self._collect_preset()

        # Валидация
        try:
            from core.preset_manager import validate_preset, save_preset
        except ImportError:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Ошибка", "❌ Не удалось загрузить preset_manager")
            return

        is_valid, errors = validate_preset(preset)
        if not is_valid:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, "⚠️ Ошибки валидации",
                "Исправьте ошибки перед сохранением:\n\n• " + "\n• ".join(errors)
            )
            return

        # Сохранение
        ok, msg = save_preset(preset)
        if not ok:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "❌ Ошибка сохранения", msg)
            return

        self.result_preset = preset
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(self, "✅ Готово", f"{msg}\n\nФайл: Sources/presets/{preset['name']}.json")
        self.accept()

    def _on_apply(self):
        """Обработчик кнопки '✅ Применить и закрыть'."""
        preset = self._collect_preset()

        try:
            from core.preset_manager import validate_preset, save_preset, apply_preset
        except ImportError:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Ошибка", "❌ Не удалось загрузить preset_manager")
            return

        is_valid, errors = validate_preset(preset)
        if not is_valid:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self, "⚠️ Ошибки валидации",
                "Исправьте ошибки:\n\n• " + "\n• ".join(errors)
            )
            return

        ok, msg = save_preset(preset)
        if not ok:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "❌ Ошибка сохранения", msg)
            return

        # Применение (пока просто уведомление — интеграция с таблицей в следующем шаге)
        slugs = apply_preset(preset["name"])

        self.result_preset = preset
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(
            self, "✅ Пресет применён",
            f"{msg}\n\n🎯 Нод по пресету: {len(slugs)}\n\n"
            f"⚠️ Интеграция с таблицей Селектора — в следующем шаге."
        )
        self.accept()

    def get_result(self) -> dict:
        """Возвращает сохранённый пресет (после accept())."""
        return self.result_preset
