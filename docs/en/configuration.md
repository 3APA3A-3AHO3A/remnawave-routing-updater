# Configuration

All parameters live in the `.env` file (created from `.env.example`):

| Variable | Purpose | Default |
| --- | --- | --- |
| `PANEL_URL` | Your panel URL (with `https://`, no trailing slash) | `http://remnawave:3000` |
| `API_TOKEN` | Remnawave API token (required) | — |
| `PANEL_VERSION` | Panel major version: `auto`, `2` or `3` | `auto` |
| `ENABLE_HAPP` | Enable Happ support (updates or creates the Happ rule) | `true` |
| `ENABLE_INCY` | Enable INCY support (updates or creates the Incy rule) | `true` |
| `ENABLE_DODO` | Enable DoDo support (updates or creates the DoDo rule — above the Happ rule) | `true` |
| `ENABLE_V2RUN` | Enable support for the v2run iOS app (updates or creates the v2run rule) | `true` |
| `HAPP_RULE_MATCH` / `INCY_RULE_MATCH` / `DODO_RULE_MATCH` / `V2RUN_RULE_MATCH` | Substring used to find each client's rule by name (case-insensitive) | `happ` / `incy` / `dodo` / `v2run` |
| `HAPP_EXTRA_RULES` | Full names of other rules, comma-separated, that also get the Happ `routing` header (e.g. a generic `Xray`); update only | — |
| `CREATE_MISSING_RULES` | Create a Happ / INCY / DoDo / v2run rule when none matches (above the rule that answers the client today) | `true` |
| `HAPP_RESPONSE_TYPE` / `INCY_RESPONSE_TYPE` / `DODO_RESPONSE_TYPE` / `V2RUN_RESPONSE_TYPE` | `responseType` for auto-created rules only; empty = same as the rule that answers the client today | — (inherit) |
| `CLEAR_LEGACY_HAPP_ROUTING` | Panel 2.x only: null out the legacy `happRouting` field | `false` |
| `AUTOROUTING_URL` | URL your web server serves `routing.json` from (optional; enables `autorouting` for INCY and the file link for DoDo — unset = `routing` only) | — (unset) |
| `UPDATE_INTERVAL_SECONDS` | Update interval in seconds | `21600` (6 hours) |
| `REQUEST_TIMEOUT_SECONDS` | HTTP request timeout for the API | `30` |
| `RETRY_ATTEMPTS` | Number of retries on a network error | `3` |
| `GEO_MIRROR_ENABLED` | Download `geoip.dat` / `geosite.dat` to this server | `false` |
| `GEOIP_URL` / `GEOSITE_URL` | Public `.dat` URLs handed to clients (empty or a sample address = template default) | — |
| `GEOIP_SOURCE_URL` / `GEOSITE_SOURCE_URL` | Upstream the server pulls the databases from | Loyalsoldier GitHub |
| `STAMP_MODE` | `LastUpdated` bump: `interval` or `on_geo_change` | `interval` |
| `GEO_TRIM_ENABLED` | Serve only the template's categories (server-side `UseChunkFiles`) | `false` |
| `INCY_GEO_AUTO_UPDATE` | Write the `routing-geo-update-interval` header into the INCY rule = `UPDATE_INTERVAL_SECONDS` in hours; works only with the mirror on and `GEOIP_URL` / `GEOSITE_URL` set | `true` |
