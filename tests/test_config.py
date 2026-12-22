"""Tests for reading the environment: placeholders and empty values."""

import importlib
import json

import pytest

from routing_updater import config, geobuild, templating


@pytest.fixture
def load(monkeypatch):
    def _load(**env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        return importlib.reload(config)

    yield _load
    monkeypatch.undo()
    importlib.reload(config)


@pytest.mark.parametrize(
    "url, placeholder",
    [
        ("https://sub.your-domain.com/geoip.dat", True),
        ("https://example.com/routing.json", True),
        ("sub.your-domain.com/geoip.dat", True),
        ("https://my-example.com/routing.json", False),
        ("https://sub.example.org/geoip.dat", False),
        ("", False),
    ],
)
def test_is_placeholder_url(url, placeholder):
    assert config.is_placeholder_url(url) is placeholder


def test_sample_addresses_count_as_not_set(load):
    cfg = load(
        AUTOROUTING_URL="https://sub.your-domain.com/routing.json",
        GEOIP_URL="https://sub.your-domain.com/geoip.dat",
        GEOSITE_URL="https://cdn.example.org/geosite.dat",
    )
    assert cfg.AUTOROUTING_ENABLED is False
    assert cfg.GEOIP_URL == ""
    assert cfg.GEOSITE_URL == "https://cdn.example.org/geosite.dat"


def test_empty_rule_match_means_the_default(load):
    cfg = load(HAPP_RULE_MATCH="", DODO_RULE_MATCH="  ", INCY_RULE_MATCH=" My ")
    assert (cfg.HAPP_RULE_MATCH, cfg.DODO_RULE_MATCH, cfg.INCY_RULE_MATCH) == ("happ", "dodo", "my")


def test_negated_geoip_keeps_its_category():
    _, ip = geobuild.categories_from_template({"DirectIp": ["geoip:!ru", "geoip:private"]})
    assert ip == {"RU", "PRIVATE"}


def test_output_is_replaced_atomically(tmp_path, monkeypatch):
    target = tmp_path / "routing.json"
    target.write_text("old")
    monkeypatch.setattr(templating, "OUTPUT_PATH", str(target))
    assert templating.save_output({"a": 1}) is True
    assert json.loads(target.read_text()) == {"a": 1}
    assert templating.save_output({"a": object()}) is False  # fails half way
    assert json.loads(target.read_text()) == {"a": 1}


@pytest.mark.parametrize(
    "seconds, hours",
    [(21600, 6), (3600, 1), (3601, 2), (600, 1), (0, 1), (10**9, 8760)],
)
def test_geo_update_hours(seconds, hours):
    assert config.geo_update_hours(seconds) == hours


MIRROR = {
    "GEO_MIRROR_ENABLED": "true",
    "GEOIP_URL": "https://cdn.example.org/geoip.dat",
    "GEOSITE_URL": "https://cdn.example.org/geosite.dat",
    "UPDATE_INTERVAL_SECONDS": "43200",
}


@pytest.mark.parametrize(
    "override, hours",
    [
        ({}, 12),
        ({"GEO_MIRROR_ENABLED": "false"}, None),
        ({"GEOIP_URL": ""}, None),
        ({"GEOSITE_URL": ""}, None),
        ({"INCY_GEO_AUTO_UPDATE": "false"}, None),
    ],
)
def test_incy_geo_interval_follows_the_update_interval_with_the_mirror(load, override, hours):
    assert load(**{**MIRROR, **override}).INCY_GEO_UPDATE_HOURS == hours
