## PROJECT_MANIFEST.md

```markdown
# MH-CONTROL — манифест проекта

Этот документ — карта модулей, форматов данных и зависимостей. Читается в начале каждой сессии для быстрого входа в контекст.

## Архитектура

Приложение разделено на слои:

1. **UI-слой** — 6 Qt6-виджетов (main_window + 5 вкладок), отвечают только за отрисовку и маршрутизацию сигналов
2. **core/** — ядро, бизнес-логика без привязки к UI, не импортирует Qt
3. **Sources/** — конфигурационные файлы (схема, пресеты, реестры)
4. **proxy/** — runtime-данные (БД, чёрные списки), исключены из git
5. **generated/** — артефакты экспорта (YAML-файлы для Mihomo)

Принцип: **UI не делает сетевых запросов и не работает с БД напрямую**. Вся логика делегируется в `core/` через сигналы и воркеры.

## Карта модулей ядра

### Управление данными

| Модуль | Версия | Назначение |
|--------|--------|-----------|
| `core/db_proxy.py` | v0.2.0 | Единый слой доступа к `master_proxy_db.json`. Потокобезопасный кэш, атомарная запись (.tmp → os.replace), batch-патчи, защита от повреждения |
| `core/config_manager.py` | v2.0.2 | Модель "массив пар" для работы с `config.yaml`. Парсинг, валидация, генерация YAML, виртуальные пары для несхемных блоков |
| `core/schema_manager.py` | v1.1.0 | Управление схемой `mihomo_schema.json`. Миграция, синхронизация с файловой системой, добавление/удаление провайдеров |
| `core/preset_manager.py` | v1.0.0 | CRUD пресетов выборки. Валидация, генерация имён файлов, применение через `proxy_query` |

### Сетевое взаимодействие

| Модуль | Версия | Назначение |
|--------|--------|-----------|
| `core/mihomo_api.py` | v1.4.1 | Клиент API Mihomo (127.0.0.1:9090). Retry-логика, маппинг провайдеров, физическое удаление нод из YAML, update_config |
| `core/source_worker.py` | v1.0.3 | Фоновая обработка источников. Скачивание, парсинг, инкрементальное обогащение БД с защитой PROTECTED-полей |
| `core/test_runner.py` | v1.0.3 | Универсальный тестовый диспетчер. 5 режимов (status/ping/type/geo/mihomo_validation), rolling-average, batch-запись |

### Обработка прокси

| Модуль | Версия | Назначение |
|--------|--------|-----------|
| `core/proxy_parsers.py` | v0.1.2 | Фабрика парсеров URI (VMESS, VLESS, Trojan, SS, Hysteria). Защита от аномалий, валидация обязательных полей |
| `core/content_extractor.py` | v1.0.1 | Детектор форматов. Отсечение HTML-мусора, парсинг YAML, raw-текста, master_proxy_db.json |
| `core/proxy_exporter.py` | v1.0.1 | Безопасный экспорт в YAML. Отсечение мусорных полей БД, сохранение вложенных словарей транспорта |
| `core/proxy_query.py` | v1.0.2 | Движок выборки нод. Пресеты, O(N) фильтрация, сортировка, лимитирование |

### UI-компоненты

| Модуль | Версия | Назначение |
|--------|--------|-----------|
| `core/gui_utils.py` | v0.7.0 | ColumnFilterDialog, SchemaKeySelectorDialog, ClickableGroupBox, apply_column_filter, анимации |
| `core/yaml_preview.py` | v1.1.2 | 3-уровневая подсветка YAML (active/modified/saved), read_widget_value, фабрики виджетов |
| `core/path_manager.py` | v1.0.0 | Автопоиск путей, валидация структуры, кэш settings.json |
| `core/proxy_utils.py` | v0.3.1 | Утилиты форматирования, константы (IGNORE_NAMES, HOST_CHECK_SERVICES) |
| `core/diagnose_proxy.py` | v1.0.0 | CLI-инструмент для диагностики одиночного URI. Парсинг, генерация YAML, TCP-проверка |

## Форматы данных

### proxy/master_proxy_db.json — основная БД прокси

```json
{
  "slug_89_110_98_72_9050": {
    "ip": "89.110.98.72",
    "port": 9050,
    "type": "socks5",
    "server": "89.110.98.72",
    "status": "alive",
    "latency": 245,
    "latency_avg": 238.5,
    "latency_min": 180,
    "latency_max": 310,
    "ping_samples": 15,
    "geo": {
      "country": "Russia",
      "city": "Moscow",
      "region": "Moscow",
      "org": "MTS",
      "asn": 8359
    },
    "provider": "socks5.txt",
    "source": "/home/lin/Documents/Proxy/socks5.txt",
    "stack_valid": true,
    "last_check": "2026-12-08T10:30:00",
    "created_at": "2026-12-01T15:00:00"
  }
}
```

**Защищённые поля (PROTECTED):**
- `status`, `alive`, `delay`, `latency`, `lat_avg`, `lat_min`, `lat_max`
- `ping_samples`, `history`, `geo`, `last_check`, `score`
- `udp`, `xudp`, `tfo`, `tls`, `source`, `created_at`, `stack_valid`

Эти поля не перезаписываются при инкрементальном обогащении из новых источников.

### Sources/mihomo_schema.json — схема конфигурации

```json
[
  {
    "id": 10,
    "key": "allow-lan",
    "label": "Разрешить подключения из LAN",
    "type": "bool",
    "default": true,
    "group": "🌐 Основные",
    "tooltip": "Позволяет другим устройствам в сети использовать этот прокси"
  },
  {
    "id": 60,
    "key": "tun",
    "label": "TUN Адаптер (секция)",
    "type": "section_marker",
    "group": "🛡️ TUN Адаптер"
  }
]
```

**Типы виджетов:**
- `bool` → QCheckBox
- `int` → QSpinBox (с min/max)
- `enum` → QComboBox (с options)
- `string` → QLineEdit
- `list_of_strings` → QLineEdit (через запятую)
- `list_of_int` → QLineEdit (числа через запятую)
- `section_marker` → заголовок секции (без значения)

### Sources/sources_registry.json — реестр источников

```json
{
  "next_id": 415,
  "sources": {
    "1": {
      "url": "https://proxymania.su/free-proxy",
      "added_at": "2026-05-02T15:06:46",
      "total_scrapes": 44,
      "success_count": 29,
      "last_yield": 4
    }
  }
}
```

### proxy/black.txt и dead.txt — чёрные списки

Плоские текстовые файлы, один slug на строку:
```
45_130_125_192_8443
89_110_98_72_9050
```

Используются для фильтрации при парсинге новых источников.

### generated/cleaned-proxies.yaml — экспорт для Mihomo

```yaml
proxies:
  - name: 89_110_98_72_9050
    type: socks5
    server: 89.110.98.72
    port: 9050
  - name: 65_21_212_113_9050
    type: socks5
    server: 65.21.212.113
    port: 9050
```

## Контракты

### Данные

- Все модули читают/пишут **только через core/db_proxy**
- Прямой доступ к JSON запрещён
- Атомарная запись: `.tmp → os.replace()`
- Batch-операции: `batch_update_proxy()` для снижения IOPS
- Кэш: `load_master_db()` возвращает копию, `reset_cache()` для синхронизации

### Сеть

- Все запросы к `127.0.0.1:9090` идут через **core/mihomo_api.py**
- Сырые `requests`/`socket` запрещены в UI-модулях
- Retry-логика: 2 попытки, timeout 3.0s, proxies=None
- Обработка 5xx: автоматическая повторная попытка

### Конфигурация

- Все изменения в `config.yaml` проходят через **core/config_manager** (валидация + атомарная запись)
- Синхронизация с ядром через `MihomoClient.update_config`
- Защита от записи битого конфига: предварительная валидация перед сохранением
- Модель "массив пар": `parse_config_to_pairs` → редактирование → `save_config_from_pairs`

### Сигналы

| Сигнал | Отправитель | Получатель | Назначение |
|--------|------------|-----------|-----------|
| `inspect_requested(str)` | Monitor/Selector | Inspector | Открыть детальную карточку ноды |
| `back_requested()` | Inspector | MainWindow | Вернуться на предыдущую вкладку |
| `group_nodes_requested(str, list)` | Monitor | Selector | Загрузить ноды из группы Mihomo |
| `active_proxies_requested(list)` | Monitor | Selector | Показать активные прокси из соединений |
| `row_done(int, int, int, int, int)` | SourceWorker | Sources | Обновить статистику строки |
| `progress(str)` | TestWorker/SourceWorker | UI | Сообщение о прогрессе |
| `all_done(dict)` | TestWorker | UI | Статистика завершения тестов |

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

## Пути и конфигурация

### Mihomo

- Конфиг: `~/.config/mihomo/config.yaml`
- Провайдеры: `~/.config/mihomo/providers/`
- API: `http://127.0.0.1:9090` (endpoints: /configs, /providers, /proxies, /connections, /logs)

### Проект

- Данные: `./proxy/` (master_proxy_db.json, black.txt, dead.txt)
- Реестры: `./Sources/` (sources_registry.json, settings.json, query_presets.json, mihomo_schema.json)
- Генерация: `./generated/` (custom-preset.yaml, cleaned-proxies.yaml)
- Флаги: `./assets/flags/` (SVG, 280+)

## Технический стек

- **Python**: 3.10+
- **GUI**: PyQt6, PyQt6-WebEngine
- **Сеть**: requests, socket
- **Форматы**: JSON (реестры/кэш), YAML (конфиги/прокси)
- **Потоки**: QThread + ThreadPoolExecutor
- **Git**: ветка main (разработка и релизы). Коммиты: feat/fix/refactor/docs/chore

## Метрики производительности

| Показатель | Значение | Примечание |
|------------|----------|-----------|
| Загрузка БД (30k+ записей) | < 1.5 сек | Кэш инициализируется асинхронно через Splash |
| Тест статуса (32 потока) | ~0.8-1.2 сек/100 нод | TCP-connect, timeout 1.5s |
| GEO-batch (ip-api.com) | ~1.4 сек/45 IP | Pacing + retry, safe-write |
| Mihomo validation (15 потоков) | ~2.0 сек/100 нод | API `/proxies/{slug}/delay` |
| Полл соединений (/connections) | 2.0 сек | Zombie-фильтр >5s без трафика |
| Память (idle) | ~180-220 MB | Стабильно, утечек не обнаружено |
| Фильтрация 30k записей | ~0.02 сек | O(N), кэш БД в памяти |
| Генерация YAML-превью | O(n), без сортировки | Зависимое зеркалирование active_pairs |

## Известные проблемы и решения

### Проблема: url-test не управляется из API

**Симптом:** Группа `MH-SELECT` имеет тип `url-test`, Mihomo сам выбирает ноды, игнорирует ручное переключение через `PUT /proxies/{group}`.

**Причина:** API поддерживает принудительную смену ноды только для групп типа `select`.

**Решение:**
1. Сменить тип `MH-SELECT` с `url-test` на `select` в конфиге
2. Или перенаправить трафик через существующий `MH-INSPECT` (уже `select`)

**Влияние на UI:** Кнопка "🔁 Сменить ноду" в Inspector бесполезна без этого фикса.

### Проблема: Текущие проверки не валидируют SOCKS5 handshake

**Симптом:** `test_runner.py` проверяет только TCP-connect, но не делает SOCKS5 handshake. Mihomo получает мёртвые ноды и циклически долбит их.

**Причина:** Проверка `type` делает только initial handshake, но не CONNECT-запрос.

**Решение (в разработке):**
- Уровень 1: TCP-connect → SOCKS5 handshake → CONNECT к gstatic
- Уровень 2: HTTP GET через туннель
- Интеграция в `proxy_exporter.py` для фильтрации перед экспортом

**Время на 15k нод (16 потоков):** ~20 минут

### Проблема: 1024 ноды в выпадающем списке

**Симптом:** ComboBox с 1024 элементами неудобен для пользователя.

**Решение:**
- Добавить `QLineEdit` для фильтрации по подстроке
- TreeView с группировкой по странам/провайдерам
- Поиск по slug/IP

## Точки входа для UI (рекомендуемые сценарии)

### Старт приложения

```python
1. main_window.py → LoadingSplash.show()
2. core.path_manager.resolve() → автопоиск путей
3. MainWindow.__init__() → создание 5 вкладок
4. LoadingSplash.close() → MainWindow.show()
```

### Пользователь нажал "🟢 Проверить статус"

```python
1. proxy_selector.py → TestWorker(slugs, mode="status", write_mode=1)
2. TestWorker._run_threaded_checks() → 32 потока
3. MihomoClient.check_tcp_alive(ip, port, timeout=1.5)
4. batch_update_proxy(patches) → атомарная запись
5. Сигнал all_done → UI обновляет таблицу
```

### Пользователь нажал "💾 Экспорт YAML"

```python
1. proxy_selector.py → экспорт выделенных строк
2. core.proxy_exporter.export_to_mihomo_yaml(slugs, path)
3. Атомарная запись в generated/custom-preset.yaml
4. QMessageBox → "✅ N нод экспортировано"
```

### Пользователь нажал "🔧 Конфигуратор" → изменил настройку

```python
1. settings_manager.py → _on_ui_widget_changed(key, value)
2. active_pairs обновляется в памяти
3. generate_preview_yaml(active_pairs) → YAML-превью слева
4. Пользователь нажал "💾 В YAML"
5. save_config_from_pairs(active_pairs) → атомарная запись
6. MihomoClient.update_config(api_payload) → горячая перезагрузка
```

### Пользователь нажал "🗑️ Удалить (ЧС)" в Inspector

```python
1. proxy_inspector.py → _on_delete_clicked()
2. MihomoClient.get_active_providers_map() → найти провайдеры ноды
3. Для каждого провайдера:
   - MihomoClient.remove_proxy_from_yaml(provider, slug)
   - Физическое удаление из YAML-файла
4. db_proxy.update_proxy(slug, {"tags": "ЧС", "status": "blacklisted"})
5. MihomoClient.close_connections_by_proxy(slug)
6. MihomoClient.reload_provider(provider) для каждого провайдера
```

## Быстрый старт для нового чата

**Проект:** MH-CONTROL (Manjaro Linux, PyQt6, Python 3.10+)  
**Ветка:** main (GitHub: korbendallas000wt/MH-CONTROL)  
**Архитектура:** DB-First, модульная, сигнальная маршрутизация, SRP, модель "массив пар"  

**Ключевые файлы:**
- `main_window.py` v1.0.9 (оркестратор, LoadingSplash, 5 вкладок)
- `proxy_sources.py` v2.4.0 (SRP-агрегатор, делегирование в core)
- `proxy_selector.py` v1.0.9 (5 режимов, колонка "Стек", экспорт)
- `proxy_monitor.py` v0.6.0 (live-соединения, zombie-фильтр)
- `proxy_inspector.py` v2.2.0 (маппинг провайдеров, удаление из YAML)
- `settings_manager.py` v1.0.1 (модель "массив пар", 3-уровневая подсветка YAML)
- `core/config_manager.py` v2.0.2 (единый центр управления конфигами, виртуальные пары)
- `core/db_proxy.py` v0.2.0 (атомарная запись, кэш, batch)
- `core/test_runner.py` v1.0.3 (5 режимов, mihomo_validation)
- `core/mihomo_api.py` v1.4.1 (retry, update_config, удаление из YAML)
- `core/gui_utils.py` v0.7.0 (SchemaKeySelectorDialog, ColumnFilterDialog)

**Контракты:**
- Данные: только через core/db_proxy (прямой JSON-доступ запрещён)
- Сеть: только через core/mihomo_api (proxies=None, timeout=3s, retry=2)
- Тесты: только через core/test_runner (safe-write, batch-накопление)
- Конфиг: только через core/config_manager (модель "массив пар", валидация + атомарная запись)
- Сигналы: inspect_requested(str) ↔ load_proxy(slug) | back_requested()
- Потоки: каждый виджет → свой threading.Event; межпоточный UI → functools.partial / QTimer

**Стиль работы:**
- Отчёт → блоки документации → команды → «готово»
- Комментарии вне bash-блоков, команды копируются целиком
- Общение на «ты», режим «Тишина» по сигналу +тихо

## Заключение

Проект перешёл от стадии прототипирования к **стабильной производственной базе** с архитектурой уровня v2.0.2. Ключевое достижение — переход на модель "массив пар" для работы с конфигурацией, что обеспечило прозрачность, тестируемость и динамическую генерацию UI из схемы `mihomo_schema.json`. Все модули изолированы, контракты зафиксированы, сигнальная шина отлажена.

**Следующие шаги:**
1. Реализация E2E-проверки SOCKS5 (handshake + CONNECT + HTTP)
2. Кнопка смены ноды в Inspector (после фикса url-test → select)
3. Интеграция расписания проверок с регулярными операциями
4. Добавление CHANGELOG.md для релизного цикла

## Философия разработки (принята 2026-12-08)

### Аксиома
Нода — расходник. Цепочка — сменный ресурс.
Ценность системы = скорость пополнения пула × скорость замены цепочки,
а не живучесть отдельной ноды.

### Следствия
1. БД — поток, а не актив: churn нормален, мёртвая нода — статистика, а не баг.
2. Гейт качества на цепочке, не на ноде: «цепочка работает сейчас» + «N тёплых замен готовы».
3. Ключевые метрики: скорость пополнения пула, TTTR (time-to-replace), доля тёплых цепочек.
4. Ротация — двигатель mihomo proxy-providers (interval + health-check);
   наша задача — дешёвая и атомарная регенерация и подмена файлов провайдеров.
5. Отличие от нишевых инструментов: продаём оборот (массовый ingest + мгновенная ротация),
   а не курируемые надёжные ноды. Сомнительное качество нод — условие модели, не дефект.

### Принцип script-first
- Эксперименты живут в scripts/exp/ (exp_NN_имя.py), модули — в core/ и UI.
- Скрипт впитывает неопределённость: гипотезы, грязный парсинг, одноразовые дампы.
  Его не жалко переписывать и выбрасывать.
- Модуль впитывает стабильность: туда попадает только пережившее эксперимент и получившее контракт.
- Критерии выпуска в модуль:
  (а) гипотеза подтверждена >= 2 раз на разных данных;
  (б) время выполнения приемлемо для batch/UI;
  (в) вход/выход формализуемы.
  Далее: ТЗ -> core/ -> CHANGELOG -> bump версии.
- Эксперименты читают core/ и БД свободно; пишут в БД только с явным флагом,
  чтобы не загрязнять PROTECTED-поля.
- Журнал экспериментов: scripts/exp/README.md, по строке на эксперимент.
