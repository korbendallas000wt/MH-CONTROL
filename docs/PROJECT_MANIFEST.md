=== НАЧАЛО ===
# MH-CONTROL — Project Manifest (Универсальная памятка)

ЦЕЛЬ ПРОЕКТА:
Модульное приложение на PyQt6 для управления Mihomo (Clash Meta) на Manjaro Linux.
Агрегирует прокси, управляет подписками, настраивает правила и мониторит трафик через единый GUI с вкладками.

АРХИТЕКТУРА (оболочка + 4 UI-модуля + ядро):
1. main_window.py [✅ v1.0.6] — Диспетчер. LoadingSplash, асинхронная инициализация виджетов, pyqtSignal-маршрутизация, closeEvent. Без бизнес-логики.
2. proxy_sources.py [✅ v2.1.0] — SRP-агрегатор. Парсинг источников, скрытый QWebEngineView, инкрементальное обогащение, защита PROTECTED-полей.
3. proxy_selector.py [✅ v0.9.3] — Верификация. 4 режима проверок, ColumnFilterDialog, GEO-batch, Safe-Write/Overwrite, экспорт с gatekeeper.
4. proxy_monitor.py [✅ v0.2.0] — Монитор. Поллер /connections, zombie-фильтр, двойной клик → inspect_requested(slug).
5. proxy_inspector.py [✅ v0.24.2] — Инспектор. 4x QGroupBox, нативная тема, умные апдейты (пинг/GEO/тип), GEO-diff, functools.partial для потоков.
ЯДРО:
- core/db_proxy.py [✅ v0.2.0] — Единый шлюз данных. Атомарная запись, потокобезопасный кэш, batch-патчи, reset_cache().
- core/proxy_utils.py [✅ v0.2.0] — APIClient (retry, timeout, proxies=None), утилиты _fmt_*, списки игнора.
- core/gui_utils.py [✅ v0.2.1] — ColumnFilterDialog, SortableItem, animate_test_cell.
- core/path_manager.py [✅ v1.0.0] — resolve(), автопоиск бинарника/конфига, кэш путей.
КОНТРАКТЫ:
- Данные: Все модули читают/пишут только через core/db_proxy. Прямой доступ к JSON запрещён.
- Сеть: Все запросы к 127.0.0.1:9090 и ip-api.com идут через APIClient. Сырые requests/socket запрещены в UI.
- Сигналы: inspect_requested(str) → load_proxy(slug) | back_requested() → setCurrentIndex(_last_tab).
- Потоки: Каждый виджет управляет своим threading.Event(). Глобального stop_flag нет. Межпоточные вызовы UI → только functools.partial / QTimer.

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
