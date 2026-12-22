# Clients and response rules

Each client type is controlled by its own toggle in `.env`, so you enable only what you need.

All clients are handled the same way: the routing link is written into the `routing` header of the client's own **Response Rule** and nowhere else. INCY additionally supports `autorouting`, which Happ has no equivalent for. The routing JSON is the same for Happ, INCY and DoDo — only the delivery differs: `happ://`, `incy://`, and for DoDo a link to `routing.json`. v2run has a profile format of its own, built from the same template (see below).

## Happ and INCY

**Happ (`ENABLE_HAPP`) and INCY (`ENABLE_INCY`), both on by default.** For each enabled client the script updates the `routing` header of every response rule whose name contains `Happ` / `Incy` (case-insensitive), and creates one if none exists. Leaving a client enabled when you have no users on it costs one response rule and no requests, so there is rarely a reason to turn either off.

## DoDo

**DoDo (`ENABLE_DODO`), on by default.** [DoDo](https://dodoproxy.app/) (Android, iOS, macOS, Windows) requests the subscription with the User-Agent `DoDoApp` (iOS) or `DoDoApp/<ver> (...)` (Android), and may retry with `Happ/DoDoApp-compat`. It reads routing in the same JSON as Happ (`DirectSites`, `ProxySites`, `RouteOrder`, DNS, geo database URLs, `LastUpdated`), but does not open `happ://` links. The script writes the `routing` header into every rule whose name contains `DoDo` (case-insensitive; the substring is set by `DODO_RULE_MATCH`):

- with `AUTOROUTING_URL` set — that URL of the served `routing.json` itself (the form verified in production): the app downloads the file and sees the new `LastUpdated`;
- without it — `dodo://routing/onadd/<Base64URL>`: the same JSON inline, Base64URL without trailing `=` ([DoDo format](https://dodoproxy.app/routing/)).
- No rule — one is created with the condition `user-agent` contains `DoDoApp` (case-insensitive) and placed **above the Happ rule**, or above the rule that answers DoDo today if there is no Happ rule. Otherwise the `Happ/DoDoApp-compat` retry would land in the Happ rule and get a `happ://` link DoDo does not understand. If you created the DoDo rule yourself, keep it above the Happ rule.
- DoDo's other headers in the rule (`x-dodo-provider-logo-url`, `sub-expire`, `support-url` and so on) are left alone.
- A new `LastUpdated` makes DoDo re-download the geo databases on the next subscription refresh.

## v2run

**v2run (`ENABLE_V2RUN`), on by default.** The v2run iOS app (successor of v2rayTUN) requests the subscription with the User-Agent `v2run/ios/<ver>` and reads routing in a format of its own. The script converts the same template into it and writes the `routing` = `v2run://routing/onadd/<Base64>` header into every rule whose name contains `v2run` (case-insensitive; the substring is set by `V2RUN_RULE_MATCH`; a `v2raytun` rule is left alone — it does not contain `v2run`). With no such rule, one is created, as for Happ and INCY.

- The profile always has a stable `id` (derived from the template's `Name`): without it v2run says "not a routing profile", and with it the app refreshes the profile it already has instead of adding a new one.
- The profile carries `GlobalProxy`, `RouteOrder` (`block-proxy-direct` → `["BLOCK","PROXY","DIRECT"]`), `DomainStrategy`, the `DirectSites`/`DirectIp`, `ProxySites`/`ProxyIp`, `BlockSites`/`BlockIp` lists (empty ones are left out), DNS (`RemoteDNS*` → `dns.remote`, `DomesticDNS*` → `dns.domestic` with `direct: true`, `DnsHosts`, `FakeDNS`) and the geo database links — the mirror's, if enabled. v2run has no equivalent of `UseChunkFiles`.
- A v2run profile has no `LastUpdated`, so `?v=<LastUpdated>` is appended to the database links: the stamp moves, the link changes, and the app downloads the databases again. The web server ignores the parameter and serves the same file.
- The script touches no other v2run header. If the subscription is served as Xray JSON (`responseType` `XRAY_JSON`) with routing rules of its own in the templates, set `force-json-routing: 1` in the rule by hand — the JSON servers then follow their templates' rules, and the app profile only supplies the geo databases.

## Other rules with the Happ routing (`HAPP_EXTRA_RULES`)

If another rule needs the Happ routing too — e.g. a generic `Xray` rule for every Xray-based client — list the **full** rule names, comma-separated: `HAPP_EXTRA_RULES=Xray`. The whole name is compared (case-insensitive), so `Xray` does not hit, say, `Xray TV`. These rules are only ever updated, never created; if no rule has that name you get a warning in the log.

## INCY autorouting

Set `AUTOROUTING_URL` to your served `routing.json` (see [Web server](reverse-proxy.md)). It is optional: leave it unset and INCY runs on the `routing` header alone — the `autorouting` header is not written at all rather than pointing clients at a placeholder, and a stale one left on an existing rule is removed. On the first cycle the service fetches that URL and logs whether your reverse proxy actually serves the file it just wrote.

## INCY scheduled database updates

With the [database mirror](geo-databases.md) on and both `GEOIP_URL` and `GEOSITE_URL` set, the INCY rule gets the [`routing-geo-update-interval`](https://docs.incy.cc/en/routing/) header: the app checks the databases at this interval on its own and retries a failed download. The value comes from `UPDATE_INTERVAL_SECONDS`, rounded up to whole hours (`21600` → `6`). An interval the user picked in the app takes precedence.

INCY skips an unchanged file by its `.sha256`, so your web server must serve `geoip.dat.sha256` / `geosite.dat.sha256` too ([Web server](reverse-proxy.md)). Without the mirror the header is not written: GitHub has no such files, and every check could download the full databases. With `INCY_GEO_AUTO_UPDATE=false` the updater leaves this header alone. A header written earlier does not go away by itself: after turning off the mirror or this setting, remove it from the INCY rule in the panel.

## What the updater will and will not do to your rules

- Rules are matched **top-down, first hit wins**, and a request matching nothing gets `403`. A created rule is therefore inserted **directly above the rule that answers this client today**. Usually that is the catch-all (the conditionless one Remnawave seeds as `Fallback Base64`): below it the new rule would be dead config.
- A created rule (Happ / INCY / DoDo / v2run) **inherits that rule's `responseType` and `responseModifications`** (excluded hosts, template, HWID check, encryption, headers), so your Happ/INCY/DoDo/v2run users keep receiving the subscription they receive today; only the routing headers change. If the client is currently answered by a rule that returns no subscription (`BLOCK`, `STATUS_CODE_404`, `BROWSER` and the like) or by none at all, no rule is created and the log has a warning. Only `user-agent` conditions are taken into account; rules for particular app versions stay above the new one and are not copied (except for DoDo: its rule always goes above the Happ rule). Override with `HAPP_RESPONSE_TYPE` / `INCY_RESPONSE_TYPE` / `DODO_RESPONSE_TYPE` / `V2RUN_RESPONSE_TYPE`, or set `CREATE_MISSING_RULES=false` to get a warning instead of a new rule.
- Rules that already exist keep their own `responseType`, `conditions`, `enabled` flag, position, and every header the updater does not manage (`support-email`, `announce-url`, …).
- Nothing is ever deleted, disabled or reordered, and nothing outside `responseRules` is written.

> 💡 Pre-create the rules manually if you need custom match conditions — the script fills in and keeps their headers up to date. See [response_rules.example.json](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/response_rules.example.json) for the structure.

## Panel version

`PANEL_VERSION=auto` (the default) detects the major version from the API response. You can pin it to `2` or `3`, but it changes nothing about what is sent: `GET`/`PATCH /api/subscription-settings` and the `responseRules` object it carries are identical on both majors.

Version 3.0.0 removed the dedicated `happRouting` field, and this updater no longer writes it. On a 2.x panel a leftover value there is still delivered to Happ clients as a second, now-stale `routing` header — you'll get a warning about it. Clear it in the panel, or set `CLEAR_LEGACY_HAPP_ROUTING=true` to have the updater null it once.

To use the API, create a token under **Remnawave Settings → API Tokens** with `Read/Write` permissions for the *Subscription Settings* section and copy it into your `.env` file.
