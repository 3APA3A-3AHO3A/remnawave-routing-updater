"""Entry point: thin wiring only. Run with ``python -m routing_updater``.

Keeping the entry point tiny (startup checks + the loop) is what lets the rest of
the package be imported and tested without ever starting the service.
"""

from .config import (
    API_TOKEN,
    AUTOROUTING_ENABLED,
    CREATE_MISSING_RULES,
    ENABLE_DODO,
    ENABLE_HAPP,
    ENABLE_INCY,
    ENABLE_V2RUN,
    GEO_MIRROR_ENABLED,
    GEO_TRIM_ENABLED,
    GEOIP_URL,
    GEOSITE_URL,
    PANEL_URL,
    PANEL_VERSION,
    STAMP_MODE,
    UPDATE_INTERVAL,
)
from .core import update_routing, verify_autorouting_url
from .logger import logger
from .remnawave import RemnawaveClient
from .runtime import (
    install_signal_handlers,
    interruptible_sleep,
    shutdown_event,
    write_heartbeat,
)


def main():
    install_signal_handlers()

    if not API_TOKEN:
        logger.error("CRITICAL ERROR: API_TOKEN is not set in .env!")
        raise SystemExit(1)

    if not (ENABLE_HAPP or ENABLE_INCY or ENABLE_DODO or ENABLE_V2RUN):
        logger.error(
            "CRITICAL ERROR: ENABLE_HAPP, ENABLE_INCY, ENABLE_DODO and ENABLE_V2RUN "
            "are all disabled. Enable at least one in .env!"
        )
        raise SystemExit(1)

    if PANEL_VERSION not in ("auto", "2", "3"):
        logger.warning(
            f"Unknown PANEL_VERSION '{PANEL_VERSION}' — falling back to auto-detection. "
            "Valid values: auto, 2, 3."
        )

    if ENABLE_INCY and not AUTOROUTING_ENABLED:
        logger.warning(
            "AUTOROUTING_URL not set (empty or still a placeholder) — the autorouting "
            "header is skipped; INCY will run on the routing header only. "
            "Set a real link in .env to enable autorouting."
        )

    if not CREATE_MISSING_RULES:
        logger.info(
            "CREATE_MISSING_RULES=false — the updater will only refresh Response Rules "
            "that already exist and will never add one."
        )

    if STAMP_MODE not in ("interval", "on_geo_change"):
        logger.warning(
            f"Unknown STAMP_MODE '{STAMP_MODE}' — falling back to 'interval'. "
            "Valid values: interval, on_geo_change."
        )

    if GEO_MIRROR_ENABLED and not (GEOIP_URL and GEOSITE_URL):
        logger.warning(
            "GEO_MIRROR_ENABLED is on but GEOIP_URL/GEOSITE_URL are empty — "
            "clients will still be told to download from the template's default URLs. "
            "Set both to your own domain so clients use the mirror."
        )

    if not GEO_MIRROR_ENABLED and (GEOIP_URL or GEOSITE_URL):
        logger.warning(
            "GEOIP_URL/GEOSITE_URL are set but GEO_MIRROR_ENABLED is off — clients will "
            "download the databases from these URLs, and this service does not put the files "
            "there. Enable the mirror, or clear both URLs unless you host the files yourself."
        )

    if STAMP_MODE == "on_geo_change" and not GEO_MIRROR_ENABLED:
        logger.warning(
            "STAMP_MODE=on_geo_change without GEO_MIRROR_ENABLED: change cannot be "
            "detected, so every cycle counts as a change (same as 'interval')."
        )

    if GEO_TRIM_ENABLED and not GEO_MIRROR_ENABLED:
        logger.warning(
            "GEO_TRIM_ENABLED needs GEO_MIRROR_ENABLED (it trims the mirrored full "
            "databases) — trimming will be skipped until the mirror is enabled."
        )

    logger.info(
        f"Service started. Interval: {UPDATE_INTERVAL} sec. | API: {PANEL_URL} | "
        f"Panel version: {PANEL_VERSION} | "
        f"Happ: {'on' if ENABLE_HAPP else 'off'}, Incy: {'on' if ENABLE_INCY else 'off'}, "
        f"DoDo: {'on' if ENABLE_DODO else 'off'}, "
        f"v2run: {'on' if ENABLE_V2RUN else 'off'} | "
        f"Geo mirror: {'on' if GEO_MIRROR_ENABLED else 'off'}"
        f"{' (trimmed)' if GEO_MIRROR_ENABLED and GEO_TRIM_ENABLED else ''}, "
        f"Stamp: {STAMP_MODE}"
    )

    client = RemnawaveClient()
    first_cycle = True
    while not shutdown_event.is_set():
        try:
            update_routing(client)
        except Exception:
            # One bad cycle (an unexpected file or API shape) must not stop the service:
            # log it and try again next interval. The heartbeat still marks the loop alive.
            logger.exception("Update cycle failed — will retry next interval.")
        write_heartbeat()  # mark the loop alive for the Docker healthcheck

        if first_cycle:
            # Only after routing.json exists on disk, and only once — a misconfigured
            # reverse proxy is the most common way to get silently stuck.
            if AUTOROUTING_ENABLED:
                verify_autorouting_url()
            first_cycle = False

        if shutdown_event.is_set():
            break
        logger.info(f"Waiting {UPDATE_INTERVAL} seconds...\n")
        interruptible_sleep(UPDATE_INTERVAL)

    logger.info("Service stopped gracefully.")


if __name__ == "__main__":
    main()
