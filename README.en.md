<p align="center">
  <img src="docs/banner.en.svg" alt="routing-updater — fresh geoip/geosite routing for Happ, INCY, DoDo and v2run in Remnawave" width="100%">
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
  <a href="#quick-start">🚀 Quick start</a> &nbsp;·&nbsp; <a href="https://rw-tools.gitbook.io/remnawave-routing-updater/en/">📘 Documentation</a> &nbsp;·&nbsp; <a href="docs/en/troubleshooting.md">🩺 Troubleshooting</a> &nbsp;·&nbsp; <a href="README.md">🇷🇺 Русский</a>
</p>

A small Docker service for the [Remnawave](https://github.com/remnawave) panel. It keeps routing rules and geo databases (`geoip`, `geosite`) fresh in the **Happ**, **INCY**, **DoDo** and **v2run** apps. Set it up once and it updates everything by itself, every 6 hours by default.

<p align="center">
  <img src="docs/demo.en.svg" alt="Service log: startup, geo mirror and trimming, routing.json saved, Happ and INCY rules updated" width="100%">
</p>

## Features

- **Uses the official panel API** with a token; no database access needed.
- **Changes only the routing headers** (`routing`, plus `autorouting` and `routing-geo-update-interval` for INCY) in response rules. If an app has no rule, it creates one. It never deletes, disables or reorders anything. [Details](docs/en/clients.md)
- **Remnawave 2.x and 3.x** with the same image.
- **One template for every app:** the service converts it to each app's format.
- **Your own geo database mirror** (optional): apps download from your domain instead of GitHub. [How to enable](docs/en/geo-databases.md)
- **Database trimming** (optional): only the categories your template uses are served instead of 10–17 MB.

## Quick start

You need Docker and a panel API token with `Read/Write` permissions for *Subscription Settings* (**Remnawave Settings → API Tokens**).

```bash
mkdir remnawave-routing-updater && cd remnawave-routing-updater
curl -O https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/docker-compose.yml
curl -o .env https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/.env.example
curl -o my-template.json https://raw.githubusercontent.com/3APA3A-3AHO3A/remnawave-routing-updater/master/template.json
nano .env                 # set PANEL_URL and API_TOKEN
nano my-template.json     # add your own rules
docker compose up -d
docker logs -f remna-routing-updater
```

Set `AUTOROUTING_URL` in `.env` to your own `routing.json` address, or leave it empty if the [web server](docs/en/reverse-proxy.md) is not configured yet.

When all is well, the log shows `Remnawave database updated successfully!`. Step by step: [Installation and launch](docs/en/install.md).

To update the service: `docker compose pull && docker compose up -d`.

## Documentation

Easier to read on the site, with a menu and search: **[rw-tools.gitbook.io/remnawave-routing-updater/en](https://rw-tools.gitbook.io/remnawave-routing-updater/en/)**. The same pages in the repository:

| Page | What it covers |
|---|---|
| [Overview](docs/en/README.md) | All features and how it works |
| [Installation and launch](docs/en/install.md) | Step by step, verification, building from source |
| [Configuration](docs/en/configuration.md) | Every `.env` variable |
| [Clients and response rules](docs/en/clients.md) | What changes in the panel for each app |
| [Geo databases](docs/en/geo-databases.md) | Your own mirror and trimming |
| [Web server](docs/en/reverse-proxy.md) | Ready examples for Nginx, Angie, Caddy, Traefik |
| [Troubleshooting](docs/en/troubleshooting.md) | Log messages and what to do about them |
| [Development](docs/en/development.md) | Checks and releases |

Version history: [CHANGELOG.md](CHANGELOG.md) (in Russian).

## License

[MIT](LICENSE)
