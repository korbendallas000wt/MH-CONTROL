# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo (Clash Meta).

## 🧩 Статус модулей

| Модуль | Версия | Роль |
|--------|--------|------|
| `main_window.py` | v1.0.8 | Оркестратор, LoadingSplash, асинхронный старт, маршрутизация |
| `proxy_sources.py` | v2.4.0 | SRP-агрегатор UI, делегирование логики в `core.source_worker` |
| `proxy_selector.py` | v1.0.8 | Верификация (4 режима), умные фильтры, экспорт через `core.proxy_exporter` |
| `proxy_monitor.py` | v0.6.0 | Live-таблица соединений, zombie-фильтр, диапазонные фильтры |
| `proxy_inspector.py` | v2.2.0 | Детальный анализ, надёжный маппинг провайдеров, физическое удаление из YAML |
| `core/db_proxy.py` | v0.2.0 | Единый слой БД: атомарная запись, кэш, batch, fallback |
| `core/test_runner.py` | v1.0.2 | Универсальный тестовый диспетчер (status/ping/type/geo), safe-write |
| `core/mihomo_api.py` | v1.3.0 | Единый клиент API Mihomo (retry, группы, маппинг провайдеров, удаление из YAML) |
| `core/proxy_parsers.py`| v0.1.2 | Фабрика парсеров URI (VMESS, VLESS, Trojan, SS, Hysteria) |
| `core/content_extractor.py`| v1.0.1 | Умный детектор форматов (HTML/YAML/raw text) |
| `core/proxy_exporter.py`| v1.0.1 | Безопасный экспорт прокси в валидный YAML для Mihomo |
| `core/source_worker.py`| v1.0.2 | Фоновая обработка источников, парсинг и инкрементальное обогащение |
| `core/proxy_query.py` | v1.0.2 | Движок выборки нод (пресеты, O(N) фильтрация, сортировка) |
| `core/gui_utils.py` | v0.3.0 | ColumnFilterDialog, apply_column_filter, анимации ячеек |
| `core/proxy_utils.py` | v0.3.1 | Утилиты форматирования, константы (без циклических зависимостей) |
| `core/path_manager.py` | v1.0.0 | Автопоиск путей, валидация, кэш settings.json |

## 📁 Структура проекта

```
Repo/
├── main_window.py            ✅ Оркестратор (QTabWidget + сигналы + статус-бар)
├── proxy_sources.py          ✅ Агрегатор источников (скрытый граб, safe-enrich)
├── proxy_selector.py         ✅ Верификация и экспорт (4 режима, умные фильтры)
├── proxy_monitor.py          ✅ Live-мониторинг соединений
├── proxy_inspector.py        ✅ Детальный анализ нод (GEO, пинг, флаги)
├── core/
│   ├── db_proxy.py           ✅ Слой данных (master_proxy_db.json)
│   ├── test_runner.py        ✅ Тестовый диспетчер (status/ping/type/geo)
│   ├── mihomo_api.py         ✅ Клиент API Mihomo (retry, группы, соединения)
│   ├── proxy_query.py        ✅ Движок выборки нод (пресеты, фильтрация)
│   ├── proxy_utils.py        ✅ Утилиты форматирования, константы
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
```

## 🛠️ Запуск

### Зависимости

```bash
pip install pyyaml requests PyQt6 PyQt6-WebEngine
```

### Запуск единого приложения

```bash
python main_window.py
```

### Отдельные модули (только для отладки)

```bash
python proxy_sources.py
python proxy_selector.py
python proxy_monitor.py
python proxy_inspector.py
```

## 🔄 Git-воркфлоу

- **main** — стабильные релизы
- **dev** — активная разработка

Формат коммитов: `feat:`, `fix:`, `refactor:`, `docs:`, `chore:`

## 📊 Ключевые возможности

- **Модульная архитектура**: SRP, сигнальная маршрутизация, изолированные потоки
- **Batch-операции**: атомарная запись БД, пакетные GEO-запросы, снижение IOPS в 50-100×
- **Умные фильтры**: текстовые + числовые диапазоны, поиск, приоритетный вывод "—"
- **Live-мониторинг**: полл соединений, zombie-фильтр, toggle DIRECT
- **Инкрементальное обогащение**: защита runtime-полей, safe-write логика
- **Нативная тема KDE**: без артефактов, адаптивный UI

## 📈 Метрики производительности

| Показатель | Значение |
|------------|----------|
| Загрузка БД (30k+ записей) | < 1.5 сек |
| Тест статуса (32 потока) | ~0.8-1.2 сек/100 нод |
| GEO-batch (ip-api.com) | ~1.4 сек/45 IP |
| Полл соединений | 2.0 сек |
| Память (idle) | ~180-220 MB |

## 📜 Лицензия

MIT
