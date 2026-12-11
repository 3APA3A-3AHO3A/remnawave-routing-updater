"""Tests for the pure stamping/patch decision (``core.decide_update``).

No I/O, no fixtures — just data in, data out, mirroring the project's DI style.
"""

from routing_updater import core


def test_interval_always_stamps_now_and_patches():
    last_updated, must_patch, _ = core.decide_update("interval", False, {}, 1000)
    assert last_updated == "1000"
    assert must_patch is True

    # Even with prior state, interval keeps stamping and patching every cycle.
    lu2, must2, _ = core.decide_update(
        "interval", False, {"last_updated": "5", "applied": True}, 2000
    )
    assert lu2 == "2000"
    assert must2 is True


def test_on_change_first_run_stamps_and_patches():
    last_updated, must_patch, new_state = core.decide_update("on_geo_change", False, {}, 1000)
    assert last_updated == "1000"  # first run is treated as a change
    assert must_patch is True
    assert new_state["last_updated"] == "1000"


def test_on_change_unchanged_keeps_stamp_and_skips_patch():
    prev = {"last_updated": "1000", "applied": True}
    last_updated, must_patch, new_state = core.decide_update("on_geo_change", False, prev, 5000)
    assert last_updated == "1000"  # stamp stays stable when nothing changed
    assert must_patch is False
    assert new_state["last_updated"] == "1000"


def test_on_change_changed_bumps_and_patches():
    prev = {"last_updated": "1000", "applied": True}
    last_updated, must_patch, _ = core.decide_update("on_geo_change", True, prev, 5000)
    assert last_updated == "5000"
    assert must_patch is True


def test_on_change_retries_patch_when_previously_unapplied():
    # File already carried a stamp but the panel patch never succeeded -> patch again.
    prev = {"last_updated": "1000"}
    last_updated, must_patch, _ = core.decide_update("on_geo_change", False, prev, 5000)
    assert last_updated == "1000"
    assert must_patch is True


def test_decide_update_does_not_mutate_input_state():
    prev = {"last_updated": "1000", "applied": True}
    core.decide_update("on_geo_change", True, prev, 9999)
    assert prev == {"last_updated": "1000", "applied": True}


def test_failed_patch_after_geo_change_is_retried_with_the_new_stamp(monkeypatch, tmp_path):
    # Regression: the database changed, the panel PATCH failed. The next cycle sees an
    # unchanged database (the served file is already new); it must still push the NEW
    # stamp, not fall back to the old one and report "already up to date".
    import requests

    from routing_updater import state, templating

    state_path = str(tmp_path / "state.json")
    state.save_state({"last_updated": "100", "applied": True}, state_path)
    monkeypatch.setattr(state, "GEO_STATE_PATH", state_path)
    monkeypatch.setattr(templating, "load_template", lambda: {"Name": "T"})
    monkeypatch.setattr(templating, "save_output", lambda template: True)
    monkeypatch.setattr(core, "STAMP_MODE", "on_geo_change")
    monkeypatch.setattr(core, "RETRY_ATTEMPTS", 1)
    monkeypatch.setattr(core, "ENABLE_HAPP", True)
    monkeypatch.setattr(core, "ENABLE_INCY", False)
    monkeypatch.setattr(core, "ENABLE_FIXERRORVPN", False)
    monkeypatch.setattr(core, "ENABLE_V2RUN", False)

    stamps = []
    monkeypatch.setattr(templating, "stamp_template", lambda t, lu: stamps.append(lu))

    class Client:
        def __init__(self, fail):
            self.fail, self.patched = fail, None

        def get_settings(self):
            return {"uuid": "u", "responseRules": None}

        def patch_settings(self, data):
            if self.fail:
                raise requests.exceptions.ConnectionError("panel down")
            self.patched = data

    monkeypatch.setattr(core.time, "time", lambda: 200)
    monkeypatch.setattr(core, "refresh_geo", lambda template: True)
    core.update_routing(Client(fail=True))
    assert state.load_state(state_path) == {"last_updated": "200", "applied": False}

    monkeypatch.setattr(core.time, "time", lambda: 300)
    monkeypatch.setattr(core, "refresh_geo", lambda template: False)
    ok = Client(fail=False)
    core.update_routing(ok)
    assert stamps == ["200", "200"]  # the new stamp, not the old "100"
    assert ok.patched is not None
    assert state.load_state(state_path) == {"last_updated": "200", "applied": True}
