# SPDX-License-Identifier: Apache-2.0
"""A site's own app group sits above Documentation on Home; the sign-in error offers Try again.

Run from tockmox-ui/: python -m pytest tests
"""
import re
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import views  # noqa: E402
from tests.test_telemetry import client, refused  # noqa: E402


def test_an_unknown_app_group_comes_before_documentation():
    apps = [NS(icon="book", group=None, id="docs"), NS(icon="chat", group=None, id="chat"),
            NS(icon="git", group="Our tools", id="own"), NS(icon="disk", group=None, id="disk")]
    names = [g for g, _ in views.app_groups(apps)]
    assert names == ["Everyday", "Operate", "Our tools", "Documentation"]


def test_the_signin_error_offers_try_again_and_recovery_not_home(tmp_path):
    r = client(tmp_path, refused).get("/login")
    assert r.status_code == 503 and "Sign-in is unavailable" in r.text
    page = re.search(r'<section class="error-page">.*?</section>', r.text, re.S).group(0)
    assert re.search(r'<a href="/login">Try again</a>', page)
    assert '<a href="/recovery">' in page
    assert '<a href="/">' not in page
