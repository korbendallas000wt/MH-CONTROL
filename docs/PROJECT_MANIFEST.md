=== НАЧАЛО ===
# MH-CONTROL — Project Manifest (Универсальная памятка)

ЦЕЛЬ ПРОЕКТА:
Модульное приложение на PyQt6 для управления Mihomo (Clash Meta) на Manjaro Linux.
Агрегирует прокси, управляет подписками, настраивает правила и мониторит трафик через единый GUI с вкладками.

АРХИТЕКТУРА (5 модулей):
1. proxy_manager_module.py [ГОТОВ] — Сбор, валидация, скоринг прокси из внешних/локальных источников. Вход: URL/файлы. Выход: pool.json + cleaned-proxies.yaml.
2. yaml_sources_manager.py [ГОТОВ] — Управление proxy-providers Mihomo. Добавление/удаление/обновление подписок. Вход: yaml-файл/URL. Выход: правка config.yaml + вызов API.
3. settings_manager.py [В ПЛАНЕ] — Единый интерфейс настроек Mihomo: правила, DNS, геоданные, логирование, режимы работы. Синхронизация config.yaml <-> GUI <-> API.
4. proxy_selector.py [В ПЛАНЕ] — Ручной выбор прокси из ~100 рабочих IP. Таблица с фильтрами по стране, типу, пингу, скорости. Вход: pool.json. Выход: выбор прокси -> запись в конфиг.
5. proxy_inspector.py [✅ ГОТОВ v0.14.1] — Live-мониторинг + инспектор. Raw-data архитектура, split-трафик, Stateful View, приборная панель, SVG-флаги, контекстное меню хостов. Вход: имя прокси. Выход: детализация + JSON. Ограничения: порт из API, GEO IPv6.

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
