# Установка и запуск

Сервис распространяется готовым образом в **GitHub Container Registry**, так что ничего клонировать и собирать не нужно — достаточно положить три файла в пустую папку и запустить.

1. Создайте папку и скачайте файлы:
   ```bash
   mkdir remnawave-routing-updater && cd remnawave-routing-updater
   curl -O https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/docker-compose.yml
   curl -o .env https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/.env.example
   curl -o my-template.json https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/template.json
   ```

2. Настройте конфигурацию:
   ```bash
   nano .env
   ```
   *Вставьте ваш `API_TOKEN`, укажите `PANEL_URL` и включите нужных клиентов (`ENABLE_HAPP` / `ENABLE_INCY` / `ENABLE_DODO` / `ENABLE_V2RUN`). Для INCY также задайте `AUTOROUTING_URL`.*

3. Отредактируйте свой шаблон роутинга `my-template.json`:
   ```bash
   nano my-template.json
   ```
   Добавьте свои правила (`DirectSites`, категории гео-баз и т.д.). **Внимание:** поле `LastUpdated` добавлять не нужно — скрипт генерирует его сам.

4. Запустите сервис (образ скачается из GHCR):
   ```bash
   docker compose up -d
   ```

5. Просмотр логов:
   ```bash
   docker logs -f remna-routing-updater
   ```

Обновление в будущем — подтянуть свежий образ и пересоздать: `docker compose pull && docker compose up -d`.

## Собрать из исходников (для разработки)

Если нужно править код — склонируйте репозиторий и собирайте локально. Замените строку `image:` в `docker-compose.yml` на `build: .`, затем:

```bash
git clone https://github.com/3APA3A-3AHO3A/remnawave-routing-updater.git
cd remnawave-routing-updater
cp .env.example .env && nano .env
cp template.json my-template.json && nano my-template.json
docker compose up -d --build
```
> 💡 Работаем именно с `my-template.json` (не отслеживается git), чтобы правки не конфликтовали при `git pull`; `template.json` остаётся эталоном.

## Проверка, что всё работает

В логах при успешном запуске вы увидите строки вида (сообщения выводятся на английском):
```
Service started. Interval: 21600 sec. | API: https://panel.your-domain.com | Happ: on, Incy: off, DoDo: off, v2run: off | Geo mirror: off, Stamp: interval
File /app/output/routing.json saved successfully.
✅ Remnawave database updated successfully! Happ: field set, 1 rule(s) updated
```
Файл `./output/routing.json` должен появиться на диске, а по адресу `https://sub.your-domain.com/routing.json` (после [настройки веб-сервера](reverse-proxy.md)) отдаваться валидный JSON.

Контейнер также сообщает Docker свой health-статус: `docker ps` покажет `healthy` после первого успешного цикла и `unhealthy`, если цикл завис дольше, чем на один интервал обновления — удобно для `restart: unless-stopped` и внешнего мониторинга.
