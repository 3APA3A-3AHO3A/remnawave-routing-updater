"""Geo database mirror: pull geoip.dat / geosite.dat to this server.

Clients where GitHub is blocked can then fetch the databases from your own domain
(next to routing.json) instead of ``github.com``. Downloads are:

* conditional (``If-None-Match`` / 304) so unchanged files are not re-fetched;
* atomic (write to ``.tmp`` then ``os.replace``) so the reverse proxy never serves a
  half-written file;
* verified (the file must parse as a geo database, must match the upstream's
  ``<url>.sha256sum`` when one is published, and must not drop a category the template
  uses that the current copy has) — otherwise it is rejected and clients keep the last copy;
* fault-tolerant (a failed file is logged, not raised — clients keep the last copy).
"""

import hashlib
import os
import re

import requests

from .config import GEO_DIR, GEOIP_SOURCE_URL, GEOSITE_SOURCE_URL, REQUEST_TIMEOUT
from .geobuild import categories_of
from .logger import logger

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


def default_sources():
    """Map of ``filename -> upstream URL`` to mirror."""
    return {
        "geoip.dat": GEOIP_SOURCE_URL,
        "geosite.dat": GEOSITE_SOURCE_URL,
    }


def _upstream_sha256(url, timeout):
    """Return the hex digest from ``<url>.sha256sum``, or None if the source has none.

    Loyalsoldier (the default source) publishes ``geoip.dat.sha256sum`` /
    ``geosite.dat.sha256sum`` next to each file. A 404 means the source does not publish
    one (a custom mirror) — the file is then checked structurally only. Any other failure
    raises, so the download is retried next cycle instead of being served unverified.
    """
    resp = requests.get(url + ".sha256sum", timeout=timeout)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    token = resp.text.strip().split()[0] if resp.text.strip() else ""
    if not _HEX64.match(token):
        raise ValueError(f"{url}.sha256sum is not a sha256sum line")
    return token.lower()


def _verify(name, url, content, dest, required, timeout):
    """Raise ValueError if ``content`` must not replace ``dest``."""
    try:
        categories = categories_of(content)
    except ValueError as e:
        raise ValueError(f"not a valid geo database ({e})") from None

    expected = _upstream_sha256(url, timeout)
    if expected is None:
        logger.warning(f"{name}: source publishes no .sha256sum — checked structure only.")
    elif hashlib.sha256(content).hexdigest() != expected:
        raise ValueError("sha256 does not match the source's .sha256sum")

    if required and os.path.exists(dest):
        try:
            with open(dest, "rb") as f:
                had = categories_of(f.read())
        except ValueError:
            had = set()
        lost = (required & had) - categories
        if lost:
            raise ValueError(
                f"categories used by the template are gone from the new file: "
                f"{', '.join(sorted(lost))}"
            )


def _sha256_file(path):
    """Hex digest of a file, or None if it cannot be read."""
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, ValueError):
        return ""


def _write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _fetch_one(name, url, geo_dir, timeout, required=None):
    """Download one file if it changed upstream. Returns True if it was updated."""
    dest = os.path.join(geo_dir, name)
    etag_path = dest + ".etag"
    etag_sha_path = etag_path + ".sha256"  # hash of the file this ETag was given for

    # The ETag is sent only while the file it belongs to is still in place: with a deleted
    # or damaged file a 304 would keep it that way until the next upstream release.
    current = _sha256_file(dest)
    headers = {}
    etag = _read_text(etag_path)
    if etag and current and _read_text(etag_sha_path) == current:
        headers["If-None-Match"] = etag

    resp = requests.get(url, headers=headers, timeout=timeout)
    if resp.status_code == 304:
        logger.info(f"{name}: unchanged (304)")
        return False
    resp.raise_for_status()

    # Validate before anything is written: a rejected file must not be served, and its
    # ETag must not be stored either (or the next cycle would get 304 and keep it).
    _verify(name, url, resp.content, dest, required, timeout)

    new = hashlib.sha256(resp.content).hexdigest()
    if new != current:
        tmp = dest + ".tmp"
        with open(tmp, "wb") as f:
            f.write(resp.content)
        os.replace(tmp, dest)  # atomic: the proxy never sees a partial file

    new_etag = resp.headers.get("ETag")
    if new_etag:
        try:
            _write_text(etag_path, new_etag)
            _write_text(etag_sha_path, new)
        except OSError as e:
            # The new file is already served: the change must still be reported, or clients
            # would never be told to download it. Without a valid ETag the next cycle
            # simply downloads the file again.
            logger.warning(f"{name}: cannot store the ETag ({e})")

    if new == current:
        logger.info(f"{name}: unchanged (same content)")
        return False

    logger.info(f"{name}: updated ({len(resp.content)} bytes)")
    return True


def mirror_geo_files(geo_dir=None, sources=None, timeout=None, required=None):
    """Refresh every mirrored database. Returns True if at least one file changed.

    ``required`` maps a file name to the set of categories (UPPER) the template uses; a
    new copy that drops one of them while the current copy has it is rejected.
    """
    geo_dir = geo_dir or GEO_DIR
    sources = sources if sources is not None else default_sources()
    timeout = timeout or REQUEST_TIMEOUT

    os.makedirs(geo_dir, exist_ok=True)
    changed = False
    for name, url in sources.items():
        try:
            if _fetch_one(name, url, geo_dir, timeout, (required or {}).get(name)):
                changed = True
        except Exception as e:
            # Do not break the cycle: clients keep using the previous copy of the file.
            logger.error(f"Failed to mirror {name}: {e} — clients keep the previous copy.")
    return changed
