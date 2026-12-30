# SPDX-License-Identifier: Apache-2.0
"""The LiteLLM migrations Job and the model gateway's database sit before the gateway.

Renders charts/tockmox-ai with helm template, as tests/litellm-db-keepalives/
does, and reads the sync-wave annotation on the migrations Job, the CNPG
Cluster, the barman ObjectStore it archives to and the gateway Deployment. The
Job is an Argo Sync hook; a wave below the gateway's (wave 0) is what keeps a
new gateway pod from starting before that sync's migrations are Complete.

    python3 -m unittest tests/upgrade/test_litellm_migration_wave.py
"""
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WAVE = "argocd.argoproj.io/sync-wave"


def render(*args):
    out = subprocess.run(
        ["helm", "template", "t", "charts/tockmox-ai", "-f", "ci/values.yaml",
         "--set", "modelGateway.database.backup.enabled=true", *args],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    return [d for d in yaml.safe_load_all(out) if isinstance(d, dict)]


def wave(obj):
    return int((obj["metadata"].get("annotations") or {}).get(WAVE, "0"))


def one(docs, kind, pred, what):
    found = [d for d in docs if d.get("kind") == kind and pred(d)]
    assert len(found) == 1, "want one %s %s, got %d" % (kind, what, len(found))
    return found[0]


class LitellmMigrationWave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = render()
        cls.job = one(cls.docs, "Job", lambda d: d["metadata"].get("labels", {}).get("app.kubernetes.io/component") == "migrations", "migrations Job")
        cls.cluster = one(cls.docs, "Cluster", lambda d: d["metadata"]["name"] == "tockmox-litellm-db", "model gateway Cluster")
        cls.store = one(cls.docs, "ObjectStore", lambda d: d["metadata"]["name"] == "tockmox-litellm-db-store", "backup ObjectStore")
        cls.gateway = one(cls.docs, "Deployment", lambda d: any(c.get("name") == "litellm" for c in d["spec"]["template"]["spec"]["containers"]), "gateway Deployment")

    def test_migrations_job_is_a_sync_hook_at_minus_one(self):
        self.assertEqual(self.job["metadata"]["annotations"]["argocd.argoproj.io/hook"], "Sync")
        self.assertEqual(wave(self.job), -1)

    def test_cluster_is_at_minus_one(self):
        self.assertEqual(wave(self.cluster), -1)

    def test_backup_store_is_at_minus_one(self):
        self.assertEqual(wave(self.store), -1)

    def test_gateway_deployment_is_after_the_job(self):
        self.assertLess(wave(self.job), wave(self.gateway))


if __name__ == "__main__":
    unittest.main()
