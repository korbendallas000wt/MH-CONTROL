#!/usr/bin/env python3
"""
core/gui_utils.py v0.1.0
Общие UI-компоненты для MH-CONTROL.
✅ ColumnFilterDialog — универсальный диалог фильтрации колонок таблицы.
"""
from PyQt6.QtWidgets import (QDialog, QListWidget, QAbstractItemView,
                             QPushButton, QLabel, QVBoxLayout, QHBoxLayout, QListWidgetItem)
from PyQt6.QtCore import Qt

class ColumnFilterDialog(QDialog):
    def __init__(self, title: str, values: set, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Фильтр: {title}")
        self.setModal(True)
        self.resize(320, 400)

        self.list_w = QListWidget()
        self.list_w.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for v in sorted(values):
            item = QListWidgetItem(str(v))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list_w.addItem(item)

        btns = QHBoxLayout()
        self.btn_all = QPushButton("🔘 Всё")
        self.btn_none = QPushButton("⬜ Ничего")
        self.btn_apply = QPushButton("✅ Применить")
        self.btn_cancel = QPushButton("❌ Отмена")
        for b in [self.btn_all, self.btn_none, self.btn_apply, self.btn_cancel]:
            btns.addWidget(b)

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Отметьте значения для отображения:"))
        lay.addWidget(self.list_w)
        lay.addLayout(btns)

        self.btn_all.clicked.connect(lambda: self._toggle_all(Qt.CheckState.Checked))
        self.btn_none.clicked.connect(lambda: self._toggle_all(Qt.CheckState.Unchecked))
        self.btn_apply.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)

    def _toggle_all(self, state: Qt.CheckState):
        for i in range(self.list_w.count()):
            self.list_w.item(i).setCheckState(state)

    def get_selected(self) -> set:
        return {
            self.list_w.item(i).text()
            for i in range(self.list_w.count())
            if self.list_w.item(i).checkState() == Qt.CheckState.Checked
        }
