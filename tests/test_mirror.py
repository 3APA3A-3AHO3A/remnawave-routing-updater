"""Tests for the geo mirror. The network is faked via monkeypatch; files go to tmp_path."""

import hashlib

import pytest

from routing_updater import geobuild, mirror


def _dat(*names):
    """A minimal well-formed .dat with the given categories."""
    entries = []
    for n in names:
        cc = n.encode()
        entries.append(bytes([0x0A, len(cc)]) + cc)
    return geobuild.serialize_entries(entries)


DATA = _dat("PRIVATE", "CATEGORY-RU")
OK = _dat("GOOGLE")


class FakeResp:
    def __init__(self, status, content=b"", etag=None):
        self.status_code = status
        self.content = content
        self.text = content.decode("utf-8", "replace")
        self.headers = {"ETag": etag} if etag else {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_first_download_writes_file_and_etag(tmp_path, monkeypatch):
    seen = {}

    def fake_get(url, headers=None, timeout=None):
        if url.endswith(".sha256sum"):
            return FakeResp(404)
        seen["headers"] = headers or {}
        return FakeResp(200, DATA, etag='"abc"')

    monkeypatch.setattr(mirror.requests, "get", fake_get)

    changed = mirror.mirror_geo_files(
        geo_dir=str(tmp_path), sources={"geoip.dat": "http://x"}, timeout=5
    )

    assert changed is True
    assert (tmp_path / "geoip.dat").read_bytes() == DATA
    assert (tmp_path / "geoip.dat.etag").read_text() == '"abc"'
    assert "If-None-Match" not in seen["headers"]  # nothing to send on first run


def test_unchanged_returns_false_and_sends_etag(tmp_path, monkeypatch):
    (tmp_path / "geoip.dat").write_bytes(DATA)
    (tmp_path / "geoip.dat.etag").write_text('"abc"')
    (tmp_path / "geoip.dat.etag.sha256").write_text(hashlib.sha256(DATA).hexdigest())
    seen = {}

    def fake_get(url, headers=None, timeout=None):
        seen["headers"] = headers or {}
        return FakeResp(304)

    monkeypatch.setattr(mirror.requests, "get", fake_get)

    changed = mirror.mirror_geo_files(
        geo_dir=str(tmp_path), sources={"geoip.dat": "http://x"}, timeout=5
    )

    assert changed is False
    assert seen["headers"].get("If-None-Match") == '"abc"'


def test_one_failure_does_not_break_the_other(tmp_path, monkeypatch):
    def fake_get(url, headers=None, timeout=None):
        if "bad" in url:
            raise RuntimeError("boom")
        if url.endswith(".sha256sum"):
            return FakeResp(404)
        return FakeResp(200, OK, etag='"e"')

    monkeypatch.setattr(mirror.requests, "get", fake_get)

    changed = mirror.mirror_geo_files(
        geo_dir=str(tmp_path),
        sources={"geoip.dat": "http://good", "geosite.dat": "http://bad"},
        timeout=5,
    )

    assert changed is True
    assert (tmp_path / "geoip.dat").exists()
    assert not (tmp_path / "geosite.dat").exists()  # failed file left absent, not partial


def _serve(content, sidecar):
    """fake requests.get: the file itself, and ``sidecar`` (bytes or a status int)."""

    def fake_get(url, headers=None, timeout=None):
        if url.endswith(".sha256sum"):
            return FakeResp(sidecar) if isinstance(sidecar, int) else FakeResp(200, sidecar)
        return FakeResp(200, content, etag='"new"')

    return fake_get


def _sum(content, name="geosite.dat"):
    return f"{hashlib.sha256(content).hexdigest()}  {name}\n".encode()


def _run(tmp_path, required=None):
    return mirror.mirror_geo_files(
        geo_dir=str(tmp_path),
        sources={"geosite.dat": "http://src/geosite.dat"},
        timeout=5,
        required=required,
    )


def test_matching_upstream_checksum_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(mirror.requests, "get", _serve(DATA, _sum(DATA)))
    assert _run(tmp_path) is True
    assert (tmp_path / "geosite.dat").read_bytes() == DATA


@pytest.mark.parametrize(
    "content, sidecar",
    [
        (DATA, _sum(b"something else")),  # hash mismatch (corrupted / mixed release)
        (b"<html>rate limited</html>", 404),  # HTML error page with HTTP 200
        (DATA[:-3], 404),  # truncated download
        (b"", 404),  # empty body
        (DATA, b"not a checksum"),  # garbage sidecar
        (DATA, 500),  # sidecar unavailable: retry next cycle, do not serve unverified
    ],
)
def test_bad_download_keeps_previous_copy_and_etag(tmp_path, monkeypatch, content, sidecar):
    (tmp_path / "geosite.dat").write_bytes(OK)
    (tmp_path / "geosite.dat.etag").write_text('"old"')
    monkeypatch.setattr(mirror.requests, "get", _serve(content, sidecar))

    assert _run(tmp_path) is False
    assert (tmp_path / "geosite.dat").read_bytes() == OK  # clients keep the last good copy
    # The ETag is not advanced, so the next cycle downloads again instead of getting 304.
    assert (tmp_path / "geosite.dat.etag").read_text() == '"old"'


def test_file_losing_a_used_category_is_rejected(tmp_path, monkeypatch):
    (tmp_path / "geosite.dat").write_bytes(_dat("PRIVATE", "CATEGORY-RU"))
    new = _dat("PRIVATE")  # upstream dropped CATEGORY-RU, which the template uses
    monkeypatch.setattr(mirror.requests, "get", _serve(new, _sum(new)))

    assert _run(tmp_path, {"geosite.dat": {"PRIVATE", "CATEGORY-RU"}}) is False
    assert (tmp_path / "geosite.dat").read_bytes() == _dat("PRIVATE", "CATEGORY-RU")


def test_dropping_an_unused_category_is_fine(tmp_path, monkeypatch):
    (tmp_path / "geosite.dat").write_bytes(_dat("PRIVATE", "OLD-UNUSED"))
    new = _dat("PRIVATE")
    monkeypatch.setattr(mirror.requests, "get", _serve(new, _sum(new)))

    assert _run(tmp_path, {"geosite.dat": {"PRIVATE"}}) is True


@pytest.mark.parametrize("local", [None, b"damaged", OK])
def test_missing_or_changed_file_is_downloaded_despite_the_etag(tmp_path, monkeypatch, local):
    seen = []

    def fake_get(url, headers=None, timeout=None):
        if url.endswith(".sha256sum"):
            return FakeResp(200, _sum(DATA))
        seen.append(headers or {})
        return FakeResp(304) if headers else FakeResp(200, DATA, etag='"new"')

    monkeypatch.setattr(mirror.requests, "get", fake_get)
    assert _run(tmp_path) is True
    if local is None:
        (tmp_path / "geosite.dat").unlink()
    else:
        (tmp_path / "geosite.dat").write_bytes(local)

    assert _run(tmp_path) is True
    assert (tmp_path / "geosite.dat").read_bytes() == DATA
    assert _run(tmp_path) is False
    assert seen == [{}, {}, {"If-None-Match": '"new"'}]


def test_same_content_is_not_reported_as_a_change(tmp_path, monkeypatch):
    # First run after an upgrade: the file and its ETag are there, the hash is not yet.
    (tmp_path / "geosite.dat").write_bytes(DATA)
    (tmp_path / "geosite.dat.etag").write_text('"old"')
    monkeypatch.setattr(mirror.requests, "get", _serve(DATA, _sum(DATA)))
    assert _run(tmp_path) is False
    assert (tmp_path / "geosite.dat.etag").read_text() == '"new"'


def test_change_is_reported_even_if_the_etag_cannot_be_stored(tmp_path, monkeypatch):
    def no_space(path, text):
        raise OSError("No space left on device")

    (tmp_path / "geosite.dat").write_bytes(OK)
    monkeypatch.setattr(mirror.requests, "get", _serve(DATA, _sum(DATA)))
    monkeypatch.setattr(mirror, "_write_text", no_space)
    assert _run(tmp_path) is True
    assert (tmp_path / "geosite.dat").read_bytes() == DATA
