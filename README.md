# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo.

## 🧩 Статус модулей
| Модуль | Версия | Статус |
|--------|--------|--------|
| proxy_manager_module.py | v2.0.1 | ✅ DB-First, batch-запись, автодетект форматов |
| proxy_selector.py | v0.2.1 | ✅ Live-верификация, пакетный flush, фильтры |
| proxy_inspector.py | v0.14.1 | 🔄 Миграция на core/db_proxy |
| settings_manager.py | — | 📋 В плане |
| yaml_sources_manager.py | v3.6.0 | ⛔ Deprecated (логика перенесена) |
| core/db_proxy.py | v0.1.0 | ✅ Единый слой данных |

## Структура проекта

Repo/
├── proxy_manager_module.py   # Агрегатор прокси
├── yaml_sources_manager.py   # Менеджер подписок
├── README.md                 # Описание проекта
├── .git/                     # Git-данные
└── (планируется)
    ├── core/                 # Общие утилиты
    ├── gui/                  # Оболочка с вкладками
    └── docs/                 # Документация

## Запуск

Зависимости:
  pip install pyyaml requests PyQt6

Запуск модулей:
  python proxy_manager_module.py
  python yaml_sources_manager.py

## Git-воркфлоу

- main — стабильные релизы
- dev — активная разработка
- Формат коммитов: feat:, fix:, refactor:, docs:

## Лицензия
MIT
