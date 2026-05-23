=== НАЧАЛО ===
# MH-CONTROL — Project Manifest (Универсальная памятка)

ЦЕЛЬ ПРОЕКТА:
Модульное приложение на PyQt6 для управления Mihomo (Clash Meta) на Manjaro Linux.
Агрегирует прокси, управляет подписками, настраивает правила и мониторит трафик через единый GUI с вкладками.

АРХИТЕКТУРА (модули + ядро):
1. proxy_manager.py [✅ ГОТОВ v2.0.3] — Агрегатор источников. Только добавляет новые записи со статусом pending/unknown. Выход: batch_update_proxy() → master_proxy_db.json.
2. proxy_selector.py [✅ ГОТОВ v0.4.1] — Интерактивная верификация: 3 режима, GEO-batch, усреднение пинга, умный flush, Safe-Write детекция типов, фильтрация по колонкам, экспорт с валидацией типов. Контракт: load_master_db() → фильтрация → batch_update_proxy().
3. proxy_inspector.py [🔄 В МИГРАЦИИ v0.14.1] — Лёгкий фоновый опрос через Mihomo API (/connections, /proxies/{name}/delay). Без TCP/GEO. Требуется патч на чтение из master_proxy_db.json.
4. settings_manager.py [В ПЛАНЕ] — Управление расписанием: кулдауны, ночной рефреш, автоочистка dead, приоритизация. Вызов db_proxy через внутренние таймеры.
ЯДРО:
- core/db_proxy.py [✅ ГОТОВ v0.2.0] — Единый шлюз: атомарная запись, потокобезопасный кэш, fallback при повреждении, batch-операции. Все модули пишут только через его методы.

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
