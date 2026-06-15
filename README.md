Конечно, Корбен! Полностью обновляю все три файла документации до актуального состояния v1.0.9-dev. Это самый надёжный способ убедиться, что всё синхронизировано.

---

## 📄 README.md (полная версия v1.0.9-dev)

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
| `settings_manager.py` | v0.8.0 | GUI-менеджер настроек Mihomo, горячая перезагрузка, валидация конфига |
| `core/db_proxy.py` | v0.2.0 | Единый слой БД: атомарная запись, кэш, batch, fallback |
| `core/test_runner.py` | v1.0.3 | Универсальный тестовый диспетчер (5 режимов), safe-write, mihomo_validation |
| `core/mihomo_api.py` | v1.4.1 | Единый клиент API Mihomo (retry, группы, маппинг провайдеров, удаление из YAML) |
| `core/proxy_parsers.py` | v0.1.2 | Фабрика парсеров URI (VMESS, VLESS, Trojan, SS, Hysteria) |
| `core/content_extractor.py` | v1.0.1 | Умный детектор форматов (HTML/YAML/raw text) |
| `core/proxy_exporter.py` | v1.0.1 | Безопасный экспорт прокси в валидный YAML для Mihomo |
| `core/source_worker.py` | v1.0.3 | Фоновая обработка источников, парсинг и инкрементальное обогащение |
| `core/config_manager.py` | v1.1.0 | Менеджер конфигурации Mihomo, валидация, атомарная запись |
| `core/diagnose_proxy.py` | v1.0.0 | CLI-инструмент для диагностики одиночного URI прокси |
| `core/proxy_query.py` | v1.0.2 | Движок выборки нод (пресеты, O(N) фильтрация, сортировка) |
| `core/gui_utils.py` | v0.3.0 | ColumnFilterDialog, apply_column_filter, анимации ячеек |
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
├── settings_manager.py       ✅ GUI-менеджер настроек Mihomo
├── core/
│   ├── db_proxy.py           ✅ Слой данных (master_proxy_db.json)
│   ├── test_runner.py        ✅ Тестовый диспетчер (5 режимов)
│   ├── mihomo_api.py         ✅ Клиент API Mihomo (retry, группы, соединения)
│   ├── proxy_parsers.py      ✅ Фабрика парсеров URI
│   ├── content_extractor.py  ✅ Детектор форматов (HTML/YAML/raw)
│   ├── proxy_exporter.py     ✅ Безопасный экспорт в YAML
│   ├── source_worker.py      ✅ Фоновая обработка источников
│   ├── config_manager.py     ✅ Менеджер конфигурации Mihomo
│   ├── diagnose_proxy.py     ✅ CLI-диагностика одиночного URI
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
python settings_manager.py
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
- **Batch-операции**: атомарная запись БД, пакетные GEO-запросы, снижение IOPS в 50-100×
- **Умные фильтры**: текстовые + числовые диапазоны, поиск, приоритетный вывод "—"
- **Live-мониторинг**: полл соединений, zombie-фильтр, toggle DIRECT
- **Инкрементальное обогащение**: защита runtime-полей, safe-write логика
- **Нативная тема KDE**: без артефактов, адаптивный UI
- **Управление конфигурацией**: GUI для 9 категорий настроек Mihomo с горячей перезагрузкой
- **Валидация стека**: колонка "Стек" с цветовой индикацией валидности протокола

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
