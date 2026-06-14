# MH-CONTROL — Project Manifest

## ЦЕЛЬ ПРОЕКТА

Модульное приложение на PyQt6 для управления Mihomo (Clash Meta) на Manjaro Linux. Агрегирует прокси, управляет подписками, настраивает правила и мониторит трафик через единый GUI с вкладками.

---

## АРХИТЕКТУРА

### Оболочка + 4 UI-модуля + ядро

| Модуль | Версия | Роль |
|--------|--------|------|
| `main_window.py` | v1.0.8 | Диспетчер. LoadingSplash, асинхронная инициализация виджетов, pyqtSignal-маршрутизация, closeEvent. Без бизнес-логики. |
| `proxy_sources.py` | v2.1.0 | SRP-агрегатор. Парсинг источников, скрытый QWebEngineView, инкрементальное обогащение, защита PROTECTED-полей. |
| `proxy_selector.py` | v1.0.7 | Верификация. 4 режима проверок, ColumnFilterDialog, GEO-batch, Safe-Write/Overwrite, экспорт с gatekeeper. |
| `proxy_monitor.py` | v0.6.0 | Монитор. Поллер /connections, zombie-фильтр, диапазонные фильтры, toggle DIRECT, двойной клик → inspect_requested. |
| `proxy_inspector.py` | v1.0.4 | Инспектор. 4x QGroupBox, делегирование тестов ядру, умные апдейты (пинг/GEO/тип), GEO-diff, functools.partial. |

### Ядро (core/)
| Модуль | Версия | Роль |
|--------|--------|------|
| `core/db_proxy.py` | v0.2.0 | Единый шлюз данных. Атомарная запись, потокобезопасный кэш, batch-патчи. |
| `core/test_runner.py` | v1.0.2 | Универсальный тестовый диспетчер. Режимы status/ping/type/geo, rolling-average, batch-запись. |
| `core/mihomo_api.py` | v1.3.0 | Клиент API Mihomo. Retry, маппинг провайдеров, физическое удаление нод из YAML. |
| `core/proxy_parsers.py`| v0.1.2 | Фабрика парсеров URI. Поддержка VMESS, VLESS (Reality), Trojan, SS, Hysteria2. |
| `core/content_extractor.py`| v1.0.1 | Детектор форматов. Отсечение HTML-мусора, парсинг YAML и raw-текста. |
| `core/proxy_exporter.py`| v1.0.1 | Экспорт в YAML. Сохранение вложенных словарей транспорта, атомарная запись. |
| `core/source_worker.py`| v1.0.2 | Фоновая обработка источников. Делегирован из UI, инкрементальное обогащение. |
| `core/proxy_query.py` | v1.0.2 | Движок выборки нод. Пресеты, O(N) фильтрация, сортировка, лимитирование. |
| `core/gui_utils.py` | v0.3.0 | ColumnFilterDialog (числовые диапазоны), apply_column_filter, анимации. |
| `core/proxy_utils.py` | v0.3.1 | Утилиты форматирования, константы (исправлена циклическая зависимость). |
| `core/path_manager.py` | v1.0.0 | Автопоиск путей, валидация структуры, кэш settings.json. |

---

## ПРИНЦИПЫ АРХИТЕКТУРЫ

| Принцип | Реализация | Выгода |
|---------|------------|--------|
| **UI = View** | Вкладки не делают requests/socket, только отрисовка и маршрутизация сигналов | Устранение UI-фризов, безопасность потоков |
| **Ядро = Бизнес-логика** | Тесты, фильтрация, выборка нод и API-запросы вынесены в core/ | Переиспользование, изоляция багов |
| **БД = Транзакции** | Атомарная запись .tmp → os.replace, batch-патчи, кэш с _DB_LOCK | 0 потерь данных, снижение IOPS в 50-100× |
| **Сигнальная шина** | pyqtSignal для навигации и передачи данных между вкладками | Слабая связность, безопасное переключение контекста |
| **Потоки = Event** | threading.Event передаётся явно, self.parent() в воркерах запрещён | Предсказуемая остановка, 0 гонок при закрытии |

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

- Все проверки (status/ping/type/geo) делегируются в **core/test_runner.py**
- Safe-write логика: `write_mode=1` (только пустые поля), `write_mode=2` (перезапись)
- Batch-накопление патчей в памяти, единая запись в конце сессии
- Защита PROTECTED-полей: `created_at`, runtime-метрики

---

## ПУТИ И КОНФИГУРАЦИЯ

### Mihomo

- Конфиг: `~/.config/mihomo/config.yaml`
- Провайдеры: `~/.config/mihomo/providers/`
- API: `http://127.0.0.1:9090` (endpoints: /configs, /providers, /proxies, /connections, /logs)

### Проект

- Данные: `./proxy/` (master_proxy_db.json, black.txt, dead.txt)
- Реестры: `./Sources/` (sources_registry.json, settings.json, query_presets.json)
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
| Полл соединений (/connections) | 2.0 сек | Zombie-фильтр >5s без трафика |
| Память (idle) | ~180-220 MB | Стабильно, утечек не обнаружено |

---

## ПЛАН РАЗВИТИЯ (ROADMAP)

### Высокий приоритет

- **settings_manager.py**: режим Mihomo (rule/global/direct), темы, пути, тоггл поллера
- **Индикатор режима** в статус-баре (rule/global/direct)

### Средний приоритет

- **ИИ-описание процессов/хостов** через встроенный QWebEngineView
- **Оптимизация сплэш-экрана**: GIF <1MB, fallback на текст

### Низкий приоритет

- **Системный поллер ss -tunap** (опционально, требует sudo/Polkit)
- **Экспорт правил маршрутизации** в YAML

---

