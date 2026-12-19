# SPDX-License-Identifier: Apache-2.0
"""Backup now, the capability core. Internal: nothing calls it yet.

  list_databases   every CNPG Cluster the client can see, grouped by the application label; a Cluster with no
                   barman-cloud plugin has no backup target, so it is listed as not backed up and is not selectable
  start_backups    one Backup per selected Cluster in one call, one result per Cluster, each failure named
  backup_phases    the phase of each Backup, through completed or failed

The Backup spec is the one charts/tockmox-ai/templates/upgrade-backup.yaml creates (method plugin, the
barman-cloud plugin) and its phases are that file's: `completed` and `failed` end a Backup. This module only
creates: RBAC cannot scope a create by name, so the guardrail is the caller, who names the Clusters.

The client is anything with Kube.call(method, path, body=None, allow_404=False) from actions_service.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

ENGINE = "cnpg"
PLUGIN = "barman-cloud.cloudnative-pg.io"
APP_LABEL = "app.kubernetes.io/part-of"
NO_APP = "(no application)"
TERMINAL = ("completed", "failed")
_API = "/apis/postgresql.cnpg.io/v1"


@dataclass(frozen=True)
class Database:
    name: str
    namespace: str
    application: str
    backed_up: bool            # False: no backup target, shown as "not backed up"
    engine: str = ENGINE

    @property
    def selectable(self) -> bool:
        return self.backed_up


@dataclass(frozen=True)
class BackupResult:
    """One Cluster's outcome. ok False names the reason; backup is the Backup object's name when one was made."""
    name: str
    namespace: str
    ok: bool
    backup: str = ""
    error: str = ""
    engine: str = ENGINE


@dataclass(frozen=True)
class BackupPhase:
    backup: str
    namespace: str
    phase: str                 # the Backup's own phase, or "unknown" before CNPG has set one
    done: bool                 # completed or failed
    error: str = ""
    engine: str = ENGINE


@dataclass
class Listing:
    applications: dict[str, list[Database]] = field(default_factory=dict)


def _has_target(cluster: dict) -> bool:
    plugins = (cluster.get("spec") or {}).get("plugins") or []
    return any(isinstance(p, dict) and p.get("name") == PLUGIN for p in plugins)


def list_databases(client) -> Listing:
    """Every Cluster the client can see, grouped by application, each group sorted by namespace and name."""
    items = (client.call("GET", f"{_API}/clusters") or {}).get("items") or []
    out = Listing()
    for c in items:
        meta = c.get("metadata") or {}
        app = (meta.get("labels") or {}).get(APP_LABEL) or NO_APP
        out.applications.setdefault(app, []).append(
            Database(meta.get("name", ""), meta.get("namespace", ""), app, _has_target(c)))
    for dbs in out.applications.values():
        dbs.sort(key=lambda d: (d.namespace, d.name))
    out.applications = dict(sorted(out.applications.items()))
    return out


def _backup_name(cluster: str, stamp: str) -> str:
    return f"{cluster[:40].rstrip('.-')}-now-{stamp}"


def start_backups(client, selection, now=time.time) -> list[BackupResult]:
    """Create one Backup for each (namespace, cluster) in selection, one result per entry in the same order.

    A Cluster that is not listed, has no backup target, or whose create the API refuses is a failed result that
    says why; the others still go ahead. Create only: nothing is updated or deleted."""
    known = {(d.namespace, d.name): d for dbs in list_databases(client).applications.values() for d in dbs}
    stamp = time.strftime("%Y%m%d%H%M%S", time.gmtime(now()))
    results = []
    for ns, name in selection:
        db = known.get((ns, name))
        if db is None:
            results.append(BackupResult(name, ns, False, error="no such Cluster that this service can see"))
            continue
        if not db.selectable:
            results.append(BackupResult(name, ns, False, error="not backed up: the Cluster has no backup target"))
            continue
        bname = _backup_name(name, stamp)
        body = {"apiVersion": "postgresql.cnpg.io/v1", "kind": "Backup",
                "metadata": {"name": bname, "namespace": ns,
                             "labels": {"tockmox.com/backup-now": "true"}},
                "spec": {"cluster": {"name": name}, "method": "plugin",
                         "pluginConfiguration": {"name": PLUGIN}}}
        try:
            client.call("POST", f"{_API}/namespaces/{ns}/backups", body)
        except Exception as e:  # noqa: BLE001  one failure must not stop the rest
            results.append(BackupResult(name, ns, False, error=f"the Backup was refused: {e}"))
            continue
        results.append(BackupResult(name, ns, True, backup=bname))
    return results


def backup_phases(client, backups) -> list[BackupPhase]:
    """The phase of each (namespace, backup name), in order. Poll until every `done` is True."""
    out = []
    for ns, bname in backups:
        try:
            b = client.call("GET", f"{_API}/namespaces/{ns}/backups/{bname}", allow_404=True)
        except Exception as e:  # noqa: BLE001
            out.append(BackupPhase(bname, ns, "unknown", False, error=str(e)))
            continue
        if b is None:
            out.append(BackupPhase(bname, ns, "unknown", False, error="no such Backup"))
            continue
        st = b.get("status") or {}
        phase = st.get("phase") or "unknown"
        out.append(BackupPhase(bname, ns, phase, phase in TERMINAL, error=st.get("error", "") or ""))
    return out
