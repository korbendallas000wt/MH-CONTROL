Отлично, Корбен! Масштабный рефакторинг — `-55%` кода, SRP, единый источник истины для YAML. Подготовил полные актуальные версии документации под **v1.1.2**.

---

## 📄 README.md (полная версия v1.1.2)

```markdown
# MH-CONTROL — Менеджер для Mihomo

Приложение для управления прокси-подписками и агрегации прокси-листов в экосистеме Mihomo (Clash Meta).

## 🧩 Статус модулей

| Модуль | Версия | Роль |
|--------|--------|------|
| `main_window.py` | v1.0.9 | Оркестратор, LoadingSplash, 5 вкладок, маршрутизация сигналов |
| `proxy_sources.py` | v2.4.0 | SRP-агрегатор UI, делегирование логики в `core.source_worker` |
| `proxy_selector.py` | v1.0.9 | Верификация (5 режимов), умные фильтры, колонка "Стек", экспорт YAML |
| `proxy_monitor.py` | v0.6.0 | Live-таблица соединений, zombie-фильтр, диапазонные фильтры |
| `proxy_inspector.py` | v2.2.0 | Детальный анализ, надёжный маппинг провайдеров, физическое удаление из YAML |
| `settings_manager.py` | v1.1.2 | GUI-конфигуратор Mihomo: SRP, модель "массив пар", 3-уровневая подсветка YAML, виртуальные пары |
| `core/config_manager.py` | v2.0.2 | Единый центр управления конфигами: модель "массив пар", виртуальные пары, валидация, атомарная запись |
| `core/db_proxy.py` | v0.2.0 | Единый слой БД: атомарная запись, кэш, batch, fallback |
| `core/test_runner.py` | v1.0.3 | Универсальный тестовый диспетчер (5 режимов), safe-write, mihomo_validation |
| `core/mihomo_api.py` | v1.4.1 | Единый клиент API Mihomo (retry, группы, маппинг провайдеров, удаление из YAML) |
| `core/proxy_parsers.py` | v0.1.2 | Фабрика парсеров URI (VMESS, VLESS, Trojan, SS, Hysteria) |
| `core/content_extractor.py` | v1.0.1 | Умный детектор форматов (HTML/YAML/raw text/master_proxy_db.json) |
| `core/proxy_exporter.py` | v1.0.1 | Безопасный экспорт прокси в валидный YAML для Mihomo |
| `core/source_worker.py` | v1.0.3 | Фоновая обработка источников, парсинг и инкрементальное обогащение |
| `core/diagnose_proxy.py` | v1.0.0 | CLI-инструмент для диагностики одиночного URI прокси |
| `core/proxy_query.py` | v1.0.2 | Движок выборки нод (пресеты, O(N) фильтрация, сортировка) |
| `core/gui_utils.py` | v0.7.0 | ColumnFilterDialog, SchemaKeySelectorDialog, ClickableGroupBox, apply_column_filter, анимации |
| `core/yaml_preview.py` | v1.1.2 | PendingChangesHighlighter, read_widget_value, parse_list_of_int, create_yaml_preview_widget |
| `core/proxy_utils.py` | v0.3.1 | Утилиты форматирования, константы (без циклических зависимостей) |
| `core/path_manager.py` | v1.0.0 | Автопоиск путей, валидация, кэш settings.json |

## 📁 Структура проекта

```
Repo/
├── main_window.py            ✅ Оркестратор (QTabWidget + сигналы + статус-бар)
├── proxy_sources.py          ✅ Агрегатор источников (UI-слой)
├── proxy_selector.py         ✅ Верификация и экспорт (UI-слой)
├── proxy_monitor.py          ✅ Live-мониторинг соединений
├── proxy_inspector.py        ✅ Детальный анализ нод (UI-слой)
├── settings_manager.py       ✅ GUI-конфигуратор Mihomo (SRP, модель "массив пар")
├── core/
│   ├── config_manager.py     ✅ Единый центр управления конфигами (v2.0.2)
│   ├── db_proxy.py           ✅ Слой данных (master_proxy_db.json)
│   ├── test_runner.py        ✅ Тестовый диспетчер (5 режимов)
│   ├── mihomo_api.py         ✅ Клиент API Mihomo (retry, группы, соединения)
│   ├── proxy_parsers.py      ✅ Фабрика парсеров URI
│   ├── content_extractor.py  ✅ Детектор форматов (HTML/YAML/raw)
│   ├── proxy_exporter.py     ✅ Безопасный экспорт в YAML
│   ├── source_worker.py      ✅ Фоновая обработка источников
│   ├── diagnose_proxy.py     ✅ CLI-диагностика одиночного URI
│   ├── proxy_query.py        ✅ Движок выборки нод (пресеты, фильтрация)
│   ├── yaml_preview.py       ✅ YAML-превью, подсветка, фабрики виджетов (v1.1.2)
│   ├── proxy_utils.py        ✅ Утилиты форматирования, константы
│   ├── gui_utils.py          ✅ UI-компоненты (фильтры, анимации, SchemaKeySelector, ClickableGroupBox)
│   └── path_manager.py       ✅ Автопоиск путей и конфиг Mihomo
├── Sources/
│   ├── mihomo_schema.json    ✅ Схема конфигурации Mihomo (64+ ключа, 9 групп)
│   ├── settings.json         ✅ Настройки UI (active_setting_ids)
│   ├── query_presets.json    ✅ Пресеты выборки нод
│   └── sources_registry.json ✅ Реестр источников
├── assets/flags/             ✅ SVG-флаги (280+)
├── docs/
│   ├── CHANGELOG.md          ✅ История версий
│   └── PROJECT_MANIFEST.md   ✅ Контракты и архитектура
├── README.md                 ✅ Этот файл
├── .gitignore                ✅ Исключает рантайм-данные
└── (игнорируется)
    ├── proxy/                ❌ master_proxy_db.json, black.txt, dead.txt
    └── generated/            ❌ YAML-экспорты, артефакты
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

### CLI-инструмент для диагностики

```bash
python core/diagnose_proxy.py "vless://..."
```

## 🔄 Git-воркфлоу

- **main** — стабильные релизы
- **dev** — активная разработка

Формат коммитов: `feat:`, `fix:`, `refactor:`, `docs:`, `chore:`

## 📊 Ключевые возможности

- **Модульная архитектура**: SRP, сигнальная маршрутизация, изолированные потоки
- **Модель "массив пар"**: прозрачная работа с конфигом, тестируемость, динамический UI
- **Schema-Driven UI**: 64+ ключа Mihomo в `mihomo_schema.json`, автоматическая генерация интерфейса
- **3-уровневая подсветка YAML**: активная секция (жёлтый), изменённое (красный), сохранённое (зелёный)
- **Синтаксическая подсветка**: ключи (фиолетовый), значения (голубой), `true/false` (зелёный/красный), разделители (жёлтый)
- **Виртуальные пары**: ключи схемы, отсутствующие в файле, получают дефолтные значения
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
| Mihomo validation (15 потоков) | ~2.0 сек/100 нод |
| Полл соединений | 2.0 сек |
| Память (idle) | ~180-220 MB |
| Фильтрация 30k записей | ~0.02 сек |
| Генерация YAML-превью | O(n), без сортировки |

## 📜 Лицензия

MIT
