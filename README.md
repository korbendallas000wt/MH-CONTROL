# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo.

## 🧩 Статус модулей
| Модуль | Версия | Роль |
|--------|--------|------|
| main_window.py | v1.0.0-dev | Оркестратор вкладок, статус-бар, stop_flag, шина сигналов |
| proxy_manager.py | v2.0.5 | Ingress-агрегатор, HTML-grab, Safe-Enrichment, защита runtime-полей |
| proxy_selector.py | v0.7.0 | Верификация (3 режима), GEO-batch, фильтрация колонок, экспорт YAML |
| proxy_inspector.py | v0.17.0 | Live-мониторинг сессий, GEO-diff, пинг-история, статус по трафику |
| core/db_proxy.py | v0.2.0 | Единый слой БД: атомарная запись, кэш, batch, fallback |
| core/gui_utils.py | v1.0.0 | Переиспользуемые UI-компоненты (ColumnFilterDialog) |

## 📁 Структура проекта

Repo/
├── main_window.py            ✅ Оркестратор (QTabWidget + статус-бар)
├── proxy_manager.py          ✅ Агрегатор источников
├── proxy_selector.py         ✅ Верификация и экспорт
├── proxy_inspector.py        ✅ Мониторинг сессий
├── core/
│   ├── db_proxy.py           ✅ Слой данных (master_proxy_db.json)
│   └── gui_utils.py          ✅ UI-утилиты (фильтры, диалоги)
├── assets/flags/             ✅ SVG-флаги (280+)
├── docs/
│   ├── CHANGELOG.md          ✅ История версий
│   └── PROJECT_MANIFEST.md   ✅ Контракты и архитектура
├── README.md                 ✅ Этот файл
├── .gitignore                ✅ Исключает рантайм-данные
└── (игнорируется)
    ├── proxy/                ❌ master_proxy_db.json, black.txt, dead.txt
    ├── generated/            ❌ YAML-экспорты, артефакты
    └── Sources/              ❌ Реестры источников
    
## 🛠️ Запуск

# Зависимости
pip install pyyaml requests PyQt6 PyQt6-WebEngine

# Запуск единого приложения
python main_window.py

# Отдельные модули (только для отладки)
python proxy_manager.py
python proxy_selector.py
python proxy_inspector.py

## Git-воркфлоу

- main — стабильные релизы
- dev — активная разработка
- Формат коммитов: feat:, fix:, refactor:, docs:

## Лицензия
MIT
