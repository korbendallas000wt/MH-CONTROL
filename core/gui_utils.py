#!/usr/bin/env python3
"""
core/gui_utils.py v0.3.0
Общие UI-компоненты для MH-CONTROL.
✅ ColumnFilterDialog — умные числовые диапазоны + приоритетный вывод "—" + поиск.
✅ apply_column_filter — универсальная функция применения фильтров для устранения дублирования.
"""
import math
from PyQt6.QtWidgets import (QDialog, QListWidget, QAbstractItemView,
                             QPushButton, QLabel, QVBoxLayout, QHBoxLayout,
                             QListWidgetItem, QLineEdit)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QIcon
from typing import Union, List, Tuple, Set, Any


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
        # Находим порядок величины и выбираем красивый множитель (1, 2, 5, 10)
        magnitude = 10 ** math.floor(math.log10(raw_step))
        residual = raw_step / magnitude

        if residual <= 1.0: nice_step = 1.0 * magnitude
        elif residual <= 2.0: nice_step = 2.0 * magnitude
        elif residual <= 5.0: nice_step = 5.0 * magnitude
        else: nice_step = 10.0 * magnitude

        # Округляем минимальное и максимальное значения до кратных nice_step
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

            # 1. Сначала добавляем "—" если есть缺失 данные (всегда вверху!)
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

            # 2. Генерируем красивые диапазоны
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
            # Текстовый режим: выносим прочерки в начало, остальное сортируем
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

    def get_selected(self) -> List[Any]: # Возвращает смешанный список: [(min, max), "—", ...]
        result = []
        for i in range(self.list_w.count()):
            item = self.list_w.item(i)
            if not item.isHidden() and item.checkState() == Qt.CheckState.Checked:
                result.append(item.data(Qt.ItemDataRole.UserRole))
        return result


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

    :param raw_val: Исходное значение из базы/таблицы.
    :param allowed_vals: Набор разрешённых значений (может содержать tuple для диапазонов и "—").
    :return: True, если значение проходит фильтр, иначе False.
    """
    # 1. Проверка на пустые/отсутствующие значения
    if raw_val is None or str(raw_val).strip().lower() in ("", "-", "—", "none", "null"):
        return "—" in allowed_vals

    # 2. Проверка на наличие числовых диапазонов в фильтре
    has_ranges = any(isinstance(v, tuple) for v in allowed_vals)
    if has_ranges:
        try:
            num = float(raw_val)
            return any(
                min_v <= num <= max_v
                for min_v, max_v in allowed_vals
                if isinstance(min_v, (int, float)) and isinstance(max_v, (int, float))
            )
        except (ValueError, TypeError):
            return False

    # 3. Прямое сравнение для текстовых/точных значений
    return str(raw_val) in allowed_vals
