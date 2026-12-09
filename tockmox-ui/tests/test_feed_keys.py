# SPDX-License-Identifier: Apache-2.0
"""The release feed's public keys: the chart default and SECURITY.md name the same two keys, in the same order.

  pinned   tockmoxUi.config.updateCheck.publicKeys in the chart is a list of exactly two keys, the current one first
           and the pre-committed next one second; each is base64 of a raw 32-byte Ed25519 public key, as feed.py reads it
  off      the default pins the keys and nothing else: the check stays off, and no feed URL is set
  agreed   SECURITY.md publishes the same two keys in the same order, with fingerprints that match them, so changing a
           key means changing it in two files
  used     a feed signed by a key that is not pinned verifies against nothing the chart ships

Run from tockmox-ui/: python -m pytest tests/test_feed_keys.py
"""
import base64
import hashlib
import re
import sys
from pathlib import Path

import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import feed as feedmod  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
VALUES = REPO / "charts" / "tockmox-ai" / "values.yaml"
SECURITY = REPO / "SECURITY.md"
ROW = re.compile(r"^(current|next)\s+([A-Za-z0-9+/]{43}=)\s+SHA256:([A-Za-z0-9+/]{43})\s*$")


def chart_update_check():
    values = yaml.safe_load(VALUES.read_text())
    return ((values.get("tockmoxUi") or {}).get("config") or {}).get("updateCheck") or {}


def security_rows():
    return [m.groups() for m in (ROW.match(line) for line in SECURITY.read_text().splitlines()) if m]


def fingerprint(key_b64):
    return base64.b64encode(hashlib.sha256(base64.b64decode(key_b64)).digest()).decode().rstrip("=")


def test_the_chart_pins_two_ed25519_keys_current_first():
    keys = chart_update_check().get("publicKeys")
    assert isinstance(keys, list) and len(keys) == 2
    assert keys[0] != keys[1]
    for k in keys:
        raw = base64.b64decode(k, validate=True)
        assert len(raw) == 32
        Ed25519PublicKey.from_public_bytes(raw)


def test_the_default_pins_keys_and_leaves_the_check_off():
    upd = chart_update_check()
    assert not upd.get("enabled")
    assert not upd.get("feedUrl")


def test_security_md_publishes_the_same_keys_in_the_same_order():
    rows = security_rows()
    assert [r[0] for r in rows] == ["current", "next"]
    assert [r[1] for r in rows] == chart_update_check()["publicKeys"]
    for _, key, fp in rows:
        assert fp == fingerprint(key)


def test_a_feed_signed_by_an_unpinned_key_does_not_verify():
    body = b'{"schema": 1, "releases": []}'
    other = Ed25519PrivateKey.generate()
    sig = base64.b64encode(other.sign(body))
    assert feedmod.verify(body, sig, chart_update_check()["publicKeys"]) is False
