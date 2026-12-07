## STRUCTURE.md

```markdown
# MH-CONTROL — структура проекта

Графический менеджер для Mihomo (Clash Meta) — агрегация прокси-подписок, верификация нод, мониторинг трафика и конфигурация через единый GUI.

- **Ветка разработки:** `main`
- **Дата состояния:** 2026-12-08
- **HEAD:** `c6143d9`

## Дерево проекта

```
MH-CONTROL/
├── main_window.py               Точка входа, оркестратор (QTabWidget + сигналы)
├── proxy_sources.py             Агрегатор источников (UI-слой)
├── proxy_selector.py            Верификация и экспорт (UI-слой)
├── proxy_monitor.py             Live-мониторинг соединений
├── proxy_inspector.py           Детальный анализ нод (UI-слой)
├── settings_manager.py          GUI-конфигуратор Mihomo
├── core/                        Ядро: бизнес-логика, независимая от UI
│   ├── __init__.py
│   ├── config_manager.py        Единый центр управления конфигами
│   ├── db_proxy.py              Единый слой БД (атомарная запись)
│   ├── test_runner.py           Универсальный тестовый диспетчер
│   ├── mihomo_api.py            Клиент API Mihomo
│   ├── proxy_parsers.py         Фабрика парсеров URI
│   ├── content_extractor.py     Детектор форматов (HTML/YAML/raw)
│   ├── proxy_exporter.py        Безопасный экспорт в YAML
│   ├── source_worker.py         Фоновая обработка источников
│   ├── diagnose_proxy.py        CLI-диагностика одиночного URI
│   ├── proxy_query.py           Движок выборки нод (пресеты)
│   ├── yaml_preview.py          YAML-превью и подсветка
│   ├── proxy_utils.py           Утилиты форматирования
│   ├── gui_utils.py             UI-компоненты (фильтры, анимации)
│   ├── path_manager.py          Автопоиск путей и конфиг
│   ├── schema_manager.py        Управление схемой конфигурации
│   └── preset_manager.py        Менеджер пресетов выборки
├── Sources/                     Конфигурационные файлы (в git)
│   ├── mihomo_schema.json       Схема конфигурации Mihomo (64+ ключа)
│   ├── provider_schema.json     Шаблон схемы провайдера
│   ├── settings.json            Настройки путей и UI
│   ├── sources_registry.json    Реестр источников (414 URL)
│   └── query_presets.json       Пресеты выборки нод
├── assets/                      Ресурсы приложения
│   ├── flags/                   SVG-флаги стран (280+)
│   └── loading.gif              Анимация загрузки
├── docs/                        Документация
│   ├── STRUCTURE.md             Этот файл — карта проекта
│   ├── PROJECT_MANIFEST.md      Контракты и архитектура
│   └── CHANGELOG.md             История релизов (planned)
├── proxy/                       Данные прокси (runtime, вне git)
│   ├── master_proxy_db.json     Основная БД прокси
│   ├── black.txt                Чёрный список нод
│   └── dead.txt                 Мёртвые ноды
├── generated/                   Генерируемые файлы (вне git)
│   ├── cleaned-proxies.yaml     Очищенные прокси для Mihomo
│   └── custom-preset.yaml       Экспорт из Селектора
├── README.md                    Витрина проекта
└── .gitignore                   Исключения для git
```

## Описание папок

### `core/` — ядро проекта

Все модули независимы от UI и **не импортируют Qt**. Это позволяет тестировать логику отдельно от интерфейса.

| Файл | Версия | Описание |
|------|--------|----------|
| `config_manager.py` | v2.0.2 | Модель "массив пар", виртуальные пары, валидация, атомарная запись |
| `db_proxy.py` | v0.2.0 | Потокобезопасный кэш, атомарная запись (.tmp → os.replace), batch-патчи |
| `test_runner.py` | v1.0.3 | 5 режимов (status/ping/type/geo/mihomo_validation), safe-write, rolling-average |
| `mihomo_api.py` | v1.4.1 | Retry-логика, маппинг провайдеров, физическое удаление из YAML, update_config |
| `proxy_parsers.py` | v0.1.2 | Фабрика парсеров: VMESS, VLESS (Reality), Trojan, SS, Hysteria2 |
| `content_extractor.py` | v1.0.1 | Детектор форматов: HTML-мусор, YAML, raw-текст, master_proxy_db.json |
| `proxy_exporter.py` | v1.0.1 | Экспорт в YAML с сохранением вложенных словарей транспорта |
| `source_worker.py` | v1.0.3 | Фоновая обработка, инкрементальное обогащение, защита stack_valid |
| `diagnose_proxy.py` | v1.0.0 | CLI-инструмент: парсинг URI, генерация YAML, TCP-проверка |
| `proxy_query.py` | v1.0.2 | Движок выборки: пресеты, O(N) фильтрация, сортировка, лимитирование |
| `yaml_preview.py` | v1.1.2 | 3-уровневая подсветка, read_widget_value, фабрики виджетов |
| `proxy_utils.py` | v0.3.1 | Утилиты форматирования, константы (без циклических зависимостей) |
| `gui_utils.py` | v0.7.0 | ColumnFilterDialog, SchemaKeySelectorDialog, ClickableGroupBox |
| `path_manager.py` | v1.0.0 | Автопоиск путей, валидация структуры, кэш settings.json |
| `schema_manager.py` | v1.1.0 | Управление схемой: загрузка, миграция, провайдеры, синхронизация |
| `preset_manager.py` | v1.0.0 | CRUD пресетов, валидация, генерация имён файлов |

### `Sources/` — конфигурационные файлы

| Файл | Описание |
|------|----------|
| `mihomo_schema.json` | Схема конфигурации Mihomo: 64+ ключа, 9 групп, типы виджетов |
| `provider_schema.json` | Шаблон для добавления провайдеров в схему (7 ключей) |
| `settings.json` | Пути: mihomo_config_dir, mihomo_bin, providers_dir, db_path |
| `sources_registry.json` | Реестр 414 источников с статистикой (success_count, last_yield) |
| `query_presets.json` | Пресеты выборки нод (filter_cfg + row_range) |

### `assets/` — ресурсы

| Директория | Содержимое |
|------------|------------|
| `flags/` | SVG-флаги стран (280+ файлов, используется в Inspector) |
| `loading.gif` | Анимация для SplashScreen при запуске |

### `proxy/` — данные прокси (runtime, вне git)

| Файл | Описание |
|------|----------|
| `master_proxy_db.json` | Основная БД: slug → {ip, port, type, geo, latency, ...} |
| `black.txt` | Чёрный список нод (ручное добавление через Inspector) |
| `dead.txt` | Мёртвые ноды (автоматически после test_runner) |

### `generated/` — генерируемые файлы (вне git)

| Файл | Описание |
|------|----------|
| `cleaned-proxies.yaml` | Очищенные прокси для Mihomo (экспорт из Sources) |
| `custom-preset.yaml` | Экспорт выделенных нод из Selector |

### `docs/` — документация

| Файл | Описание |
|------|----------|
| `STRUCTURE.md` | Этот файл — карта проекта |
| `PROJECT_MANIFEST.md` | Контракты, архитектура, форматы данных |
| `CHANGELOG.md` | История релизов (планируется) |

## Raw-ссылки (machine-readable)

Формат: одна строка — `<путь> <raw-url>`. Ветка: `main`. Модель может взять URL целиком.

```
main_window.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/main_window.py
proxy_sources.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/proxy_sources.py
proxy_selector.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/proxy_selector.py
proxy_monitor.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/proxy_monitor.py
proxy_inspector.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/proxy_inspector.py
settings_manager.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/settings_manager.py
core/config_manager.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/config_manager.py
core/db_proxy.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/db_proxy.py
core/test_runner.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/test_runner.py
core/mihomo_api.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/mihomo_api.py
core/proxy_parsers.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/proxy_parsers.py
core/content_extractor.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/content_extractor.py
core/proxy_exporter.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/proxy_exporter.py
core/source_worker.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/source_worker.py
core/diagnose_proxy.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/diagnose_proxy.py
core/proxy_query.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/proxy_query.py
core/yaml_preview.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/yaml_preview.py
core/proxy_utils.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/proxy_utils.py
core/gui_utils.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/gui_utils.py
core/path_manager.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/path_manager.py
core/schema_manager.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/schema_manager.py
core/preset_manager.py https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/core/preset_manager.py
Sources/mihomo_schema.json https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/Sources/mihomo_schema.json
Sources/provider_schema.json https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/Sources/provider_schema.json
Sources/settings.json https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/Sources/settings.json
Sources/sources_registry.json https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/Sources/sources_registry.json
Sources/query_presets.json https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/Sources/query_presets.json
docs/STRUCTURE.md https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/docs/STRUCTURE.md
docs/PROJECT_MANIFEST.md https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/docs/PROJECT_MANIFEST.md
README.md https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/README.md
.gitignore https://raw.githubusercontent.com/korbendallas000wt/MH-CONTROL/main/.gitignore
```

## Важные границы текущего среза

- В текущем HEAD отсутствует каталог `tests/`; unit-тесты не входят в этот срез.
- `proxy/` и `generated/` исключены из git через `.gitignore`.
- CHANGELOG.md планируется для релизного цикла (инсталлер + аплодер).
- Кнопка смены ноды в Inspector требует изменения типа `MH-SELECT` с `url-test` на `select`.
- E2E-проверка SOCKS5 (handshake + CONNECT + HTTP) запланирована, но не реализована.
