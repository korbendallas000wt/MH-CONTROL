=== НАЧАЛО ===
# MH-CONTROL — Project Manifest (Универсальная памятка)

ЦЕЛЬ ПРОЕКТА:
Модульное приложение на PyQt6 для управления Mihomo (Clash Meta) на Manjaro Linux.
Агрегирует прокси, управляет подписками, настраивает правила и мониторит трафик через единый GUI с вкладками.

АРХИТЕКТУРА (оркестратор + модули + ядро):
1. main_window.py [✅ v1.0.3] — Диспетчер. Маршрутизация сигналов: monitor.inspect_requested → inspector.load_proxy(), inspector.back_requested → monitor. Изолированные stop_flag.
2. proxy_manager.py [✅ v2.0.5] — Агрегатор. Парсинг источников, Safe-Enrichment, запись только новых/пустых полей.
3. proxy_selector.py [✅ v0.7.0] — Верификация. 3 режима, GEO-batch, фильтрация колонок, экспорт с gatekeeper типов.
4. proxy_monitor.py [✅ v0.1.0] — Монитор. Поллер /connections, таблица сессий, сортировка/фильтрация, контекстное меню хостов → сигнал inspect_requested(slug).
5. proxy_inspector.py [✅ v0.18.0] — Инспектор. Детальный анализ: пинг (on-demand), GEO (ip-api.com), история, флаги. Вход: load_proxy(slug). Выход: сигнал back_requested.
ЯДРО:
- core/db_proxy.py [✅ v0.2.0] — Единый шлюз данных. Атомарная запись, потокобезопасный кэш, batch-патчи, reset_cache().
- core/proxy_utils.py [✅ v0.1.0] — Переиспользуемые утилиты: _fmt_bytes, _fmt_duration, HOST_CHECK_SERVICES, IGNORE_NAMES.
КОНТРАКТЫ:
- Все модули читают/пишут только через core/db_proxy. Прямой доступ к master_proxy_db.json запрещён.
- Сигналы: inspect_requested(str) → загрузка в инспектор, back_requested() → возврат в монитор.
- Потокобезопасность: каждый виджет управляет своим threading.Event(), нет общей памяти между потоками.

ОБЩИЕ КОНТРАКТЫ И ПУТИ:
- Mihomo конфиг: ~/.config/mihomo/config.yaml
- Провайдеры: ~/.config/mihomo/providers/
- Данные проекта: ./proxy/ (pool.json, black.txt, dead.txt)
- Реестры: ./Sources/ (sources_registry.json, providers_registry.json)
- Генерация: ./generated/ (mihomo-pool.yaml, cleaned-proxies.yaml)
- API: http://127.0.0.1:9090 (endpoints: /configs, /providers, /proxies, /logs)
- Кэш прокси: ./proxy/pool-proxy.json (формат: {"имя_прокси": "IP"}, обновляется CleanWorker)

ТЕХНИЧЕСКИЙ СТЕК:
- Python 3.10+, PyQt6, pyyaml, requests, socket
- Фоновые задачи: QThread + ThreadPoolExecutor
- Хранение: JSON (реестры/кэш), YAML (конфиги/прокси)
- Git: ветка dev (разработка), main (релизы). Коммиты: feat/fix/refactor/docs/chore.

ПЛАН РАЗВИТИЯ:
- Вынос общих утилит в папку core/ (API-клиент, логгер, пути)
- Сборка единой оболочки gui/ с QTabWidget
- Поочередная разработка модулей 3, 4, 5
- Интеграция в единое приложение

БЫСТРЫЙ СТАРТ ДЛЯ НОВОГО ЧАТА (скопируй это в первое сообщение ассистенту):
Проект: MH-CONTROL — модульный менеджер для Mihomo на Manjaro Linux.
Язык: Python + PyQt6. Git: ветка dev.
Готово: 1) proxy_manager_module.py (агрегатор прокси, pool.json -> YAML) 2) yaml_sources_manager.py (менеджер подписок, providers в config.yaml)
В работе: 3) settings_manager (настройки Mihomo) 4) proxy_selector (ручной выбор из ~100 прокси с фильтрами) 5) proxy_inspector (детализация прокси)
Контракты: данные в ./proxy/ и ./Sources/, API на 127.0.0.1:9090.
Предпочтения: комментарии вне bash-блоков, компактные описания, модульность, без воды.
=== КОНЕЦ ===
