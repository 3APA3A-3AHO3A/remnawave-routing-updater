"""Pure business logic for response rules.

This module is deliberately free of I/O (no network, no files). Every function
takes plain dicts/lists and returns plain data, which is exactly why it is the
easiest part of the project to unit-test — see tests/test_rules.py.

Everything the updater writes lives inside ``responseRules``. That container has the
same shape on panel 2.x and 3.x, which is what makes the updater version-agnostic.
"""

import copy
import re

from .logger import logger

# The only config version the panel accepts today (RESPONSE_RULES_CONFIG_VERSION).
RESPONSE_RULES_VERSION = "1"

# Used for a created rule when no existing rule answers the client.
DEFAULT_RESPONSE_TYPE = "XRAY_BASE64"

# Types that return a subscription. The others (BROWSER, BLOCK, STATUS_CODE_*, SOCKET_DROP)
# answer with a page, an error or nothing, so a client rule must never inherit them.
SUBSCRIPTION_TYPES = frozenset(
    {"XRAY_JSON", "XRAY_BASE64", "MIHOMO", "STASH", "CLASH", "SINGBOX"}
)

# Routing headers of another client (its link, its database schedule) — never inherited.
ROUTING_HEADERS = ("routing", "autorouting", "routing-geo-update-interval")


def rule_matches(rule, keyword):
    """True if the rule's name contains ``keyword`` (case-insensitive)."""
    if not isinstance(rule, dict):
        return False
    return keyword in (rule.get("name") or "").lower()


def rule_named(rule, names):
    """True if the rule's name equals one of ``names`` exactly (case-insensitive, trimmed).

    Used for extra rules picked by their full name: a substring would be too greedy
    (``xray`` also hits e.g. ``Xray TV``).
    """
    if not isinstance(rule, dict) or not names:
        return False
    return (rule.get("name") or "").strip().lower() in names


def upsert_header(headers, key, value):
    """Update a header value by key, or append it if the key is missing.

    Headers we do not manage (``support-email``, ``announce-url``, whatever else you
    set in the panel) are never read, reordered or dropped — only our own key is
    rewritten in place.
    """
    for header in headers:
        if header.get("key") == key:
            header["value"] = value
            return
    headers.append({"key": key, "value": value})
    logger.info(f"Header '{key}' was missing from the rule — added automatically.")


def remove_header(headers, key):
    """Drop every header with the given key. Returns True if anything was removed."""
    before = len(headers)
    headers[:] = [h for h in headers if h.get("key") != key]
    removed = len(headers) < before
    if removed:
        logger.info(f"Header '{key}' removed from the rule (no longer configured).")
    return removed


def apply_headers_to_matching_rules(rules, keyword, kv_pairs, remove_keys=()):
    """Update the headers of every rule whose name looks like ``keyword``.

    ``kv_pairs`` are upserted; any key in ``remove_keys`` is stripped afterwards, so a
    header that is no longer configured (e.g. ``autorouting`` once ``AUTOROUTING_URL`` is
    cleared) does not linger on an existing rule. A rule's own ``responseType``,
    ``conditions``, ``enabled`` flag and unrelated headers are never touched.
    Returns the number of rules that were modified.
    """
    count = 0
    for rule in rules:
        if not rule_matches(rule, keyword):
            continue
        _apply_to_rule(rule, kv_pairs, remove_keys)
        count += 1
    return count


def apply_headers_to_named_rules(rules, names, kv_pairs, skip_keyword=None):
    """Like ``apply_headers_to_matching_rules``, but for rules picked by exact name.

    Rules that already match ``skip_keyword`` are skipped, so a rule is never counted
    (or written) twice. Returns the names of the rules that were updated.
    """
    updated = []
    for rule in rules:
        if not rule_named(rule, names):
            continue
        if skip_keyword and rule_matches(rule, skip_keyword):
            continue
        _apply_to_rule(rule, kv_pairs, ())
        updated.append(rule.get("name"))
    return updated


def _apply_to_rule(rule, kv_pairs, remove_keys):
    """Upsert ``kv_pairs`` / strip ``remove_keys`` in one rule; nothing else is touched."""
    modifications = rule.get("responseModifications")
    if not isinstance(modifications, dict):
        modifications = {}
        rule["responseModifications"] = modifications

    headers = modifications.get("headers")
    if not isinstance(headers, list):
        headers = []
        modifications["headers"] = headers

    for key, value in kv_pairs:
        upsert_header(headers, key, value)
    for key in remove_keys:
        remove_header(headers, key)

    if rule.get("enabled") is False:
        logger.warning(
            f"Rule '{rule.get('name')}' is disabled in the panel — headers were "
            "refreshed, but the panel will not apply them until you enable it."
        )


def ensure_rules_config(data):
    """Return the mutable ``rules`` list of ``data['responseRules']``, creating it if needed.

    ``responseRules`` may legitimately be ``null`` (a panel that has never had a rule),
    so a plain ``setdefault`` is not enough — a ``None`` value has to be replaced with a
    fresh, schema-valid container.
    """
    container = data.get("responseRules")
    if not isinstance(container, dict):
        container = {}
        data["responseRules"] = container

    if not container.get("version"):
        container["version"] = RESPONSE_RULES_VERSION

    rules = container.get("rules")
    if not isinstance(rules, list):
        rules = []
        container["rules"] = rules

    return rules


def is_catch_all(rule):
    """True if the rule matches every request, i.e. it has no conditions.

    The panel's own comment says it best: "Assuming that if there are no conditions, the
    rule should be matched". The stock config ships exactly such a rule at the bottom —
    ``Fallback Base64``, flagged *system critical* — and it is why appending is wrong.
    """
    if not isinstance(rule, dict):
        return False
    return not rule.get("conditions")


def _condition_holds(condition, user_agent):
    """Evaluate one ``user-agent`` condition the way the panel does.

    Conditions on other headers cannot be checked from here and count as not matching.
    """
    if not isinstance(condition, dict):
        return False
    if (condition.get("headerName") or "").lower() != "user-agent":
        return False
    operator = condition.get("operator") or ""
    value = condition.get("value") or ""
    sensitive = condition.get("caseSensitive", True)
    negate = operator.startswith("NOT_")
    operator = operator.removeprefix("NOT_")

    if not sensitive:  # the panel lowercases both sides, a regex pattern included
        value, user_agent = value.lower(), user_agent.lower()
    if operator == "REGEX":
        try:
            hit = re.search(value, user_agent) is not None
        except re.error:
            return False
    elif operator == "EQUALS":
        hit = user_agent == value
    elif operator == "CONTAINS":
        hit = value in user_agent
    elif operator == "STARTS_WITH":
        hit = user_agent.startswith(value)
    elif operator == "ENDS_WITH":
        hit = user_agent.endswith(value)
    else:
        return False
    return hit != negate


def find_serving_rule(rule_list, user_agents):
    """Return the first enabled rule that answers the client in general, or None.

    ``user_agents`` are samples of different versions and platforms of one client; the rule
    has to match all of them. A rule for some versions only ("old Happ: please update") is
    passed over: a created rule goes below it, so it keeps working and is not copied.
    """
    for rule in rule_list:
        if not isinstance(rule, dict) or not rule.get("enabled", True):
            continue
        if is_catch_all(rule):
            return rule
        combine = any if rule.get("operator") == "OR" else all
        if all(
            combine(_condition_holds(c, user_agent) for c in rule["conditions"])
            for user_agent in user_agents
        ):
            return rule
    return None


def insert_rule(rule_list, new_rule, before_keyword=None, before_rule=None):
    """Insert ``new_rule`` where it will actually be evaluated. Returns its index.

    Rules are matched top-down and the first hit wins, so a rule appended *after* the
    catch-all can never match — it would be dead config. We therefore insert directly
    above the first catch-all, and only fall back to appending when there is none.

    ``before_keyword`` additionally puts the rule above the first rule whose name contains
    it — for a client whose User-Agent another client's rule would also catch (DoDo's
    "Happ/DoDoApp-compat" retry matches a ``Happ`` rule). ``before_rule`` is the rule that
    answers the client today: below it the new one would never be reached.
    """
    for index, rule in enumerate(rule_list):
        if not isinstance(rule, dict):
            continue
        if (rule.get("enabled", True) and is_catch_all(rule)) or (
            before_keyword and rule_matches(rule, before_keyword)
        ) or rule is before_rule:
            rule_list.insert(index, new_rule)
            return index
    rule_list.append(new_rule)
    return len(rule_list) - 1


def build_client_rule(name, user_agent_value, headers, response_type, inherit_from=None):
    """Build a default response rule matching a client by its user-agent.

    ``headers`` is a list of ``(key, value)`` pairs; pairs with a falsy value are
    skipped, so an unconfigured ``autorouting`` link yields no header at all rather
    than an empty one.

    ``inherit_from`` is the rule that answers the client today: its modifications (excluded
    hosts, template, HWID check, encryption, headers) are copied, so that the client keeps
    getting the same subscription and only the routing headers are new.
    """
    source = inherit_from.get("responseModifications") if inherit_from else None
    modifications = copy.deepcopy(source) if isinstance(source, dict) else {}
    if inherit_from and inherit_from.get("responseType") != response_type:
        modifications.pop("subscriptionTemplate", None)  # a template belongs to its type
    inherited = modifications.get("headers")
    modifications["headers"] = [
        header
        for header in (inherited if isinstance(inherited, list) else [])
        if str(header.get("key", "")).lower() not in ROUTING_HEADERS
    ] + [{"key": key, "value": value} for key, value in headers if value]

    return {
        "name": name,
        "enabled": True,
        "operator": "AND",
        "conditions": [
            {
                "headerName": "user-agent",
                "operator": "CONTAINS",
                "value": user_agent_value,
                "caseSensitive": False,
            }
        ],
        "responseType": response_type,
        "responseModifications": modifications,
    }
