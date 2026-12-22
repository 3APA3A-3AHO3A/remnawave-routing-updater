"""Configuration layer: reads everything from environment variables / .env.

Keeping all environment access in one place means the rest of the code never
touches ``os.getenv`` directly — it just imports typed constants from here.
"""

import os
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv()


def _as_bool(value, default=False):
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


# Hosts used in the documentation and in .env.example: such a URL was never filled in.
_PLACEHOLDER_HOSTS = ("example.com", "your-domain.com")


def is_placeholder_url(url):
    """True if the URL points at a documentation host (or its subdomain)."""
    try:
        host = (urlsplit(url if "://" in url else f"//{url}").hostname or "").lower()
    except ValueError:
        return False
    return any(host == name or host.endswith(f".{name}") for name in _PLACEHOLDER_HOSTS)


def _public_url(name):
    """A URL handed to clients; empty when it is unset or still a placeholder."""
    url = os.getenv(name, "").strip()
    return "" if is_placeholder_url(url) else url


def _rule_match(name, default):
    """Substring for finding a client's rule. An empty value would match every rule."""
    return os.getenv(name, "").strip().lower() or default


PANEL_URL = os.getenv("PANEL_URL", "http://remnawave:3000").rstrip("/")
API_TOKEN = os.getenv("API_TOKEN", "")

# ---- Panel major version ----
# "auto" (default) — detected from the shape of GET /api/subscription-settings.
# "2" / "3"        — forced, e.g. to make the startup log unambiguous.
#
# The updater only ever writes into ``responseRules``, and that part of the API is
# byte-for-byte identical on 2.x and 3.x. So this setting only affects warnings and
# the legacy cleanup below — never the payload we send.
PANEL_VERSION = os.getenv("PANEL_VERSION", "auto").strip().lower()

# The autorouting link is considered configured only when a real URL is given.
# Empty or a placeholder from the docs (example.com, your-domain.com) means "not set":
# INCY then runs on the routing header alone (like Happ), without a broken autorouting one.
AUTOROUTING_URL = _public_url("AUTOROUTING_URL")
AUTOROUTING_ENABLED = bool(AUTOROUTING_URL)
UPDATE_INTERVAL = int(os.getenv("UPDATE_INTERVAL_SECONDS", 21600))

TEMPLATE_PATH = os.getenv("TEMPLATE_PATH", "/app/template.json")
OUTPUT_PATH = os.getenv("OUTPUT_PATH", "/app/output/routing.json")

# HTTP request timeout to the Remnawave API (seconds)
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT_SECONDS", 30))

# Number of retries on a network error before falling back to the normal interval
RETRY_ATTEMPTS = int(os.getenv("RETRY_ATTEMPTS", 3))

# ---- Client support toggles ----
# All clients are handled the same way: the routing link goes into the headers of the
# matching Response Rule (SRR) and nowhere else. Nothing outside ``responseRules`` is
# touched — subscription settings, custom response headers, and every other header
# already present inside a rule are left exactly as the panel has them.
#
# All default to on. Supporting a client the operator has no users on costs one extra
# response rule and zero requests, while an operator who *does* have such users gets
# working routing without reading the docs first.
ENABLE_HAPP = _as_bool(os.getenv("ENABLE_HAPP"), default=True)
ENABLE_INCY = _as_bool(os.getenv("ENABLE_INCY"), default=True)

# DoDo (Android / iOS / macOS / Windows) reads the same routing JSON as Happ. Its ``routing``
# header gets AUTOROUTING_URL (the served routing.json) or, when that is not set, the JSON
# itself as a ``dodo://routing/onadd/...`` link. Handled like Happ: its rule
# is updated, or created when missing — above the Happ rule, because DoDo may retry a
# subscription with the User-Agent "Happ/DoDoApp-compat", which a Happ rule would catch.
ENABLE_DODO = _as_bool(os.getenv("ENABLE_DODO"), default=True)

# v2run (iOS, successor of v2rayTUN) reads its own routing-profile format, so it gets a
# converted copy of the same template in a ``v2run://routing/onadd/...`` header. Handled
# like Happ and INCY: its rule is updated, or created above the catch-all when missing.
ENABLE_V2RUN = _as_bool(os.getenv("ENABLE_V2RUN"), default=True)

# Substring used to find each client's rule (case-insensitive match on the rule name).
# Override if your rules are named something else, e.g. "Happ clients".
HAPP_RULE_MATCH = _rule_match("HAPP_RULE_MATCH", "happ")
INCY_RULE_MATCH = _rule_match("INCY_RULE_MATCH", "incy")
DODO_RULE_MATCH = _rule_match("DODO_RULE_MATCH", "dodo")
# "v2run" does not occur in "v2raytun", so the old app's rule is never picked up.
V2RUN_RULE_MATCH = _rule_match("V2RUN_RULE_MATCH", "v2run")

# Extra rules that should carry the Happ ``routing`` header too, picked by their FULL name
# (comma-separated, case-insensitive), e.g. a generic "Xray" rule serving every Xray-based
# client. Exact names on purpose: the substring "xray" would also hit e.g. "Xray TV".
# These rules are only ever updated, never created.
HAPP_EXTRA_RULES = tuple(
    name.strip().lower() for name in os.getenv("HAPP_EXTRA_RULES", "").split(",") if name.strip()
)

# When no matching rule exists at all, create a default one. Turn off if you would
# rather get a warning and add the rule yourself in the panel.
CREATE_MISSING_RULES = _as_bool(os.getenv("CREATE_MISSING_RULES"), default=True)

# responseType for AUTO-CREATED rules only. The responseType of a rule that already
# exists is never changed — whatever you set in the panel stays.
#
# Empty (the default) means "inherit": the type is copied from the rule that serves the
# client today (usually the catch-all), i.e. the format it already gets. Creating the rule
# then changes nothing except adding the routing header. Set explicitly to override.
HAPP_RESPONSE_TYPE = os.getenv("HAPP_RESPONSE_TYPE", "").strip()
INCY_RESPONSE_TYPE = os.getenv("INCY_RESPONSE_TYPE", "").strip()
V2RUN_RESPONSE_TYPE = os.getenv("V2RUN_RESPONSE_TYPE", "").strip()
DODO_RESPONSE_TYPE = os.getenv("DODO_RESPONSE_TYPE", "").strip()

# ---- Legacy cleanup (panel 2.x only) ----
# On 2.x the panel still has the dedicated ``happRouting`` field, whose value is sent to
# Happ clients as a ``routing`` header. This updater no longer writes that field, so a
# leftover value is a second, stale source of routing. Enable to null it out once.
# On 3.x the field does not exist and this is a no-op.
CLEAR_LEGACY_HAPP_ROUTING = _as_bool(os.getenv("CLEAR_LEGACY_HAPP_ROUTING"), default=False)

# ---- Geo database mirror ----
# When enabled, the service downloads geoip.dat / geosite.dat to this server (next to
# routing.json) so clients where GitHub is blocked fetch them from your domain instead.
GEO_MIRROR_ENABLED = _as_bool(os.getenv("GEO_MIRROR_ENABLED"), default=False)

# Public URLs handed to clients (written into the template). If empty, the value from
# template.json is kept (GitHub) — so the default config keeps working where GitHub is reachable.
GEOIP_URL = _public_url("GEOIP_URL")
GEOSITE_URL = _public_url("GEOSITE_URL")

# INCY can check the databases on a schedule of its own: the ``routing-geo-update-interval``
# header, whole hours (0-8760). With it the app also retries a failed download by itself.
# The value follows UPDATE_INTERVAL_SECONDS, so clients check as often as this service does.
# Written only when clients take the databases from this mirror: the app skips an unchanged
# file by its ``.sha256`` sidecar, which the mirror publishes and GitHub does not — without
# it every check could download the full databases again.
INCY_GEO_AUTO_UPDATE = _as_bool(os.getenv("INCY_GEO_AUTO_UPDATE"), default=True)


def geo_update_hours(seconds):
    """Seconds as whole hours for INCY: rounded up, within 1-8760 (0 would mean "off")."""
    return min(max(-(-seconds // 3600), 1), 8760)


INCY_GEO_UPDATE_HOURS = (
    geo_update_hours(UPDATE_INTERVAL)
    if INCY_GEO_AUTO_UPDATE and GEO_MIRROR_ENABLED and GEOIP_URL and GEOSITE_URL
    else None
)

# Upstream the server pulls the databases from. Swap to a mirror if GitHub is ever
# unreachable from the server too.
GEOIP_SOURCE_URL = os.getenv(
    "GEOIP_SOURCE_URL",
    "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geoip.dat",
)
GEOSITE_SOURCE_URL = os.getenv(
    "GEOSITE_SOURCE_URL",
    "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geosite.dat",
)

# The .dat files and the state file live in the same directory as routing.json.
GEO_DIR = os.path.dirname(OUTPUT_PATH)
GEO_STATE_PATH = os.path.join(GEO_DIR, ".geo_state.json")

# Liveness heartbeat: touched after every completed loop iteration. The Docker
# HEALTHCHECK (see healthcheck.py) marks the container unhealthy if it goes stale.
HEARTBEAT_PATH = os.path.join(GEO_DIR, ".heartbeat")

# ---- Geo database trimming (server-side UseChunkFiles) ----
# When enabled, the full databases are downloaded to a private cache and only the
# categories referenced in the template are re-emitted into the served .dat files —
# so clients fetch a tiny file instead of the full ~10–17 MB. Needs GEO_MIRROR_ENABLED.
GEO_TRIM_ENABLED = _as_bool(os.getenv("GEO_TRIM_ENABLED"), default=False)

# Where the full (untrimmed) databases are cached — not served to clients.
GEO_CACHE_DIR = os.path.join(GEO_DIR, ".cache")

# ---- LastUpdated stamping mode ----
# "interval"      — bump LastUpdated every cycle (previous behaviour, default).
# "on_geo_change" — bump only when the mirrored database actually changed.
STAMP_MODE = os.getenv("STAMP_MODE", "interval").strip().lower()
