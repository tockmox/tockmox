# SPDX-License-Identifier: Apache-2.0
"""Backup now, the capability core: a stub Kubernetes client, no cluster.
Run from tockmox-ui/: python -m pytest tests/test_backup_now.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import backup_now as bn  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "backup_now" / "clusters.json"


class StubKube:
    """Kube.call's shape. A POST for a Cluster named in `refuse` is refused; GET of a Backup answers from `phases`."""

    def __init__(self, refuse=(), phases=None):
        self.clusters = json.loads(FIXTURE.read_text())
        self.refuse, self.phases, self.calls = set(refuse), phases or {}, []

    def call(self, method, path, body=None, allow_404=False):
        self.calls.append((method, path, body))
        if method == "GET" and path.endswith("/clusters"):
            return self.clusters
        if method == "POST" and path.endswith("/backups"):
            if body["spec"]["cluster"]["name"] in self.refuse:
                raise RuntimeError("the Kubernetes API answered 403")
            return body
        if method == "GET" and "/backups/" in path:
            st = self.phases.get(path.rsplit("/", 1)[1])
            return None if st is None else {"status": st}
        raise AssertionError((method, path))


def test_list_groups_by_application_and_marks_unbacked():
    apps = bn.list_databases(StubKube()).applications
    assert list(apps) == ["(no application)", "forgejo", "litellm"]
    forgejo = {d.name: d for d in apps["forgejo"]}
    assert forgejo["forgejo-db"].selectable and not forgejo["scratch-db"].selectable
    assert not forgejo["scratch-db"].backed_up
    assert all(d.engine == "cnpg" for dbs in apps.values() for d in dbs)


def test_three_clusters_one_failing_returns_three_results_naming_the_failure():
    kube = StubKube(refuse={"broken-db"})
    sel = [("tockmox-ai", "litellm-db"), ("identity", "broken-db"), ("forge", "forgejo-db")]
    res = bn.start_backups(kube, sel, now=lambda: 0)
    assert [r.name for r in res] == ["litellm-db", "broken-db", "forgejo-db"]
    assert [r.ok for r in res] == [True, False, True]
    assert "403" in res[1].error and res[1].backup == ""
    assert all(r.engine == "cnpg" for r in res)
    posts = [c for c in kube.calls if c[0] == "POST"]
    assert len(posts) == 3                                  # create only, no other verb on a Backup
    spec = posts[0][2]["spec"]
    assert spec == {"cluster": {"name": "litellm-db"}, "method": "plugin",
                    "pluginConfiguration": {"name": "barman-cloud.cloudnative-pg.io"}}


def test_unbacked_and_unknown_clusters_are_refused_without_a_create():
    kube = StubKube()
    res = bn.start_backups(kube, [("forge", "scratch-db"), ("forge", "nope")], now=lambda: 0)
    assert [r.ok for r in res] == [False, False]
    assert "not backed up" in res[0].error and "no such Cluster" in res[1].error
    assert not [c for c in kube.calls if c[0] == "POST"]


def test_phases_through_completed_or_failed():
    kube = StubKube(phases={"a": {"phase": "completed"}, "b": {"phase": "failed", "error": "store down"},
                            "c": {"phase": "started"}, "d": {}})
    got = bn.backup_phases(kube, [("n", "a"), ("n", "b"), ("n", "c"), ("n", "d"), ("n", "gone")])
    assert [(p.phase, p.done) for p in got] == [("completed", True), ("failed", True), ("started", False),
                                                ("unknown", False), ("unknown", False)]
    assert got[1].error == "store down" and got[4].error == "no such Backup"
