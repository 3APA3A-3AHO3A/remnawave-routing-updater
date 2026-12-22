# Geo databases: mirror and trimming

If clients cannot reach GitHub, you can serve the databases yourself and even shrink them to what your template uses.

Happ/INCY/DoDo/v2run clients download `geoip.dat` / `geosite.dat` from the URLs in your template
(`Geoipurl` / `Geositeurl`) — by default from GitHub. Where GitHub is unreachable these downloads
fail on the client, which breaks routing. This service can mirror both databases onto your own
server (next to `routing.json`) and hand clients your domain instead.

**How it works.** Each cycle the service downloads the databases from upstream (GitHub is
reachable from most servers) with a conditional request — unchanged files return `304` and are
skipped — and writes them atomically, so the proxy never serves a half-written file. The client
still downloads the **full** file and trims it locally (`UseChunkFiles`), so you only ever host
**two static files** — no chunk manifests, no special naming.

**Enable it** in `.env`:
```dotenv
GEO_MIRROR_ENABLED=true
GEOIP_URL=https://sub.your-domain.com/geoip.dat
GEOSITE_URL=https://sub.your-domain.com/geosite.dat
```
`GEOIP_URL` / `GEOSITE_URL` are what clients receive; leave them empty to keep the template's
GitHub defaults. Keep `template.json` pointing at GitHub so deployments where GitHub is reachable
work out of the box — the switch lives entirely in `.env`. The databases land in the same `./output` folder as
`routing.json`, so the [web server examples](reverse-proxy.md) serve all three files together.

**Trim the databases to what the template uses (optional, `GEO_TRIM_ENABLED=true`).** This is
the server-side equivalent of `UseChunkFiles`: instead of serving the full ~10–17 MB files, the
service downloads them into a private cache and re-emits **only the categories your template
references** (`geosite:`/`geoip:` entries in `DirectSites`/`ProxySites`/`BlockSites` and the IP
fields) into the served `.dat`. A template that uses only `geosite:private`, `geosite:category-ads-all`
and `geoip:private` shrinks `geosite.dat` from ~10 MB to a few hundred KB and `geoip.dat` from
~17 MB to a few KB. Clients then pull a tiny file — a big win on slow links. The
trim runs each cycle and re-detects changes automatically when either the upstream database or the
template's category set changes. Needs `GEO_MIRROR_ENABLED`; the full files stay in `./output/.cache`
and are never served.

**Re-stamp only when the database changes (optional).** By default (`STAMP_MODE=interval`) the
`LastUpdated` stamp — which tells clients to re-download the geo files — is bumped every cycle.
With the mirror on you can switch to `STAMP_MODE=on_geo_change`: the stamp advances (and the
panel is patched) **only when the served database actually changed**. That change is detected
for free from the mirror's conditional request (and, with trimming on, from the trimmed output),
so you can lower `UPDATE_INTERVAL_SECONDS` to poll more often without re-writing the panel or
nudging every client each cycle. One interval covers both jobs — no separate poll setting is needed.
The panel is still checked every cycle against what it should carry: a newly enabled client, a
newly added rule or a header someone removed by hand is filled in right away, with the same
`LastUpdated` stamp — clients re-download nothing. When everything matches, the panel is left alone.
