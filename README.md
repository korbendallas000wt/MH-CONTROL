# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo.

## Модули

- proxy_manager_module.py (v1.4.1) — сбор, валидация и скоринг прокси → генерация cleaned-proxies.yaml
- yaml_sources_manager.py v3.5.4 — менеджер подписок Mihomo с активной валидацией нод (TCP-тест), дедупликацией по IP:port, атомарной правкой YAML и интеграцией с proxy_inspector (pool-proxy.json).
- proxy_inspector.py v0.10.10 — инспектор активного прокси: мониторинг сессий, детализация (пинг, история, GEO/ASN), авто-поиск ноды, кэш, экспорт в JSON. Использует каскад GEO: кэш → ip-api.com → regex из имени.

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
