# SPDX-License-Identifier: Apache-2.0
"""The model gateway's database Cluster renders Postgres TCP keepalives.

Renders charts/tockmox-ai with helm template, as tests/litellm-metrics-port/render.sh
does, and reads the CNPG Cluster's spec.postgresql.parameters.

    python3 -m unittest tests/litellm-db-keepalives/test_litellm_db_keepalives.py
"""
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULTS = {
    "tcp_keepalives_idle": "300",
    "tcp_keepalives_interval": "30",
    "tcp_keepalives_count": "3",
}


def cluster(*args):
    out = subprocess.run(
        ["helm", "template", "t", "charts/tockmox-ai", "-f", "ci/values.yaml", *args],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    docs = [d for d in yaml.safe_load_all(out) if isinstance(d, dict)]
    found = [d for d in docs if d.get("kind") == "Cluster" and d["metadata"]["name"] == "tockmox-litellm-db"]
    assert len(found) == 1, "want one model gateway Cluster, got %d" % len(found)
    return found[0]


class LitellmDbKeepalives(unittest.TestCase):
    def test_default_render_has_keepalives(self):
        pg = cluster()["spec"].get("postgresql")
        self.assertIsNotNone(pg, "spec.postgresql is missing")
        self.assertEqual(pg["parameters"], DEFAULTS)

    def test_override_keeps_the_other_two(self):
        pg = cluster("--set", "modelGateway.database.postgresql.parameters.tcp_keepalives_idle=120")["spec"]["postgresql"]
        self.assertEqual(pg["parameters"], {**DEFAULTS, "tcp_keepalives_idle": "120"})

    def test_null_renders_no_block(self):
        spec = cluster("--set-json", "modelGateway.database.postgresql.parameters=null")["spec"]
        self.assertNotIn("postgresql", spec)

    def test_empty_map_renders_no_block(self):
        spec = cluster(
            "--set-json",
            'modelGateway.database.postgresql.parameters={"tcp_keepalives_idle":null,'
            '"tcp_keepalives_interval":null,"tcp_keepalives_count":null}',
        )["spec"]
        self.assertNotIn("postgresql", spec)


if __name__ == "__main__":
    unittest.main()
