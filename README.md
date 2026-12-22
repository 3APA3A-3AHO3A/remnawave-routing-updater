<p align="center">
  <img src="docs/banner.svg" alt="routing-updater — свежий роутинг geoip/geosite для Happ, INCY, DoDo и v2run в Remnawave" width="100%">
</p>

<p align="center">
  <a href="https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/3APA3A-3AHO3A/remnawave-routing-updater?label=release&color=1f6feb"></a>
  <a href="https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/3APA3A-3AHO3A/remnawave-routing-updater/ci.yml?branch=master&label=CI"></a>
  <a href="https://github.com/remnawave"><img alt="Remnawave" src="https://img.shields.io/badge/Remnawave-2.x%20%7C%203.x-0e8a9e"></a>
  <img alt="clients" src="https://img.shields.io/badge/clients-Happ%20%C2%B7%20INCY%20%C2%B7%20DoDo%20%C2%B7%20v2run-8957e5">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12%20%7C%203.15-3776ab">
  <a href="https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/pkgs/container/remnawave-routing-updater"><img alt="docker" src="https://img.shields.io/badge/docker-ghcr.io%20%C2%B7%20amd64%20%7C%20arm64-1f6feb"></a>
  <a href="LICENSE"><img alt="license" src="https://img.shields.io/github/license/3APA3A-3AHO3A/remnawave-routing-updater?color=6e7681"></a>
</p>

<p align="center">
  <a href="#быстрый-старт">🚀 Быстрый старт</a> &nbsp;·&nbsp; <a href="https://rw-tools.gitbook.io/remnawave-routing-updater/">📘 Документация</a> &nbsp;·&nbsp; <a href="docs/ru/troubleshooting.md">🩺 Если не работает</a> &nbsp;·&nbsp; <a href="README.en.md">🇬🇧 English</a>
</p>

Небольшой сервис в Docker для панели [Remnawave](https://github.com/remnawave). Он следит, чтобы у приложений **Happ**, **INCY**, **DoDo** и **v2run** были свежие правила роутинга и гео-базы (`geoip`, `geosite`). Настроили один раз, дальше он обновляет всё сам, по умолчанию раз в 6 часов.

<p align="center">
  <img src="docs/demo.svg" alt="Журнал сервиса: запуск, зеркало и обрезка баз, сохранён routing.json, обновлены правила Happ и INCY" width="100%">
</p>

## Возможности

- **Работает через официальный API панели** по токену, доступ к базе данных не нужен.
- **Меняет только заголовки роутинга** (`routing`, у INCY ещё `autorouting` и `routing-geo-update-interval`) в правилах ответа. Если правила для приложения нет, создаёт его. Ничего не удаляет, не выключает и не переставляет. [Подробнее](docs/ru/clients.md)
- **Remnawave 2.x и 3.x** на одном и том же образе.
- **Один шаблон на все приложения:** сервис сам переводит его в формат каждого.
- **Своё зеркало гео-баз** (по желанию): приложения качают их с вашего домена, а не с GitHub. [Как включить](docs/ru/geo-databases.md)
- **Обрезка баз** (по желанию): вместо 10–17 МБ отдаются только нужные шаблону категории.

## Быстрый старт

Нужны Docker и API-токен панели с правами `Read/Write` на раздел *Subscription Settings* (**Настройки Remnawave → API токены**).

```bash
mkdir remnawave-routing-updater && cd remnawave-routing-updater
curl -O https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/docker-compose.yml
curl -o .env https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/.env.example
curl -o my-template.json https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/template.json
nano .env                 # впишите PANEL_URL и API_TOKEN
nano my-template.json     # добавьте свои правила
docker compose up -d
docker logs -f remna-routing-updater
```

`AUTOROUTING_URL` в `.env` замените на свой адрес `routing.json` или оставьте пустым, если [веб-сервер](docs/ru/reverse-proxy.md) пока не настроен.

Если всё в порядке, в логе появится `Remnawave database updated successfully!`. Подробно по шагам: [Установка и запуск](docs/ru/install.md).

Обновить сервис: `docker compose pull && docker compose up -d`.

## Документация

Удобнее читать на сайте, там меню и поиск: **[rw-tools.gitbook.io/remnawave-routing-updater](https://rw-tools.gitbook.io/remnawave-routing-updater/)**. Те же страницы в репозитории:

| Страница | О чём |
|---|---|
| [Обзор](docs/ru/README.md) | Все возможности и как это работает |
| [Установка и запуск](docs/ru/install.md) | По шагам, проверка, сборка из исходников |
| [Настройки](docs/ru/configuration.md) | Все переменные `.env` |
| [Клиенты и правила ответа](docs/ru/clients.md) | Что меняется в панели для каждого приложения |
| [Гео-базы](docs/ru/geo-databases.md) | Своё зеркало и обрезка |
| [Веб-сервер](docs/ru/reverse-proxy.md) | Готовые примеры для Nginx, Angie, Caddy, Traefik |
| [Если не работает](docs/ru/troubleshooting.md) | Сообщения в логе и что с ними делать |
| [Для разработчиков](docs/ru/development.md) | Проверки и релиз |

История версий: [CHANGELOG.md](CHANGELOG.md).

## Лицензия

[MIT](LICENSE)
