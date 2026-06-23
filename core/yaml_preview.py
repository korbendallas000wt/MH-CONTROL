#!/usr/bin/env python3
"""
core/yaml_preview.py v1.1.0 (Simplified Palette + URL Fix)
Переиспользуемые компоненты для YAML-превью и редактирования.
✅ 🆕 v1.1.0: Упрощённая палитра (ключи/значения/булевы/разделители)
✅ 🆕 v1.1.0: Фикс парсинга URL (ищем ': ' вместо просто ':')
✅ PendingChangesHighlighter — 3-уровневая подсветка (active/modified/saved)
✅ read_widget_value() — универсальный ридер значений из виджетов
✅ parse_list_of_int() — парсер строки в список int
✅ create_yaml_preview_widget() — фабрика настроенного QPlainTextEdit

Используется в:
- settings_manager.py (конфигуратор)
- subscription_builder.py (конструктор подписок) — в будущем
"""
import re
from typing import Any, List, Optional

from PyQt6.QtWidgets import (
    QPlainTextEdit, QCheckBox, QSpinBox, QComboBox, QLineEdit
)
from PyQt6.QtGui import (
    QFont, QTextCharFormat, QColor, QSyntaxHighlighter
)


# ============================================================================
# 🎨 ПОДСВЕТКА YAML
# ============================================================================

class PendingChangesHighlighter(QSyntaxHighlighter):
    """
    3-уровневая подсветка YAML с упрощённой палитрой:
    - active (оранжевый #f39c12) — ключи активной секции + родительские узлы
    - modified (красный #e74c3c) — изменённые ключи
    - saved (зелёный #2ecc71) — сохранённые ключи
    + синтаксическая подсветка:
      - ключи: фиолетовый #8e44ad
      - значения: голубой #3498db
      - булевы: true → зелёный #27ae60, false → красный #c0392b
      - разделители (: и -): жёлтый #f1c40f
      - комментарии: серый #7f8c8d

    Приоритет: saved > modified > active > синтаксис.
    Работает с ПОЛНЫМИ путями ключей (tun.enable, dns.enable),
    восстанавливает путь по отступам YAML.

    🆕 v1.1.0: Ищет ': ' (двоеточие + пробел) вместо просто ':',
    чтобы корректно обрабатывать URL (https://...) в значениях.
    """

    def __init__(self, parent, active_keys: set, modified_keys: set, saved_keys: set):
        super().__init__(parent)
        self.active_keys = active_keys
        self.modified_keys = modified_keys
        self.saved_keys = saved_keys

        # 🆕 v1.1.0: Упрощённая синтаксическая палитра
        self.key_format = QTextCharFormat()
        self.key_format.setForeground(QColor("#8e44ad"))  # Фиолетовый
        self.key_format.setFontWeight(QFont.Weight.Bold)

        self.value_format = QTextCharFormat()
        self.value_format.setForeground(QColor("#3498db"))  # Голубой (всё значение)

        self.true_format = QTextCharFormat()
        self.true_format.setForeground(QColor("#27ae60"))  # Зелёный для true
        self.true_format.setFontWeight(QFont.Weight.Bold)

        self.false_format = QTextCharFormat()
        self.false_format.setForeground(QColor("#c0392b"))  # Красный для false
        self.false_format.setFontWeight(QFont.Weight.Bold)

        self.separator_format = QTextCharFormat()
        self.separator_format.setForeground(QColor("#f1c40f"))  # Жёлтый для : и -
        self.separator_format.setFontWeight(QFont.Weight.Bold)

        self.comment_format = QTextCharFormat()
        self.comment_format.setForeground(QColor("#7f8c8d"))  # Серый
        self.comment_format.setFontItalic(True)

        # Форматы статусов
        self.saved_format = QTextCharFormat()
        self.saved_format.setForeground(QColor("#2ecc71"))  # Зелёный
        self.saved_format.setFontWeight(QFont.Weight.Bold)

        self.modified_format = QTextCharFormat()
        self.modified_format.setForeground(QColor("#e74c3c"))  # Красный
        self.modified_format.setFontWeight(QFont.Weight.Bold)

        self.active_format = QTextCharFormat()
        self.active_format.setForeground(QColor("#f39c12"))  # Оранжевый
        self.active_format.setFontWeight(QFont.Weight.Bold)

        # 🆕 v1.1.0: Regex для булевых значений (true/false)
        self.bool_pattern = re.compile(r'\b(true|false)\b')

    def _apply_syntax_to_value(self, value_text: str, offset: int):
        """
        Применяет синтаксическую подсветку к значению (части после ': ').
        🆕 v1.1.0: Упрощено — всё значение голубое, кроме булевых.
        """
        # Сначала применяем базовый цвет ко всему значению
        self.setFormat(offset, len(value_text), self.value_format)

        # Затем перекрываем булевы (true/false)
        for match in self.bool_pattern.finditer(value_text):
            bool_val = match.group(1)
            fmt = self.true_format if bool_val == "true" else self.false_format
            self.setFormat(offset + match.start(), match.end() - match.start(), fmt)

    def _reconstruct_full_path(self) -> str:
        """
        Восстанавливает полный путь ключа по отступам YAML.
        Идёт назад по документу, собирая родителей по убыванию отступа.
        """
        doc = self.document()
        current_block = doc.findBlockByNumber(self.currentBlock().blockNumber())
        current_text = current_block.text()

        current_indent = len(current_text) - len(current_text.lstrip())
        current_key = current_text.lstrip().split(':')[0].strip()

        path_parts = [current_key]
        block = current_block.previous()

        while block.isValid():
            text = block.text()
            if not text.strip() or text.lstrip().startswith('#'):
                block = block.previous()
                continue
            indent = len(text) - len(text.lstrip())
            if indent < current_indent:
                parent_key = text.lstrip().split(':')[0].strip()
                path_parts.insert(0, parent_key)
                current_indent = indent
            block = block.previous()

        return ".".join(path_parts)

    def highlightBlock(self, text: str):
        stripped = text.strip()
        if not stripped:
            return

        # Комментарии — целиком серым
        if stripped.startswith('#'):
            self.setFormat(0, len(text), self.comment_format)
            return

        # 🆕 v1.1.2: Ищем первое вхождение ':' в строке
        colon_idx = text.find(':')

        # Если ':' не найдено — это элемент списка или продолжение значения
        if colon_idx == -1:
            # Проверяем на '- ' (элемент списка)
            if stripped.startswith('- '):
                dash_idx = text.find('-')
                self.setFormat(dash_idx, 1, self.separator_format)
                self._apply_syntax_to_value(text[dash_idx + 1:], dash_idx + 1)
            else:
                # Просто значение без ключа
                self._apply_syntax_to_value(text, 0)
            return

        # 🆕 v1.1.2: Проверяем, является ли это ключом
        # Ключ, если:
        # 1. После ':' идёт пробел (ключ со значением)
        # 2. ИЛИ ':' — последний символ в строке (ключ без значения)
        is_key = False
        if colon_idx + 1 == len(text):
            # ':' в конце строки
            is_key = True
        elif colon_idx + 1 < len(text) and text[colon_idx + 1] == ' ':
            # После ':' пробел
            is_key = True

        # Если это не ключ (например, URL 'https://...') — обрабатываем как значение
        if not is_key:
            # Проверяем на '- ' перед URL
            if stripped.startswith('- '):
                dash_idx = text.find('-')
                self.setFormat(dash_idx, 1, self.separator_format)
                self._apply_syntax_to_value(text[dash_idx + 1:], dash_idx + 1)
            else:
                self._apply_syntax_to_value(text, 0)
            return

        # Нашли ключ — разделяем на ключ и значение
        key_part = text[:colon_idx + 1]
        value_part = text[colon_idx + 1:]

        # Восстанавливаем полный путь по отступам
        full_path = self._reconstruct_full_path()

        # Определяем статус ключа
        key_status = None
        if full_path in self.saved_keys:
            key_status = "saved"
        elif full_path in self.modified_keys:
            key_status = "modified"
        elif full_path in self.active_keys:
            key_status = "active"
        else:
            # Проверяем родительские узлы
            for active_key in self.active_keys:
                if active_key.startswith(full_path + "."):
                    key_status = "active"
                    break

        # Раскраска ключа по статусу (или дефолтный фиолетовый)
        if key_status == "saved":
            self.setFormat(0, len(key_part), self.saved_format)
        elif key_status == "modified":
            self.setFormat(0, len(key_part), self.modified_format)
        elif key_status == "active":
            self.setFormat(0, len(key_part), self.active_format)
        else:
            self.setFormat(0, len(key_part), self.key_format)

        # Разделитель ':' — жёлтый (перекрывает цвет ключа)
        self.setFormat(colon_idx, 1, self.separator_format)

        # Значение — всегда синтаксическая подсветка (если есть)
        if value_part.strip():
            self._apply_syntax_to_value(value_part, len(key_part))


# ============================================================================
# 🔧 УТИЛИТЫ ЧТЕНИЯ ЗНАЧЕНИЙ ИЗ ВИДЖЕТОВ
# ============================================================================

def parse_list_of_int(text: str) -> List[int]:
    """
    Универсальный парсер строки в список int.
    ✅ Игнорирует пустые элементы, пробелы, нечисловые значения.
    ✅ Сохраняет порядок, удаляет дубликаты.
    ✅ Возвращает [] для пустой строки.

    Примеры:
        "443, 8443, 2053" → [443, 8443, 2053]
        "443, , 8443"     → [443, 8443]
        "443, abc, 8443"  → [443, 8443]
        "443, 443, 8443"  → [443, 8443]
        "8080-8880"       → [] (диапазон не принимается)
        ""                → []
    """
    if not text or not text.strip():
        return []
    result = []
    seen = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            val = int(part)
            if val not in seen:
                result.append(val)
                seen.add(val)
        except (ValueError, TypeError):
            continue
    return result


def read_widget_value(widget, widget_type: Optional[str]) -> Any:
    """
    Читает актуальное значение из UI-виджета и конвертирует его в тип схемы.
    Единый источник истины для YAML-превью и сохранения.

    :param widget: Экземпляр QCheckBox, QSpinBox, QComboBox или QLineEdit.
    :param widget_type: Тип из схемы (bool, int, string, list_of_int, list_of_strings, enum).
    :return: Значение в типе схемы, или None если виджет не поддерживается.
    """
    if isinstance(widget, QCheckBox):
        return widget.isChecked()
    if isinstance(widget, QSpinBox):
        return widget.value()
    if isinstance(widget, QComboBox):
        return widget.currentText()
    if isinstance(widget, QLineEdit):
        text = widget.text()
        if widget_type == "list_of_int":
            return parse_list_of_int(text)
        if widget_type == "list_of_strings":
            return [s.strip() for s in text.split(",") if s.strip()]
        return text
    return None


# ============================================================================
# 🏭 ФАБРИКИ ВИДЖЕТОВ
# ============================================================================

def create_yaml_preview_widget() -> QPlainTextEdit:
    """
    Создаёт настроенный QPlainTextEdit для YAML-превью.
    ✅ Monospace шрифт (Consolas 10pt)
    ✅ Без переноса строк
    ✅ Только для чтения
    """
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    widget.setFont(QFont("Consolas", 10))
    widget.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    return widget
