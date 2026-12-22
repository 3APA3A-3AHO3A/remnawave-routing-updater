# remnawave-routing-updater

A small Docker service for the [Remnawave](https://github.com/remnawave) panel. It keeps routing rules and geo databases (`geoip`, `geosite`) fresh in the Happ, INCY, DoDo and v2run apps.

It works through the official panel API. It changes only the routing headers in response rules (`routing`, plus `autorouting` and `routing-geo-update-interval` for INCY) and never deletes anything.

**Where to start:**

1. [Installation and launch](install.md): three files and one command.
2. [Configuration](configuration.md): every `.env` variable.
3. [Clients and response rules](clients.md): what exactly changes in the panel.
4. [Web server](reverse-proxy.md): needed for INCY `autorouting`, the DoDo file link and your own database mirror.

## Features

**Core**
- Talks only to the **official Remnawave API** (token-based) — no direct database access.
- Lightweight `Alpine Linux` Docker image; logs auto-rotated by Docker.
- Automatic retries on network errors and graceful shutdown on `docker stop`.
- Covered by a `pytest` suite and GitHub Actions CI (`ruff` + tests).

**Client support**
- Works on **Remnawave 2.x and 3.x** with the same image — the only API it writes to (Response Rules) is identical on both majors.
- **Happ and INCY are both supported out of the box**, handled by the exact same code path — one less thing to configure or get wrong.
- **DoDo (Android, iOS, macOS, Windows)** gets the same routing as Happ: a link to the served `routing.json`.
- **v2run (iOS, successor of v2rayTUN)** gets the same routing converted to its own profile format: the same rules, DNS and geo databases.
- The routing link goes into the matching **Response Rule** and nowhere else. Custom response headers and any other header on the rule are never touched.
- Missing rule? For Happ, INCY, DoDo and v2run it is **auto-created**, directly above the rule that answers the client today (usually the catch-all), so manual panel setup is optional.
- Generates the `routing.json` used by the `autorouting` feature of INCY, and checks on startup that your reverse proxy actually serves it.

**Geo databases (`geoip` / `geosite`)**
- Default: stores and downloads nothing — just "nudges" clients to re-fetch fresh databases from the links in your template.
- **Self-hosted mirror** (`GEO_MIRROR_ENABLED`) — serve the databases from your own domain for clients that cannot reach GitHub, with conditional `304` fetches, atomic writes and a check of every download (structure, the source's `.sha256sum`, no template category lost) — a broken file never reaches clients.
- **Server-side trimming** (`GEO_TRIM_ENABLED`) — re-emit only the categories your template uses, shrinking the served files from ~10–17 MB to KB (the server-side equivalent of `UseChunkFiles`).
- **Change-aware re-stamping** (`STAMP_MODE=on_geo_change`) — bump `LastUpdated` and patch the panel only when the database actually changed.

**Delivery**
- Copy-paste reverse-proxy guides for **Nginx / Angie, Caddy and Traefik** (host and Docker variants).

## How it works

```mermaid
flowchart LR
    U["<b>routing-updater</b><br/>every 6 h"] -- "official API<br/>Response Rules" --> P["Remnawave panel"]
    U -- "routing.json<br/>geoip / geosite (optional)" --> W["Your web server<br/>Nginx · Angie · Caddy · Traefik"]
    P -- "subscription<br/>routing header" --> C["Happ / INCY / DoDo / v2run clients"]
    C -- "fresh geoip / geosite" --> G["GitHub<br/>or your mirror"]
    C -. "autorouting" .-> W
```

The links to `geoip.dat` and `geosite.dat` (e.g. the Loyalsoldier repository) are baked right into your template and are **refreshed daily on GitHub's side**. Clients download those databases themselves via the link — but only when they "notice" that the routing configuration has changed.

The script's job is to swap the `LastUpdated` timestamp in the configuration once per interval. That changes the resulting Base64 string, the client considers the routing updated and re-fetches the fresh databases from the links. In this mode the service itself downloads and stores nothing.

This default assumes clients can reach the database links. If they cannot, the service can **optionally** mirror the databases itself (and even trim them); see [Geo databases](geo-databases.md).
