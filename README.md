# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo.

## 🧩 Статус модулей
| Модуль | Версия | Статус |
|--------|--------|--------|
| proxy_manager_module.py | v2.0.1 | ✅ DB-First, batch-запись, автодетект форматов |
| proxy_selector.py | v0.4.1 | ✅ UI-рефакторинг, фильтрация по колонкам, Safe-Write детекция типов, умный экспорт YAML
| proxy_inspector.py | v0.14.1 | 🔄 Миграция на core/db_proxy |
| settings_manager.py | — | 📋 В плане |
| yaml_sources_manager.py | v3.6.0 | ⛔ Deprecated (логика перенесена) |
| core/db_proxy.py | v0.1.0 | ✅ Единый слой данных |

## 📁 Структура проекта

Repo/
├── proxy_manager.py          ✅ Агрегатор источников (ingress), HTML-поиск, Grab Links
├── proxy_selector.py         ✅ Интерактивная верификация: 3 режима, GEO-batch, усреднение пинга
├── proxy_inspector.py        🔄 Live-мониторинг + инспектор (миграция на core/db_proxy)
├── settings_manager.py       📋 В плане: управление расписанием, кулдауны, автоочистка
├── core/
│   └── db_proxy.py           ✅ Единый шлюз данных: атомарная запись, кэш, fallback, batch-операции
├── assets/
│   └── flags/*.svg           ✅ Векторные флаги (280+ стран) для UI
├── docs/
│   ├── CHANGELOG.md          ✅ История версий
│   └── PROJECT_MANIFEST.md   ✅ Архитектурная памятка, контракты модулей
├── README.md                 ✅ Этот файл
├── .gitignore                ✅ Исключает рантайм-данные из репо
├── .git/                     ✅ Git-данные
└── (игнорируется .gitignore)
    ├── proxy/                ❌ master_proxy_db.json, кэш, black.txt, dead.txt (рантайм)
    ├── generated/            ❌ cleaned-proxies.yaml, mihomo-pool.yaml (артефакты)
    └── Sources/*.json        ❌ пользовательские реестры (sources_registry.json и др.)
    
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
