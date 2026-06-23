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
    QGroupBox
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
            return any(
                min_v <= num <= max_v
                for min_v, max_val in allowed_vals
                if isinstance(min_v, (int, float)) and isinstance(max_val, (int, float))
            )
        except (ValueError, TypeError):
            return False

    return str(raw_val) in allowed_vals


# ============================================================================
# 🆕 ВЫБОР АКТИВНЫХ КЛЮЧЕЙ НАСТРОЕК (SCHEMA KEY SELECTOR) - PAIRS MODEL
# ============================================================================

class SchemaKeySelectorDialog(QDialog):
    """
    Чистый UI-компонент для управления списком активных ключей конфигурации.
    Работает в модели "массив пар": принимает schema и pairs (результат parse_config_to_pairs),
    автоматически извлекает активные id из пар и позволяет пользователю изменить выбор.
    НЕ работает с файлами напрямую — только возвращает результат через get_result_ids().
    """

    def __init__(self, schema: list, pairs: List[Dict], parent=None):
        super().__init__(parent)
        self.schema = schema
        self.current_active_ids = {p["id"] for p in pairs if "id" in p}
        self.result_ids = []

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
        self._build_tree()

    def _build_tree(self):
        """Строит дерево с группировкой по секциям и чекбоксами на основе извлечённых ID."""
        self.tree.clear()
        groups = {}
        for item in self.schema:
            g = item.get("group", "🌐 Основные")
            if g not in groups:
                groups[g] = []
            groups[g].append(item)

        for group_name, items in groups.items():
            parent = QTreeWidgetItem(self.tree, [group_name])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            parent.setExpanded(True)

            for item in items:
                child = QTreeWidgetItem(parent, [item.get("label", item.get("key"))])
                child.setData(0, Qt.ItemDataRole.UserRole, {
                    "id": item.get("id"),
                    "key": item.get("key", "")
                })
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                if item.get("id") in self.current_active_ids:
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
        self.result_ids = []
        for i in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(i)
            for j in range(parent.childCount()):
                child = parent.child(j)
                if child.checkState(0) == Qt.CheckState.Checked:
                    user_data = child.data(0, Qt.ItemDataRole.UserRole)
                    if isinstance(user_data, dict) and "id" in user_data:
                        self.result_ids.append(user_data["id"])
        self.accept()

    def get_result_ids(self) -> list:
        return self.result_ids
