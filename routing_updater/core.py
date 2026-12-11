"""Orchestration: wire the pieces together into one update cycle.

``apply_changes`` is a pure transform (dict in, dict mutated, summary out), which
keeps the toggle logic unit-testable. ``update_routing`` adds the I/O around it:
load the template, save the file, talk to the API, retry on network errors.
"""

import copy
import time

import requests

from . import checksums, geobuild, mirror, remnawave, rules, state, templating
from .config import (
    AUTOROUTING_ENABLED,
    AUTOROUTING_URL,
    CLEAR_LEGACY_HAPP_ROUTING,
    CREATE_MISSING_RULES,
    ENABLE_FIXERRORVPN,
    ENABLE_HAPP,
    ENABLE_INCY,
    ENABLE_V2RUN,
    FIXERRORVPN_RULE_MATCH,
    GEO_CACHE_DIR,
    GEO_DIR,
    GEO_MIRROR_ENABLED,
    GEO_TRIM_ENABLED,
    GEOIP_URL,
    GEOSITE_URL,
    HAPP_EXTRA_RULES,
    HAPP_RESPONSE_TYPE,
    HAPP_RULE_MATCH,
    INCY_RESPONSE_TYPE,
    INCY_RULE_MATCH,
    PANEL_VERSION,
    REQUEST_TIMEOUT,
    RETRY_ATTEMPTS,
    STAMP_MODE,
    V2RUN_RESPONSE_TYPE,
    V2RUN_RULE_MATCH,
)
from .logger import logger
from .runtime import interruptible_sleep, shutdown_event


def _sync_client_rules(
    data, *, keyword, rule_name, user_agent, kv_pairs, remove_keys, response_type, create_missing
):
    """Write ``kv_pairs`` into every rule named like ``keyword``; create one if none exist.

    Returns a short summary string. The rules list is only materialised when a rule
    actually has to be created, so a panel with no matching rule and
    ``create_missing=False`` is left completely untouched.
    """
    container = data.get("responseRules")
    existing = container.get("rules", []) if isinstance(container, dict) else []
    touched = rules.apply_headers_to_matching_rules(
        existing, keyword, kv_pairs, remove_keys=remove_keys
    )

    if touched:
        return f"{rule_name}: {touched} rule(s) updated"

    if not create_missing:
        logger.warning(
            f"No response rule matching '{keyword}' found and rule creation is off — "
            f"{rule_name} routing was not delivered. Create the rule in the panel "
            f"(Subscription Settings -> Response Rules) or set CREATE_MISSING_RULES=true."
        )
        return f"{rule_name}: no rule found — skipped"

    rule_list = rules.ensure_rules_config(data)
    # An empty response_type means "keep serving what this client already gets" — we read
    # it off the catch-all rule so creating the rule changes nothing but the header.
    effective_type = response_type or rules.fallback_response_type(rule_list)
    position = rules.insert_rule(
        rule_list, rules.build_client_rule(rule_name, user_agent, kv_pairs, effective_type)
    )
    return (
        f"{rule_name}: no rule found — created at position {position + 1} "
        f"(responseType {effective_type})"
    )


def _autorouting_headers(routing_link, autorouting_link):
    """``(kv_pairs, remove_keys)`` for a client that knows ``autorouting``.

    With no autorouting link configured, the header is stripped from existing rules so a
    stale link does not linger after ``AUTOROUTING_URL`` is cleared.
    """
    kv_pairs = [("routing", routing_link)]
    if autorouting_link:
        kv_pairs.append(("autorouting", autorouting_link))
        return kv_pairs, ()
    return kv_pairs, ("autorouting",)


def _sync_fixerrorvpn_rules(data, *, keyword, kv_pairs, remove_keys, note=""):
    """Refresh FixErrorVPN rules in place. Never creates one — see ENABLE_FIXERRORVPN."""
    container = data.get("responseRules")
    existing = container.get("rules", []) if isinstance(container, dict) else []
    touched = rules.apply_headers_to_matching_rules(
        existing, keyword, kv_pairs, remove_keys=remove_keys
    )
    if touched:
        return f"FixErrorVPN: {touched} rule(s) updated{note}"

    logger.warning(
        f"No response rule matching '{keyword}' found — FixErrorVPN routing was not "
        "delivered. FixErrorVPN rules are never created automatically (they match the "
        "app's User-Agent and need a response type per core): add them in the panel "
        "(Subscription Settings -> Response Rules), e.g. 'FixErrorVPN Xray' (XRAY_JSON) and "
        "'FixErrorVPN Mihomo' (MIHOMO), above the generic Xray/Happ rules — or set "
        "FIXERRORVPN_RULE_MATCH / ENABLE_FIXERRORVPN=false."
    )
    return "FixErrorVPN: no rule found — skipped"


def apply_changes(
    data,
    links,
    *,
    enable_happ,
    enable_incy,
    enable_fixerrorvpn=False,
    enable_v2run=False,
    incy_autorouting=True,
    fixerrorvpn_autorouting=True,
    happ_response_type=HAPP_RESPONSE_TYPE,
    incy_response_type=INCY_RESPONSE_TYPE,
    v2run_response_type=V2RUN_RESPONSE_TYPE,
    happ_match=HAPP_RULE_MATCH,
    incy_match=INCY_RULE_MATCH,
    fixerrorvpn_match=FIXERRORVPN_RULE_MATCH,
    v2run_match=V2RUN_RULE_MATCH,
    happ_extra_rules=HAPP_EXTRA_RULES,
    create_missing=CREATE_MISSING_RULES,
):
    """Mutate the settings ``data`` according to the toggles. Returns a summary list.

    Only ``data['responseRules']`` is ever written. The dedicated ``happRouting`` field
    is deliberately left alone: it is gone in panel 3.x, and even on 2.x writing both it
    and the rule header meant the same link was injected from two places. Happ and INCY
    are now handled identically — one routing header, inside the client's own rule.

    Toggles are passed in explicitly (dependency injection) rather than read from the
    config module, so tests can exercise every combination without monkeypatching.

    ``incy_autorouting`` (paired with a non-null ``links['incy_autorouting']``) controls
    whether the ``autorouting`` header is written. When no real ``AUTOROUTING_URL`` is
    configured, INCY ships the ``routing`` header alone — no broken autorouting link.

    FixErrorVPN gets the same pair of headers as INCY (``fixerrorvpn://`` scheme), but its
    rules are only ever updated, never created: ``create_missing`` does not apply to it.

    ``happ_extra_rules`` are full rule names (e.g. a generic ``Xray`` rule) that get the
    same Happ ``routing`` header. They are updated only, never created, and they do not
    count as "the Happ rule exists" — a missing Happ rule is still created as usual.

    v2run is handled like Happ (one ``routing`` header, rule created when missing), but its
    link carries its own profile format — see ``templating.to_v2run_profile``.
    """
    summary = []

    if enable_happ:
        happ_pairs = [("routing", links["happ_routing"])]
        result = _sync_client_rules(
            data,
            keyword=happ_match,
            rule_name="Happ",
            user_agent="Happ",
            kv_pairs=happ_pairs,
            remove_keys=(),
            response_type=happ_response_type,
            create_missing=create_missing,
        )
        if happ_extra_rules:
            container = data.get("responseRules")
            existing = container.get("rules", []) if isinstance(container, dict) else []
            extra = rules.apply_headers_to_named_rules(
                existing, happ_extra_rules, happ_pairs, skip_keyword=happ_match
            )
            if extra:
                result += f" + {', '.join(map(str, extra))}"
            else:
                logger.warning(
                    f"HAPP_EXTRA_RULES: no rule named {', '.join(happ_extra_rules)} found "
                    "(exact name, case-insensitive) — nothing extra was updated."
                )
        summary.append(result)

    if enable_incy:
        autorouting_link = links.get("incy_autorouting") if incy_autorouting else None
        kv_pairs, remove_keys = _autorouting_headers(links["incy_routing"], autorouting_link)

        note = "" if autorouting_link else " (routing only, autorouting skipped)"
        summary.append(
            _sync_client_rules(
                data,
                keyword=incy_match,
                rule_name="Incy",
                user_agent="Incy",
                kv_pairs=kv_pairs,
                remove_keys=remove_keys,
                response_type=incy_response_type,
                create_missing=create_missing,
            )
            + note
        )

    if enable_fixerrorvpn:
        autorouting_link = links.get("fixerrorvpn_autorouting") if fixerrorvpn_autorouting else None
        kv_pairs, remove_keys = _autorouting_headers(links["fixerrorvpn_routing"], autorouting_link)
        note = "" if autorouting_link else " (routing only, autorouting skipped)"
        summary.append(
            _sync_fixerrorvpn_rules(
                data,
                keyword=fixerrorvpn_match,
                kv_pairs=kv_pairs,
                remove_keys=remove_keys,
                note=note,
            )
        )

    if enable_v2run:
        summary.append(
            _sync_client_rules(
                data,
                keyword=v2run_match,
                rule_name="v2run",
                user_agent="v2run",
                kv_pairs=[("routing", links["v2run_routing"])],
                remove_keys=(),
                response_type=v2run_response_type,
                create_missing=create_missing,
            )
        )

    return summary


def legacy_happ_cleanup(data, major_version, enabled=CLEAR_LEGACY_HAPP_ROUTING):
    """Return the extra PATCH fields needed to retire the 2.x ``happRouting`` field.

    On 2.x the panel sends ``happRouting`` to Happ clients as a ``routing`` header of its
    own. Since the updater no longer refreshes that field, a leftover value is a second,
    stale source of routing — so we offer to null it once. Returns ``{}`` when there is
    nothing to do (3.x, already empty, or the cleanup is switched off).
    """
    if major_version != 2 or not data.get("happRouting"):
        return {}

    if not enabled:
        logger.warning(
            "Panel 2.x still has a value in the legacy 'happRouting' field. It is sent to "
            "Happ clients as a second 'routing' header and this updater no longer keeps it "
            "fresh. Clear it in the panel, or set CLEAR_LEGACY_HAPP_ROUTING=true."
        )
        return {}

    logger.info("Clearing the legacy 'happRouting' field (CLEAR_LEGACY_HAPP_ROUTING=true).")
    data["happRouting"] = None
    return {"happRouting": None}


def resolve_major_version(settings, configured=PANEL_VERSION):
    """Pick the panel major version: an explicit PANEL_VERSION wins over detection."""
    if configured in ("2", "3"):
        return int(configured)
    if configured not in ("auto", ""):
        logger.warning(
            f"Unknown PANEL_VERSION '{configured}' — falling back to auto-detection. "
            "Valid values: auto, 2, 3."
        )
    return remnawave.detect_major_version(settings)


def verify_autorouting_url(url=AUTOROUTING_URL, timeout=REQUEST_TIMEOUT):
    """One-shot check that AUTOROUTING_URL really serves the routing.json we just wrote.

    Misconfiguring the reverse proxy is the single most common way to get stuck: the
    service happily reports success while INCY clients silently fetch a 404. Comparing
    the served ``LastUpdated`` against the local one turns that into one clear log line.
    Never raises and never blocks the loop — it only warns.
    """
    local = templating.load_output()
    if local is None:
        return None  # nothing written yet, nothing to compare

    try:
        resp = requests.get(url, timeout=timeout)
    except requests.exceptions.RequestException as e:
        logger.warning(
            f"AUTOROUTING_URL check: {url} is not reachable from this container ({e}). "
            "If your reverse proxy is only reachable from outside, ignore this — "
            "otherwise INCY clients will not get the routing profile either."
        )
        return False

    if resp.status_code != 200:
        logger.warning(
            f"AUTOROUTING_URL check: {url} returned HTTP {resp.status_code}. The reverse "
            "proxy is not serving routing.json — see the reverse proxy section of the README."
        )
        return False

    try:
        served = resp.json()
    except ValueError:
        logger.warning(
            f"AUTOROUTING_URL check: {url} did not return JSON. It is probably pointing at "
            "your subscription page instead of the served routing.json file."
        )
        return False

    if served.get("LastUpdated") != local.get("LastUpdated"):
        logger.warning(
            f"AUTOROUTING_URL check: {url} is reachable but serves a different/older file "
            f"(LastUpdated {served.get('LastUpdated')} vs local {local.get('LastUpdated')}). "
            "Check that the proxy points at the same volume this container writes to."
        )
        return False

    logger.info(f"AUTOROUTING_URL check: {url} serves the current routing.json. ✅")
    return True


def decide_update(mode, geo_changed, state_data, now):
    """Decide the LastUpdated value and whether the panel must be patched (pure).

    Returns ``(last_updated, must_patch, new_state)``.

    * ``interval``      — stamp = now() every cycle, always patch (previous behaviour).
    * ``on_geo_change`` — stamp advances only when the database changed (or on the very
      first run); the panel is patched only then, so short intervals stay cheap.
    """
    new_state = dict(state_data)

    if mode == "on_geo_change":
        first_run = "last_updated" not in new_state
        if geo_changed or first_run:
            new_state["last_updated"] = str(int(now))
        last_updated = new_state["last_updated"]
        must_patch = bool(geo_changed) or not new_state.get("applied")
    else:  # "interval" (default)
        last_updated = str(int(now))
        must_patch = True

    return last_updated, must_patch, new_state


def refresh_geo(template):
    """Refresh the served geo databases. Returns True if a served file changed.

    * mirror only  — download the full .dat straight into the served directory.
    * mirror + trim — download the full .dat into a private cache, then re-emit only the
      categories the template uses into the served .dat (server-side ``UseChunkFiles``).
      "Changed" then means the *trimmed output* changed, i.e. the upstream database or the
      template's category set changed.
    * no mirror    — nothing to detect, so every cycle counts as a change.
    """
    if not GEO_MIRROR_ENABLED:
        return True

    site_categories, ip_categories = geobuild.categories_from_template(template)
    required = {"geosite.dat": site_categories, "geoip.dat": ip_categories}
    if not GEO_TRIM_ENABLED:
        changed = mirror.mirror_geo_files(required=required)
    else:
        mirror.mirror_geo_files(geo_dir=GEO_CACHE_DIR, required=required)  # full -> cache
        changed = geobuild.trim_all(GEO_CACHE_DIR, GEO_DIR, site_categories, ip_categories)

    # Happ and INCY both validate each served database against a <file>.sha256 sidecar
    # (a trimmed file's hash differs from upstream's, so we publish the hash of what we serve).
    checksums.write_sidecars(GEO_DIR)
    return changed


def update_routing(client):
    """Run one full update cycle against the given Remnawave client."""
    logger.info("Starting routing update...")

    template = templating.load_template()
    if not template:
        return

    # Refresh the local geo databases first, so the "re-download" signal we send to
    # clients points at an already up-to-date mirror.
    geo_changed = refresh_geo(template)

    on_change = STAMP_MODE == "on_geo_change"
    state_data = state.load_state() if on_change else {}
    last_updated, must_patch, new_state = decide_update(
        STAMP_MODE, geo_changed, state_data, time.time()
    )
    if on_change and new_state.get("last_updated") != state_data.get("last_updated"):
        # Persist the new stamp as "not applied yet" before touching the panel. If the
        # PATCH fails, the next cycle sees an unchanged database (the served file is
        # already new) — without this it would fall back to the old stamp, consider the
        # panel up to date and never tell clients to re-download until the next upstream
        # release. With it, the next cycle retries the same stamp.
        new_state["applied"] = False
        state.save_state(new_state)

    templating.apply_overrides(template, GEOIP_URL, GEOSITE_URL)
    templating.stamp_template(template, last_updated)
    if not templating.save_output(template):
        return

    links = templating.build_links(template)

    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            data = client.get_settings()
            if not data:
                logger.error("API error: 'response' object not found in server response.")
                return

            major = resolve_major_version(data)
            logger.info(f"Panel API detected as v{major}.x" if major else "Panel version unknown")

            before = copy.deepcopy(data.get("responseRules"))
            summary = apply_changes(
                data,
                links,
                enable_happ=ENABLE_HAPP,
                enable_incy=ENABLE_INCY,
                enable_fixerrorvpn=ENABLE_FIXERRORVPN,
                enable_v2run=ENABLE_V2RUN,
                incy_autorouting=AUTOROUTING_ENABLED,
                fixerrorvpn_autorouting=AUTOROUTING_ENABLED,
            )
            extra = legacy_happ_cleanup(data, major)

            if not must_patch:
                # Geo database unchanged, so LastUpdated stays as it was. The panel is still
                # checked against what it should carry: a newly enabled client, a rule added
                # in the panel or a header removed by hand is fixed now, not at the next
                # database update — and clients are not told to re-download anything.
                if not extra and data.get("responseRules") == before:
                    logger.info("Geo database unchanged — panel already up to date.")
                    if on_change:
                        new_state["applied"] = True
                        state.save_state(new_state)
                    return
                logger.info(
                    "Geo database unchanged, but the panel's rules differ from what they "
                    "should be — re-syncing them (LastUpdated kept)."
                )

            client.patch_settings(remnawave.build_patch_payload(data, extra))
            if on_change:
                new_state["applied"] = True
                state.save_state(new_state)
            logger.info("✅ Remnawave database updated successfully! " + " | ".join(summary))
            return

        except ValueError as e:
            # Malformed settings payload — retrying will not help.
            logger.error(f"❌ Unexpected API response: {e}")
            return

        except requests.exceptions.RequestException as e:
            logger.error(f"❌ Error while calling the Remnawave API: {e}")
            if getattr(e, "response", None) is not None:
                logger.error(f"Server response: {e.response.text}")

            if attempt < RETRY_ATTEMPTS and not shutdown_event.is_set():
                wait = 5 * attempt
                logger.info(f"Retrying in {wait} sec (attempt {attempt}/{RETRY_ATTEMPTS})...")
                interruptible_sleep(wait)
            else:
                logger.error("All attempts exhausted. Waiting for the next cycle.")
