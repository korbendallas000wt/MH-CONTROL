# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo.

## 🧩 Статус модулей
| Модуль | Версия | Роль |
|--------|--------|------|
| main_window.py | v1.0.3 | Оркестратор вкладок, сигнальная маршрутизация, панель Mihomo |
| proxy_manager.py | v2.1.0 | Агрегатор источников, скрытый авто-граб, защита runtime-полей |
| proxy_selector.py | v0.9.3 | Верификация (4 режима), умные фильтры, GEO-batch, экспорт YAML |
| proxy_monitor.py | v0.2.0 | Live-таблица соединений, zombie-фильтр, двойной клик → инспектор |
| proxy_inspector.py | v0.22.3 | Детальный анализ, functools.partial фикс, GEO-diff, тесты по строкам |
| core/db_proxy.py | v0.2.0 | Единый слой БД: атомарная запись, кэш, batch, fallback |
| core/proxy_utils.py | v0.2.0 | APIClient (Mihomo/GEO), форматирование, игнор-списки |
| core/gui_utils.py | v0.2.1 | ColumnFilterDialog, animate_test_cell, SortableItem |
| core/path_manager.py | v1.0.0 | Автопоиск Mihomo, валидация путей, кэш settings.json |

## 📁 Структура проекта
Repo/
├── main_window.py            ✅ Оркестратор (QTabWidget + сигналы + статус-бар)
├── proxy_manager.py          ✅ Агрегатор источников (скрытый граб, safe-enrich)
├── proxy_selector.py         ✅ Верификация и экспорт (4 режима, умные фильтры)
├── proxy_monitor.py          ✅ Live-мониторинг соединений
├── proxy_inspector.py        ✅ Детальный анализ нод (GEO, пинг, флаги)
├── core/
│   ├── db_proxy.py           ✅ Слой данных (master_proxy_db.json)
│   ├── proxy_utils.py        ✅ APIClient + утилиты форматирования
│   ├── gui_utils.py          ✅ UI-компоненты (фильтры, анимации)
│   └── path_manager.py       ✅ Автопоиск путей и конфиг Mihomo
├── assets/flags/             ✅ SVG-флаги (280+)
├── docs/
│   ├── CHANGELOG.md          ✅ История версий
│   └── PROJECT_MANIFEST.md   ✅ Контракты и архитектура
├── README.md                 ✅ Этот файл
├── .gitignore                ✅ Исключает рантайм-данные
└── (игнорируется)
    ├── proxy/                ❌ master_proxy_db.json, black.txt, dead.txt
    ├── generated/            ❌ YAML-экспорты, артефакты
    └── Sources/              ❌ Реестры источников, settings.json
    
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
