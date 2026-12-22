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
    DODO_RESPONSE_TYPE,
    DODO_RULE_MATCH,
    ENABLE_DODO,
    ENABLE_HAPP,
    ENABLE_INCY,
    ENABLE_V2RUN,
    GEO_CACHE_DIR,
    GEO_DIR,
    GEO_MIRROR_ENABLED,
    GEO_TRIM_ENABLED,
    GEOIP_URL,
    GEOSITE_URL,
    HAPP_EXTRA_RULES,
    HAPP_RESPONSE_TYPE,
    HAPP_RULE_MATCH,
    INCY_GEO_UPDATE_HOURS,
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

# Old and future versions on different platforms: a rule that answers all of them answers the
# client in general, not one version of it.
SAMPLE_USER_AGENTS = {
    "Happ": ("Happ/1.0.0", "Happ/4.4.1/Android/17891107313301967618", "Happ/99.9.9/ios/1"),
    "Incy": ("INCY/1.0.0", "INCY/4.4.1/Android", "INCY/99.9.9/ios"),
    "DoDo": ("DoDoApp", "DoDoApp/1.0.0 (Android 14)", "DoDoApp/99.9.9 (Windows 11)"),
    "v2run": ("v2run/ios/1.0.0", "v2run/ios/4.4.1", "v2run/ios/99.9.9"),
}


def _sync_client_rules(
    data,
    *,
    keyword,
    rule_name,
    user_agent,
    kv_pairs,
    remove_keys,
    response_type,
    create_missing,
    before_keyword=None,
    sample_user_agents,
    had_rules,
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

    # The rule that answers this client today. Taking over its type and modifications means
    # that creating the rule changes nothing for the client but the routing headers.
    serving = rules.find_serving_rule(existing or [], sample_user_agents)
    if not response_type and had_rules:
        if not serving:
            logger.warning(
                f"No response rule answers {rule_name} in general, so the panel refuses it "
                f"(403) — a rule for {rule_name} was not created. To let {rule_name} in, add a "
                f"rule in the panel or set {rule_name.upper()}_RESPONSE_TYPE."
            )
            return f"{rule_name}: not served by any rule — skipped"
        current_type = serving.get("responseType")
        if current_type and current_type not in rules.SUBSCRIPTION_TYPES:
            logger.warning(
                f"{rule_name} is answered by the rule '{serving.get('name')}' "
                f"({current_type}), which returns no subscription — a rule for {rule_name} was "
                f"not created, so that it stays that way. To let {rule_name} in, add a rule in "
                f"the panel or set {rule_name.upper()}_RESPONSE_TYPE."
            )
            return f"{rule_name}: answered with {current_type} — skipped"

    rule_list = rules.ensure_rules_config(data)
    effective_type = (
        response_type
        or (serving or {}).get("responseType")
        or rules.DEFAULT_RESPONSE_TYPE
    )
    # Modifications of a rule that refuses the client are not a subscription setup to copy.
    refuses = not serving or serving.get("responseType") not in rules.SUBSCRIPTION_TYPES
    inherit = None if refuses else serving
    position = rules.insert_rule(
        rule_list,
        rules.build_client_rule(
            rule_name, user_agent, kv_pairs, effective_type, inherit_from=inherit
        ),
        before_keyword=before_keyword,
        before_rule=serving,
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


def apply_changes(
    data,
    links,
    *,
    enable_happ,
    enable_incy,
    enable_dodo=False,
    enable_v2run=False,
    incy_autorouting=True,
    incy_geo_update_hours=None,
    happ_response_type=HAPP_RESPONSE_TYPE,
    incy_response_type=INCY_RESPONSE_TYPE,
    v2run_response_type=V2RUN_RESPONSE_TYPE,
    dodo_response_type=DODO_RESPONSE_TYPE,
    happ_match=HAPP_RULE_MATCH,
    incy_match=INCY_RULE_MATCH,
    dodo_match=DODO_RULE_MATCH,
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

    DoDo is handled like Happ (one ``routing`` header with the same JSON: the served
    ``routing.json`` URL, or a ``dodo://`` link without one). A missing DoDo rule is
    created above the Happ rule, not just above the catch-all: DoDo may retry with the
    User-Agent ``Happ/DoDoApp-compat``.

    ``incy_geo_update_hours`` goes into INCY's ``routing-geo-update-interval`` header.
    ``None`` leaves that header alone, so a value set by hand in the panel stays.

    ``happ_extra_rules`` are full rule names (e.g. a generic ``Xray`` rule) that get the
    same Happ ``routing`` header. They are updated only, never created, and they do not
    count as "the Happ rule exists" — a missing Happ rule is still created as usual.

    v2run is handled like Happ (one ``routing`` header, rule created when missing), but its
    link carries its own profile format — see ``templating.to_v2run_profile``.
    """
    summary = []
    # Decided once: the first created rule must not make an empty panel look like one that
    # refuses the other clients.
    container = data.get("responseRules")
    had_rules = bool(container.get("rules")) if isinstance(container, dict) else False

    if enable_happ:
        happ_pairs = [("routing", links["happ_routing"])]
        result = _sync_client_rules(
            data,
            keyword=happ_match,
            rule_name="Happ",
            user_agent="Happ",
            sample_user_agents=SAMPLE_USER_AGENTS["Happ"],
            had_rules=had_rules,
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
        if incy_geo_update_hours is not None:
            kv_pairs.append(("routing-geo-update-interval", str(incy_geo_update_hours)))

        note = "" if autorouting_link else " (routing only, autorouting skipped)"
        summary.append(
            _sync_client_rules(
                data,
                keyword=incy_match,
                rule_name="Incy",
                user_agent="Incy",
                sample_user_agents=SAMPLE_USER_AGENTS["Incy"],
                had_rules=had_rules,
                kv_pairs=kv_pairs,
                remove_keys=remove_keys,
                response_type=incy_response_type,
                create_missing=create_missing,
            )
            + note
        )

    if enable_dodo:
        summary.append(
            _sync_client_rules(
                data,
                keyword=dodo_match,
                rule_name="DoDo",
                user_agent="DoDoApp",
                sample_user_agents=SAMPLE_USER_AGENTS["DoDo"],
                had_rules=had_rules,
                kv_pairs=[("routing", links["dodo_routing"])],
                remove_keys=(),
                response_type=dodo_response_type,
                create_missing=create_missing,
                before_keyword=happ_match,
            )
        )

    if enable_v2run:
        summary.append(
            _sync_client_rules(
                data,
                keyword=v2run_match,
                rule_name="v2run",
                user_agent="v2run",
                sample_user_agents=SAMPLE_USER_AGENTS["v2run"],
                had_rules=had_rules,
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
            "proxy is not serving routing.json — see docs/en/reverse-proxy.md in the repository."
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
                enable_dodo=ENABLE_DODO,
                enable_v2run=ENABLE_V2RUN,
                incy_autorouting=AUTOROUTING_ENABLED,
                incy_geo_update_hours=INCY_GEO_UPDATE_HOURS,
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
