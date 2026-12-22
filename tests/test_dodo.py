"""DoDo: the same routing JSON as Happ — the served routing.json URL, or inline as a
``dodo://routing/onadd/<Base64URL>`` link when no public URL is configured.

Handled like Happ: the rule is updated in place, or created when missing — above the Happ
rule, since DoDo may retry a subscription with the User-Agent ``Happ/DoDoApp-compat``.
"""

import base64
import copy
import json

import pytest

from routing_updater import core, rules, templating

UUID = "0f2b0b3e-0000-4000-8000-000000000000"

# "?" and ">" in the JSON give "/" and "+" in plain Base64 — the link must have neither.
TEMPLATE = {
    "Name": "MyVPN",
    "GlobalProxy": "true",
    "DirectSites": ["geosite:private", "domain:a?b>c.example"],
    "Geoipurl": "https://sub.example/geoip.dat",
    "Geositeurl": "https://sub.example/geosite.dat",
    "LastUpdated": "1700000000",
}

LINKS = {
    "happ_routing": "happ://routing/onadd/B64",
    "incy_routing": "incy://routing/onadd/B64",
    "incy_autorouting": None,
    "dodo_routing": "dodo://routing/onadd/DODO",
    "v2run_routing": "v2run://routing/onadd/V2RUN",
}


def decode(link):
    payload = link.removeprefix("dodo://routing/onadd/")
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def rule(name, ua, headers=(), response_type="XRAY_JSON"):
    return {
        "name": name,
        "enabled": True,
        "operator": "AND",
        "conditions": [{"headerName": "user-agent", "operator": "CONTAINS", "value": ua}],
        "responseType": response_type,
        "responseModifications": {"headers": [{"key": k, "value": v} for k, v in headers]},
    }


def fallback(response_type="XRAY_BASE64"):
    return {"name": "Fallback", "enabled": True, "conditions": [], "responseType": response_type}


def panel(*rule_list):
    return {"uuid": UUID, "responseRules": {"version": "1", "rules": list(rule_list)}}


def headers(r):
    return [(h["key"], h["value"]) for h in r["responseModifications"]["headers"]]


def run(data, **kwargs):
    kwargs.setdefault("enable_happ", False)
    kwargs.setdefault("enable_incy", False)
    kwargs.setdefault("enable_dodo", True)
    return core.apply_changes(data, LINKS, **kwargs)


def test_routing_is_the_served_routing_json_url_when_configured(monkeypatch):
    # The form a live DoDo rule already works with: a plain URL of the served routing.json.
    monkeypatch.setattr(templating, "AUTOROUTING_ENABLED", True)
    monkeypatch.setattr(templating, "AUTOROUTING_URL", "https://sub.example/routing.json")
    assert templating.build_links(dict(TEMPLATE))["dodo_routing"] == (
        "https://sub.example/routing.json"
    )


def test_link_carries_the_happ_json_as_unpadded_base64url(monkeypatch):
    monkeypatch.setattr(templating, "AUTOROUTING_ENABLED", False)
    links = templating.build_links(dict(TEMPLATE))
    link = links["dodo_routing"]
    payload = link.removeprefix("dodo://routing/onadd/")
    assert not set(payload) & set("+/=")
    assert decode(link) == TEMPLATE
    # Same JSON as Happ gets, only another encoding and scheme.
    happ_payload = links["happ_routing"].removeprefix("happ://routing/onadd/")
    assert json.loads(base64.b64decode(happ_payload)) == decode(link)


def test_same_stamp_gives_the_same_link():
    assert (
        templating.build_links(dict(TEMPLATE))["dodo_routing"]
        == templating.build_links(dict(TEMPLATE))["dodo_routing"]
    )


def test_existing_rule_gets_routing_and_keeps_its_own_headers():
    dodo = rule(
        "DoDo",
        "dodoapp",
        [("routing", "https://sub.example/routing.json"), ("x-dodo-provider-logo-url", "L")],
    )
    data = panel(dodo, fallback())

    summary = run(data)

    assert headers(dodo) == [
        ("routing", LINKS["dodo_routing"]),
        ("x-dodo-provider-logo-url", "L"),
    ]
    assert dodo["responseType"] == "XRAY_JSON"
    assert summary == ["DoDo: 1 rule(s) updated"]


def test_missing_rule_is_created_above_the_happ_rule():
    data = panel(rule("Incy", "Incy"), rule("Happ", "Happ"), fallback("XRAY_JSON"))

    summary = run(data, enable_happ=True)

    names = [r["name"] for r in data["responseRules"]["rules"]]
    assert names == ["Incy", "DoDo", "Happ", "Fallback"]
    created = data["responseRules"]["rules"][1]
    assert created["conditions"][0]["value"] == "DoDoApp"
    assert created["conditions"][0]["caseSensitive"] is False  # also "Happ/DoDoApp-compat"
    assert created["responseType"] == "XRAY_JSON"  # inherited from the catch-all
    assert headers(created) == [("routing", LINKS["dodo_routing"])]
    assert summary[1].startswith("DoDo: no rule found — created at position 2")


def test_missing_rule_without_happ_goes_above_the_catch_all():
    data = panel(rule("Incy", "Incy"), fallback())
    run(data, dodo_response_type="XRAY_JSON")
    created = data["responseRules"]["rules"][1]
    assert created["name"] == "DoDo"
    assert created["responseType"] == "XRAY_JSON"


def test_no_rule_and_creation_off_only_warns(caplog):
    data = panel(rule("Happ", "Happ"), fallback())
    summary = run(data, create_missing=False)
    assert [r["name"] for r in data["responseRules"]["rules"]] == ["Happ", "Fallback"]
    assert summary == ["DoDo: no rule found — skipped"]


def test_disabled_dodo_leaves_its_rule_alone():
    dodo = rule("DoDo", "dodoapp", [("routing", "OLD")])
    data = panel(dodo, fallback())
    assert run(data, enable_dodo=False) == []
    assert headers(dodo) == [("routing", "OLD")]


def test_insert_rule_before_keyword_or_catch_all_whichever_comes_first():
    rule_list = [{"name": "A", "conditions": [1]}, fallback(), {"name": "Happ", "conditions": [1]}]
    assert rules.insert_rule(rule_list, {"name": "DoDo"}, before_keyword="happ") == 1


def test_created_rule_inherits_from_the_rule_that_serves_the_client():
    generic = rule("Xray", "app", [("routing", "happ://x"), ("support-url", "S")])
    generic["conditions"][0]["caseSensitive"] = False
    generic["responseModifications"].update(
        excludeHostsByTags=["TAG"], subscriptionTemplate="T", disableHwidCheck=True
    )
    before = copy.deepcopy(generic)
    data = panel(generic, fallback("BLOCK"))

    run(data)

    created, kept, _ = data["responseRules"]["rules"]
    assert created["name"] == "DoDo"  # above the rule that would otherwise answer first
    assert created["responseType"] == "XRAY_JSON"
    assert headers(created) == [("support-url", "S"), ("routing", LINKS["dodo_routing"])]
    assert created["responseModifications"]["excludeHostsByTags"] == ["TAG"]
    assert created["responseModifications"]["subscriptionTemplate"] == "T"
    assert created["responseModifications"]["disableHwidCheck"] is True
    assert kept == before


def test_blocked_client_gets_no_rule_unless_a_type_is_set(caplog):
    for blocked in ("BLOCK", "STATUS_CODE_404", "STATUS_CODE_451", "SOCKET_DROP", "BROWSER"):
        data = panel(rule("Happ", "Happ"), fallback(blocked))
        before = copy.deepcopy(data)
        assert run(data) == [f"DoDo: answered with {blocked} — skipped"]
        assert data == before
    assert any("DODO_RESPONSE_TYPE" in r.getMessage() for r in caplog.records)

    data = panel(fallback("BLOCK"))
    data["responseRules"]["rules"][0]["responseModifications"] = {"respondWithRemarks": ["no"]}
    run(data, dodo_response_type="XRAY_JSON")
    created = data["responseRules"]["rules"][0]
    assert created["responseType"] == "XRAY_JSON"
    assert list(created["responseModifications"]) == ["headers"]


@pytest.mark.parametrize("kind", ["BLOCK", "XRAY_BASE64"])
def test_rule_for_some_versions_stays_above_and_is_not_copied(kind):
    old = rule("Outdated", r"^Happ/[1-4]\.", response_type=kind)
    old["conditions"][0].update(operator="REGEX", caseSensitive=True)
    old["responseModifications"] = {"respondWithRemarks": ["Update the app"]}
    data = panel(old, fallback("XRAY_JSON"))

    run(data, enable_happ=True, enable_dodo=False)

    assert [r["name"] for r in data["responseRules"]["rules"]] == ["Outdated", "Happ", "Fallback"]
    created = data["responseRules"]["rules"][1]
    assert created["responseType"] == "XRAY_JSON"
    assert list(created["responseModifications"]) == ["headers"]


def test_client_served_by_no_rule_is_not_let_in():
    data = panel(rule("Clash", "clash"))
    before = copy.deepcopy(data)
    assert run(data) == ["DoDo: not served by any rule — skipped"]
    assert data == before
    run(data, dodo_response_type="XRAY_JSON")
    assert [r["name"] for r in data["responseRules"]["rules"]] == ["Clash", "DoDo"]


@pytest.mark.parametrize("empty", [None, {"version": "1", "rules": []}])
def test_empty_panel_gets_rules_for_every_client(empty):
    data = {"uuid": UUID, "responseRules": empty}
    run(data, enable_happ=True, enable_incy=True, enable_v2run=True)
    names = [r["name"] for r in data["responseRules"]["rules"]]
    assert sorted(names) == ["DoDo", "Happ", "Incy", "v2run"]
    assert names.index("DoDo") < names.index("Happ")
