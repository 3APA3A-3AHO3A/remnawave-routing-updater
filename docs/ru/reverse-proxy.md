# Веб-сервер (reverse proxy)

**Зачем это нужно?** Функция `autorouting` в клиенте INCY периодически скачивает `routing.json` по прямой ссылке, а — если включено [зеркало баз](geo-databases.md) — клиенты так же качают `geoip.dat` / `geosite.dat`. Скрипт пишет все эти файлы в локальную папку `./output`; ваш веб-сервер отдаёт их по публичным адресам.

Отдавайте их с **домена вашей подписки** — клиент и так обновляет подписку по этому домену, значит эти файлы логично держать на том же хосте. В примерах используются `https://sub.your-domain.com/routing.json`, `…/geoip.dat` и `…/geosite.dat`.

> ⚠️ **Публичные адреса обязаны в точности совпадать с `AUTOROUTING_URL` / `GEOIP_URL` / `GEOSITE_URL` в вашем `.env`,** иначе клиент молча уйдёт на дефолт или не заработает.

Примеры дополняют официальные схемы reverse proxy от Remnawave ([docs.rw/install/reverse-proxies](https://docs.rw/install/reverse-proxies/)), где документированы **Caddy, Nginx, Traefik и Angie**. Сам Remnawave должен жить на корне домена/сабдомена (работа на суб-пути не поддерживается), но отдавать рядом несколько своих статических файлов это не запрещает — приложение остаётся на `/`, мы лишь выделяем `/routing.json` и два пути `.dat`. `routing.json` отдаётся с `Cache-Control: no-store` (всегда свежий), а редко меняющиеся `.dat` кэшируются. Во всех примерах предполагается официальный контейнер подписки `remnawave-subscription-page` на порту `3010`.

> Блоки `.dat` нужны **только если `GEO_MIRROR_ENABLED=true`**. Не используете зеркало? Пропустите их и отдавайте один `/routing.json`.

> ⚠️ **Ловите `geoip`/`geosite` широко, а не только `\.dat$`.** Клиент перед скачиванием ещё пробует `<файл>.dat.sha256`. Если location матчит только `.dat`, этот запрос проваливается в `location /` и проксируется на бэкенд подписки (порт `3010`) — поток таких запросов может его перегрузить и сломать реальное обновление подписок. Широкий матч `^/(geoip|geosite)\.` держит все гео-запросы на nginx и отдаёт **статический 404** на отсутствующую контрольную сумму (ровно как GitHub — сумма необязательна).

> Используете HAProxy впереди? Обычно это TCP/port-балансировщик, а не HTTP-прокси — терминируйте HTTPS на Nginx/Caddy/Angie позади него и отдавайте эти пути там, по подходящему примеру ниже.

> 📦 **Панель 3.x: включите сжатие на прокси.** С Remnawave 3.0.0 панель больше не сжимает тело ответа сама. В Caddy добавьте `encode` в оба блока сайта; в Nginx — `gzip on;` и список `gzip_types`, включающий `application/json` и `text/plain`. За CDN действуйте по его документации — обычно сжимает он сам.

После настройки проверьте:
```bash
curl -I https://sub.your-domain.com/routing.json   # 200, Content-Type: application/json, Cache-Control: no-store
curl -I https://sub.your-domain.com/geoip.dat      # 200, Content-Type: application/octet-stream  (только при зеркале)
```

## Nginx и Angie

Angie — форк Nginx, поэтому один и тот же блок подходит обоим. Добавьте его в `server { ... }`, который обслуживает ваш домен подписки, *перед* основным `location /`.

### Вариант А: прокси на сервере (без Docker)
```nginx
location = /routing.json {
    alias /opt/remnawave-routing-updater/output/routing.json;
    types { } default_type application/json;
    add_header Cache-Control "no-store" always;
}

# Гео-базы — только если GEO_MIRROR_ENABLED=true
location ~ ^/(geoip|geosite)\. {
    root /opt/remnawave-routing-updater/output;
    default_type application/octet-stream;
    add_header Cache-Control "public, max-age=86400";
    try_files $uri =404;
}
```
*Примените:* `nginx -s reload` (или `angie -s reload`)

### Вариант Б: прокси работает в Docker
1. Прокиньте папку `output` внутрь контейнера прокси (его `docker-compose.yml`):
```yaml
    volumes:
      - /opt/remnawave-routing-updater/output:/usr/share/nginx/routing_output:ro
```
*Пересоздайте:* `docker compose up -d`
2. Укажите в location внутренний путь:
```nginx
location = /routing.json {
    alias /usr/share/nginx/routing_output/routing.json;
    types { } default_type application/json;
    add_header Cache-Control "no-store" always;
}

# Гео-базы — только если GEO_MIRROR_ENABLED=true
location ~ ^/(geoip|geosite)\. {
    root /usr/share/nginx/routing_output;
    default_type application/octet-stream;
    add_header Cache-Control "public, max-age=86400";
    try_files $uri =404;
}
```
*Примените:* перезагрузите контейнер прокси (`docker exec <proxy> nginx -s reload`).

## Caddy

> ⚠️ **Важно:** оберните раздачу файла в блок `handle`, иначе `reverse_proxy` перехватит запрос.

### Вариант А: Caddy на сервере (без Docker)
```caddyfile
https://sub.your-domain.com {
    # 1. Отдаём статический JSON
    @routing path /routing.json
    handle @routing {
        root * /opt/remnawave-routing-updater/output
        file_server
        header Content-Type application/json
        header Cache-Control no-store
    }

    # 2. Гео-базы — только если GEO_MIRROR_ENABLED=true
    @geo path /geoip.dat* /geosite.dat*
    handle @geo {
        root * /opt/remnawave-routing-updater/output
        file_server
        header Content-Type application/octet-stream
        header Cache-Control "public, max-age=86400"
    }

    # 3. Весь остальной трафик идёт на страницу подписки
    reverse_proxy * http://127.0.0.1:3010
}
```
*Примените:* `systemctl reload caddy`

### Вариант Б: Caddy в Docker
1. Прокиньте папку `output` внутрь контейнера Caddy:
```yaml
    volumes:
      - /opt/remnawave-routing-updater/output:/usr/share/caddy/routing_output:ro
```
*Пересоздайте:* `docker compose up -d`
2. Укажите в `root *` внутренний путь, а прокси — на контейнер подписки по имени:
```caddyfile
https://sub.your-domain.com {
    @routing path /routing.json
    handle @routing {
        root * /usr/share/caddy/routing_output
        file_server
        header Content-Type application/json
        header Cache-Control no-store
    }

    # Гео-базы — только если GEO_MIRROR_ENABLED=true
    @geo path /geoip.dat* /geosite.dat*
    handle @geo {
        root * /usr/share/caddy/routing_output
        file_server
        header Content-Type application/octet-stream
        header Cache-Control "public, max-age=86400"
    }

    reverse_proxy * http://remnawave-subscription-page:3010
}
```
*Примените:* `docker exec -w /etc/caddy имя_контейнера_caddy caddy reload`

## Traefik

Traefik — это прокси, а не файловый сервер, поэтому запустите крошечный контейнер для раздачи файлов в той же сети `remnawave-network` и направьте на него `/routing.json` (а при включённом зеркале — и гео-базы). Контейнер и так монтирует всю папку `./output`, так что доступны все три файла:
```yaml
  routing-file:
    image: nginx:alpine
    container_name: remna-routing-file
    restart: unless-stopped
    networks:
      - remnawave-network
    volumes:
      - /opt/remnawave-routing-updater/output:/usr/share/nginx/html:ro
```
Официальная схема Traefik у Remnawave использует **file-provider** (файл динамической конфигурации), поэтому добавьте роутер туда:
```yaml
http:
  routers:
    routing-json:
      rule: "Host(`sub.your-domain.com`) && Path(`/routing.json`)"
      entryPoints:
        - https
      service: routing-file
      priority: 1000          # выигрываем у роутера подписки на этом пути
      tls:
        certResolver: letsencrypt
      middlewares:
        - routing-nostore
    # Гео-базы — только если GEO_MIRROR_ENABLED=true (кэшируются, отдельный middleware)
    geo-files:
      rule: "Host(`sub.your-domain.com`) && (Path(`/geoip.dat`) || Path(`/geoip.dat.sha256`) || Path(`/geosite.dat`) || Path(`/geosite.dat.sha256`))"
      entryPoints:
        - https
      service: routing-file
      priority: 1000
      tls:
        certResolver: letsencrypt
      middlewares:
        - geo-cache
  services:
    routing-file:
      loadBalancer:
        servers:
          - url: "http://remna-routing-file:80"
  middlewares:
    routing-nostore:
      headers:
        customResponseHeaders:
          Cache-Control: "no-store"
    geo-cache:
      headers:
        customResponseHeaders:
          Cache-Control: "public, max-age=86400"
```
Подставьте свои `entryPoints`/`certResolver` из `traefik.yml`. *Пересоздайте:* `docker compose up -d`

> Если ваш Traefik использует провайдер Docker-лейблов, вместо YAML выше повесьте эквивалентные лейблы на сервис `routing-file`: роутер `routing-json` (`...rule=…Path(/routing.json)`, `...priority=1000`, `...service=routing-file`, `...loadbalancer.server.port=80`, middleware `routing-nostore`) и — при включённом зеркале — роутер `geo-files` (`...rule=…Path(/geoip.dat)||Path(/geoip.dat.sha256)||Path(/geosite.dat)||Path(/geosite.dat.sha256)`, тот же сервис, middleware `geo-cache`).
