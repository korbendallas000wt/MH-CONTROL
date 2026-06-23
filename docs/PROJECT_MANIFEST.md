## 📄 PROJECT_MANIFEST.md (полная версия v1.1.2)

```markdown
# MH-CONTROL — Project Manifest

## ЦЕЛЬ ПРОЕКТА

Модульное приложение на PyQt6 для управления Mihomo (Clash Meta) на Manjaro Linux. Агрегирует прокси, управляет подписками, настраивает правила и мониторит трафик через единый GUI с вкладками.

---

## АРХИТЕКТУРА

### Оболочка + 5 UI-модулей + ядро

| Модуль | Версия | Роль |
|--------|--------|------|
| `main_window.py` | v1.0.9 | **Оболочка**. Диспетчер. LoadingSplash, асинхронный старт, маршрутизация сигналов, честная проверка API Mihomo в статус-баре, корректный `closeEvent` для 5 виджетов. |
| `proxy_sources.py` | v2.4.0 | **Источники**. SRP-агрегатор UI. Делегирование парсинга и записи в `core.source_worker`, нормализация URL, скрытый авто-граб через QWebEngineView. |
| `proxy_selector.py` | v1.0.9 | **Селектор**. Верификация. 5 режимов (включая `mihomo_validation`), колонка "Стек" с цветовой индикацией, умные фильтры, экспорт с gatekeeper. |
| `proxy_monitor.py` | v0.6.0 | **Монитор**. Поллер `/connections`, zombie-фильтр (>5с без трафика), диапазонные фильтры, toggle DIRECT, маршрутизация нод в Селектор. |
| `proxy_inspector.py` | v2.2.0 | **Инспектор**. Надёжный маппинг провайдеров, физическое удаление ноды из YAML-файлов провайдеров, строгая 5-строчная компоновка блоков, делегирование тестов ядру. |
| `settings_manager.py`| v1.1.2 | **Конфигуратор**. GUI-менеджер конфигурации Mihomo. SRP, модель "массив пар", 3-уровневая подсветка YAML, виртуальные пары, динамическая UI-фабрика, односторонняя синхронизация прокрутки. |

### Ядро (core/)

| Модуль | Версия | Роль |
|--------|--------|------|
| `core/config_manager.py` | v2.0.2 | Единый центр управления конфигами. Модель "массив пар", виртуальные пары, валидация, атомарная запись, разделение preview/save. |
| `core/db_proxy.py` | v0.2.0 | Единый шлюз данных. Атомарная запись, потокобезопасный кэш, batch-патчи. |
| `core/test_runner.py` | v1.0.3 | Универсальный тестовый диспетчер. 5 режимов (status/ping/type/geo/mihomo_validation), rolling-average, batch-запись. |
| `core/mihomo_api.py` | v1.4.1 | Клиент API Mihomo. Retry, маппинг провайдеров, физическое удаление нод из YAML, update_config. |
| `core/proxy_parsers.py` | v0.1.2 | Фабрика парсеров URI. Поддержка VMESS, VLESS (Reality), Trojan, SS, Hysteria2. |
| `core/content_extractor.py` | v1.0.1 | Детектор форматов. Отсечение HTML-мусора, парсинг YAML и raw-текста. |
| `core/proxy_exporter.py` | v1.0.1 | Экспорт в YAML. Сохранение вложенных словарей транспорта, атомарная запись. |
| `core/source_worker.py` | v1.0.3 | Фоновая обработка источников. Делегирован из UI, инкрементальное обогащение, защита stack_valid. |
| `core/diagnose_proxy.py` | v1.0.0 | CLI-инструмент для диагностики URI. Парсинг, генерация YAML, TCP-проверка. |
| `core/proxy_query.py` | v1.0.2 | Движок выборки нод. Пресеты, O(N) фильтрация, сортировка, лимитирование. |
| `core/yaml_preview.py` | v1.1.2 | Переиспользуемые компоненты для YAML-превью: PendingChangesHighlighter, read_widget_value, parse_list_of_int, create_yaml_preview_widget. |
| `core/gui_utils.py` | v0.7.0 | ColumnFilterDialog, SchemaKeySelectorDialog, ClickableGroupBox, apply_column_filter, анимации. |
| `core/proxy_utils.py` | v0.3.1 | Утилиты форматирования, константы (исправлена циклическая зависимость). |
| `core/path_manager.py` | v1.0.0 | Автопоиск путей, валидация структуры, кэш settings.json. |

---

## ПРИНЦИПЫ АРХИТЕКТУРЫ

| Принцип | Реализация | Выгода |
|---------|------------|--------|
| **UI = View** | Вкладки не делают requests/socket, только отрисовка и маршрутизация сигналов | Устранение UI-фризов, безопасность потоков |
| **Ядро = Бизнес-логика** | Тесты, фильтрация, выборка нод и API-запросы вынесены в core/ | Переиспользование, изоляция багов |
| **БД = Транзакции** | Атомарная запись .tmp → os.replace, batch-патчи, кэш с _DB_LOCK | 0 потерь данных, снижение IOPS в 50-100× |
| **Конфиг = Модель пар** | `parse_config_to_pairs` / `save_config_from_pairs` | Прозрачность, тестируемость, динамический UI |
| **Сигнальная шина** | pyqtSignal для навигации и передачи данных между вкладками | Слабая связность, безопасное переключение контекста |
| **Потоки = Event** | threading.Event передаётся явно, self.parent() в воркерах запрещён | Предсказуемая остановка, 0 гонок при закрытии |
| **Атомарность везде** | Все файловые операции (БД, YAML, JSON) через `.tmp → os.replace` | Защита от повреждения при сбоях питания |

---

## КОНТРАКТЫ

### Данные

- Все модули читают/пишут **только через core/db_proxy**
- Прямой доступ к JSON запрещён
- Атомарная запись: `.tmp → os.replace()`
- Batch-операции: `batch_update_proxy()` для снижения IOPS
- Кэш: `load_master_db()` возвращает копию, `reset_cache()` для синхронизации

### Сеть

- Все запросы к `127.0.0.1:9090` и `ip-api.com` идут через **core/mihomo_api.py**
- Сырые `requests`/`socket` запрещены в UI-модулях
- Retry-логика: 2 попытки, timeout 3.0s, proxies=None
- Обработка 5xx: автоматическая повторная попытка

### Конфигурация

- Все изменения в `config.yaml` проходят через **core/config_manager** (валидация + атомарная запись)
- Синхронизация с ядром через `MihomoClient.update_config`
- Защита от записи битого конфига: предварительная валидация перед сохранением
- Модель "массив пар": `parse_config_to_pairs` → редактирование → `save_config_from_pairs`
- Единый источник истины для значений: виджеты UI (через `read_widget_value`)

### Сигналы

- **inspect_requested(str)** → `inspector.load_proxy(slug)`
- **back_requested()** → `setCurrentIndex(_last_tab)`
- **group_nodes_requested(str, list)** → `selector.load_from_mihomo_group(name, nodes)`
- **active_proxies_requested(list)** → `selector.load_from_active_connections(proxies)`

### Потоки

- Каждый виджет управляет **своим threading.Event()**
- Глобального stop_flag нет
- Межпоточные вызовы UI → **только functools.partial / QTimer**
- Воркеры не имеют доступа к `self.parent()`

### Тестирование

- Все проверки (status/ping/type/geo/mihomo_validation) делегируются в **core/test_runner.py**
- Safe-write логика: `write_mode=1` (только пустые поля), `write_mode=2` (перезапись)
- Batch-накопление патчей в памяти, единая запись в конце сессии
- Защита PROTECTED-полей: `created_at`, runtime-метрики, `stack_valid`

---

## ПУТИ И КОНФИГУРАЦИЯ

### Mihomo

- Конфиг: `~/.config/mihomo/config.yaml`
- Провайдеры: `~/.config/mihomo/providers/`
- API: `http://127.0.0.1:9090` (endpoints: /configs, /providers, /proxies, /connections, /logs)

### Проект

- Данные: `./proxy/` (master_proxy_db.json, black.txt, dead.txt)
- Реестры: `./Sources/` (sources_registry.json, settings.json, query_presets.json, mihomo_schema.json)
- Генерация: `./generated/` (custom-preset.yaml, cleaned-proxies.yaml)
- Флаги: `./assets/flags/` (SVG, 280+)

---

## ТЕХНИЧЕСКИЙ СТЕК

- **Python**: 3.10+
- **GUI**: PyQt6, PyQt6-WebEngine
- **Сеть**: requests, socket
- **Форматы**: JSON (реестры/кэш), YAML (конфиги/прокси)
- **Потоки**: QThread + ThreadPoolExecutor
- **Git**: ветка dev (разработка), main (релизы). Коммиты: feat/fix/refactor/docs/chore

---

## МЕТРИКИ ПРОИЗВОДИТЕЛЬНОСТИ

| Показатель | Значение | Примечание |
|------------|----------|------------|
| Загрузка БД (30k+ записей) | < 1.5 сек | Кэш инициализируется асинхронно через Splash |
| Тест статуса (32 потока) | ~0.8-1.2 сек/100 нод | TCP-connect, timeout 1.5s |
| GEO-batch (ip-api.com) | ~1.4 сек/45 IP | Pacing + retry, safe-write |
| Mihomo validation (15 потоков) | ~2.0 сек/100 нод | API `/proxies/{slug}/delay` |
| Полл соединений (/connections) | 2.0 сек | Zombie-фильтр >5s без трафика |
| Память (idle) | ~180-220 MB | Стабильно, утечек не обнаружено |
| Фильтрация 30k записей | ~0.02 сек | O(N), кэш БД в памяти |
| Генерация YAML-превью | O(n) | Без сортировки, прямой порядок по id |

---

## ПЛАН РАЗВИТИЯ (ROADMAP)

### Высокий приоритет

- **Индикатор режима** в статус-баре (rule/global/direct) + тоггл поллера
- **Конструктор подписок** на базе вынесенных компонентов `core/yaml_preview.py`
- **Полная интеграция управления режимами Mihomo** через `settings_manager.py`

### Средний приоритет

- **Адаптивная тема подсветки** (автоопределение светлой/тёмной темы через `QPalette`)
- **Real-time валидация** конфига перед записью (предупреждения о некорректных типах)
- **Расширенная валидация** конфигов (URL-форматы, диапазоны, IP:PORT)
- **Поиск по настройкам** с подсветкой найденных секций

### Низкий приоритет

- **Финальная синхронизация** `GROUP_ID_RANGES` в `update_schema.py` с фактическими ID
- **Темы оформления** (светлая/тёмная)
- **Экспорт/импорт конфигурации** с резервным копированием
- **Системный поллер ss -tunap** (опционально, требует sudo/Polkit)
- **ИИ-описание процессов/хостов** через встроенный QWebEngineView

---

## БЫСТРЫЙ СТАРТ ДЛЯ НОВОГО ЧАТА

```
🔹 Проект: MH-CONTROL (Manjaro Linux, PyQt6, Python 3.10+)
🔹 Ветка: dev (GitHub: korbendallas000wt/MH-CONTROL)
🔹 Архитектура: DB-First, модульная, сигнальная маршрутизация, SRP, модель "массив пар"
🔹 Ключевые файлы:
   - main_window.py v1.0.9 (оркестратор, LoadingSplash, 5 вкладок)
   - proxy_sources.py v2.4.0 (SRP-агрегатор, делегирование в core)
   - proxy_selector.py v1.0.9 (5 режимов, колонка "Стек", экспорт)
   - proxy_monitor.py v0.6.0 (live-соединения, zombie-фильтр)
   - proxy_inspector.py v2.2.0 (маппинг провайдеров, удаление из YAML)
   - settings_manager.py v1.1.2 (SRP, модель "массив пар", 3-уровневая подсветка YAML)
   - core/config_manager.py v2.0.2 (единый центр управления конфигами, виртуальные пары)
   - core/yaml_preview.py v1.1.2 (PendingChangesHighlighter, read_widget_value, фабрики)
   - core/gui_utils.py v0.7.0 (SchemaKeySelectorDialog, ClickableGroupBox, ColumnFilterDialog)
   - core/db_proxy.py v0.2.0 (атомарная запись, кэш, batch)
   - core/test_runner.py v1.0.3 (5 режимов, mihomo_validation)
   - core/mihomo_api.py v1.4.1 (retry, update_config, удаление из YAML)
🔹 Контракты:
   - Данные: только через core/db_proxy (прямой JSON-доступ запрещён)
   - Сеть: только через core/mihomo_api (proxies=None, timeout=3s, retry=2)
   - Тесты: только через core/test_runner (safe-write, batch-накопление)
   - Конфиг: только через core/config_manager (модель "массив пар", валидация + атомарная запись)
   - YAML-превью: только через core/yaml_preview (read_widget_value, PendingChangesHighlighter)
   - Сигналы: inspect_requested(str) ↔ load_proxy(slug) | back_requested()
   - Потоки: каждый виджет → свой threading.Event; межпоточный UI → functools.partial / QTimer
🔹 Стиль работы:
   - Отчёт → блоки документации → команды → «готово»
   - Комментарии вне bash-блоков, команды копируются целиком
   - Общение на «ты», режим «Тишина» по сигналу +тихо
```

---

## ЗАКЛЮЧЕНИЕ

Проект перешёл от стадии прототипирования к **стабильной производственной базе** с архитектурой уровня v1.1.2. Ключевые достижения:
- Переход на модель "массив пар" для работы с конфигурацией
- Глубокий SRP-рефакторинг: `settings_manager.py` сокращён на 55%
- Вынесение переиспользуемых компонентов в `core/yaml_preview.py` и `core/gui_utils.py`
- Устранение рассинхронов UI ↔ YAML через единый источник истины (виджеты)
- Оптимизация генерации YAML с O(n log n) до O(n)

Все модули изолированы, контракты зафиксированы, сигнальная шина отлажена. Код готов к ревью, слиянию в `main` и последующему развитию на базе новой компонентной базы.
```

---

## 🚀 Блок команд для фиксации (скопируй целиком)

```bash
cd /home/lin/Scripts/MH-CONTROL/Repo
git add README.md docs/CHANGELOG.md docs/PROJECT_MANIFEST.md
git commit -m "docs: v1.1.2 — SRP refactoring, yaml_preview extraction, scroll sync, URL highlight fix"
git push
```

---

Готово, Корбен! Все три файла документации полностью обновлены до актуального состояния v1.1.2. Жду подтверждения «готово»! 🚀
