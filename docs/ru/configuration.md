# Настройки

Все параметры задаются в файле `.env` (создаётся из `.env.example`):

| Переменная | Назначение | По умолчанию |
| --- | --- | --- |
| `PANEL_URL` | URL вашей панели (с `https://`, без слеша в конце) | `http://remnawave:3000` |
| `API_TOKEN` | Токен API Remnawave (обязательно) | — |
| `PANEL_VERSION` | Мажорная версия панели: `auto`, `2` или `3` | `auto` |
| `ENABLE_HAPP` | Включить поддержку Happ (обновляет или создаёт правило Happ) | `true` |
| `ENABLE_INCY` | Включить поддержку INCY (обновляет или создаёт правило Incy) | `true` |
| `ENABLE_DODO` | Включить поддержку DoDo (обновляет или создаёт правило DoDo — выше правила Happ) | `true` |
| `ENABLE_V2RUN` | Включить поддержку iOS-приложения v2run (обновляет или создаёт правило v2run) | `true` |
| `HAPP_RULE_MATCH` / `INCY_RULE_MATCH` / `DODO_RULE_MATCH` / `V2RUN_RULE_MATCH` | Подстрока для поиска правила клиента по имени (без учёта регистра) | `happ` / `incy` / `dodo` / `v2run` |
| `HAPP_EXTRA_RULES` | Полные имена других правил через запятую, в которые тоже писать `routing` Happ (например, общее `Xray`); только обновляются | — |
| `CREATE_MISSING_RULES` | Создавать правило Happ / INCY / DoDo / v2run, если подходящего нет (над правилом, которое отвечает клиенту сейчас) | `true` |
| `HAPP_RESPONSE_TYPE` / `INCY_RESPONSE_TYPE` / `DODO_RESPONSE_TYPE` / `V2RUN_RESPONSE_TYPE` | `responseType` только для автосоздаваемых правил; пусто = как у правила, которое отвечает клиенту сейчас | — (наследуется) |
| `CLEAR_LEGACY_HAPP_ROUTING` | Только панель 2.x: обнулить legacy-поле `happRouting` | `false` |
| `AUTOROUTING_URL` | Ссылка, по которой веб-сервер отдаёт `routing.json` (опционально; включает `autorouting` у INCY и ссылку на файл для DoDo — без неё только `routing`) | — (не задан) |
| `UPDATE_INTERVAL_SECONDS` | Интервал обновления в секундах | `21600` (6 часов) |
| `REQUEST_TIMEOUT_SECONDS` | Таймаут HTTP-запросов к API | `30` |
| `RETRY_ATTEMPTS` | Число попыток при сетевой ошибке | `3` |
| `GEO_MIRROR_ENABLED` | Качать `geoip.dat` / `geosite.dat` на этот сервер | `false` |
| `GEOIP_URL` / `GEOSITE_URL` | Публичные URL `.dat`, которые уходят клиентам (пусто или адрес-пример = дефолт из шаблона) | — |
| `GEOIP_SOURCE_URL` / `GEOSITE_SOURCE_URL` | Откуда сервер берёт базы | GitHub Loyalsoldier |
| `STAMP_MODE` | Метка `LastUpdated`: `interval` или `on_geo_change` | `interval` |
| `GEO_TRIM_ENABLED` | Отдавать только категории из шаблона (серверный `UseChunkFiles`) | `false` |
| `INCY_GEO_AUTO_UPDATE` | Писать в правило INCY хэдер `routing-geo-update-interval` = `UPDATE_INTERVAL_SECONDS` в часах; действует только при включённом зеркале и заданных `GEOIP_URL` / `GEOSITE_URL` | `true` |
