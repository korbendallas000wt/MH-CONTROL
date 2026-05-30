# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo.

## 🧩 Статус модулей
| Модуль | Версия | Роль |
|--------|--------|------|
| main_window.py | v1.0.3 | ✅ Оркестратор, маршрутизация сигналов, панель управления Mihomo |
| proxy_manager.py | v2.0.5 | ✅ Ingress-агрегатор, инкрементальное обогащение, защита runtime-полей |
| proxy_selector.py | v0.7.0 | ✅ Верификация, фильтрация колонок, умный экспорт YAML |
| proxy_monitor.py | v0.1.0 | ✅ Монитор соединений: поллер, сортировка, контекстное меню, сигнал inspect |
| proxy_inspector.py | v0.18.0 | ✅ Детальный анализ: пинг, GEO, история, флаги, сигнал back |
| core/db_proxy.py | v0.2.0 | ✅ Единый слой БД: атомарная запись, кэш, batch, fallback |
| core/proxy_utils.py | v0.1.0 | ✅ Переиспользуемые утилиты: форматирование, сервисы, игнор-списки |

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
