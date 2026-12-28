# SPDX-License-Identifier: Apache-2.0
"""Unit tests for tools/images_lock.py: the lock written from a saved pod list, and the diff against images.txt.

The tool runs as a child process, so no module attribute, environment variable or sys.path is replaced here.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "..", "tools", "images_lock.py")

HEX_A = "a" * 64
HEX_B = "b" * 64
RUNNING = {"running": {"startedAt": "2026-12-01T00:00:00Z"}}
EXITED_OK = {"terminated": {"exitCode": 0, "reason": "Completed"}}
EXITED_FAILED = {"terminated": {"exitCode": 1, "reason": "Error"}}


def image_id(repo, hex_digest):
    return f"docker-pullable://{repo}@sha256:{hex_digest}"


def status(name, image, image_id_value, state):
    return {"name": name, "image": image, "imageID": image_id_value, "state": state}


def pod(namespace, name, containers, init=()):
    # containers and init are (name, image, imageID, state) tuples, as a saved kubectl pod list carries them.
    return {
        "metadata": {"namespace": namespace, "name": name},
        "spec": {
            "containers": [{"name": c[0], "image": c[1]} for c in containers],
            "initContainers": [{"name": c[0], "image": c[1]} for c in init],
        },
        "status": {
            "containerStatuses": [status(*c) for c in containers],
            "initContainerStatuses": [status(*c) for c in init],
        },
    }


# A pod with one running container and one init container that exited 0.
MATCH_POD = pod(
    "tockmox",
    "web-0",
    [("web", "nginx:1.2", image_id("nginx", HEX_A), RUNNING)],
    init=[("prep", "alpine/k8s:1.37.4", image_id("alpine/k8s", HEX_B), EXITED_OK)],
)
# A pod whose only container is running; used to leave the alpine line out of the lock.
NGINX_ONLY_POD = pod("tockmox", "web-0", [("web", "nginx:1.2", image_id("nginx", HEX_A), RUNNING)])
# An init container that exited non-zero is not running, so it is not in the lock.
FAILED_INIT_POD = pod(
    "tockmox",
    "db-0",
    [("db", "postgres:16", image_id("postgres", HEX_B), RUNNING)],
    init=[("wait", "busybox:1.36", "", EXITED_FAILED)],
)

LOCK_TEXT = f"alpine/k8s:1.37.4@sha256:{HEX_B}\nnginx:1.2@sha256:{HEX_A}\npostgres:16@sha256:{HEX_B}\n"


class ImagesLockTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="images-lock-test-")
        self.addCleanup(shutil.rmtree, self.dir)

    def path(self, name):
        return os.path.join(self.dir, name)

    def write_text(self, name, text):
        with open(self.path(name), "w") as f:
            f.write(text)
        return self.path(name)

    def tool(self, *args):
        return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True)

    def write_lock(self, pods):
        pods_file = self.write_text("pods.json", json.dumps({"items": pods}))
        out = self.path("images.lock")
        return self.tool("write", "--pods", pods_file, "--out", out), out

    def diff(self, list_text, lock_path):
        list_file = self.write_text("images.txt", list_text)
        return self.tool("diff", "--list", list_file, "--lock", lock_path)

    def test_a_lock_that_matches_the_list_passes(self):
        r, lock = self.write_lock([MATCH_POD, FAILED_INIT_POD])
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(lock) as f:
            self.assertEqual(f.read(), LOCK_TEXT)
        list_text = f"# Container images.\n\nnginx:1.2@sha256:{HEX_A}\nalpine/k8s:1.37.4@sha256:{HEX_B}\npostgres:16@sha256:{HEX_B}\n"
        d = self.diff(list_text, lock)
        self.assertEqual(d.returncode, 0, d.stdout + d.stderr)
        self.assertEqual(d.stdout, "")

    def test_a_lock_entry_missing_from_the_list_fails(self):
        r, lock = self.write_lock([MATCH_POD])
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.diff(f"nginx:1.2@sha256:{HEX_A}\n", lock)
        self.assertEqual(d.returncode, 1)
        self.assertIn("only in lock: alpine/k8s:1.37.4", d.stdout)

    def test_a_list_entry_missing_from_the_lock_fails(self):
        r, lock = self.write_lock([NGINX_ONLY_POD])
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.diff(f"nginx:1.2@sha256:{HEX_A}\nalpine/k8s:1.37.4@sha256:{HEX_B}\n", lock)
        self.assertEqual(d.returncode, 1)
        self.assertIn("only in list: alpine/k8s:1.37.4", d.stdout)

    def test_a_missing_imageid_names_the_container_and_writes_nothing(self):
        bad = pod("tockmox", "web-1", [("web", "nginx:1.2", "docker-pullable://nginx", RUNNING)])
        r, lock = self.write_lock([MATCH_POD, bad])
        self.assertEqual(r.returncode, 1)
        for word in ("tockmox", "web-1", "web"):
            self.assertIn(word, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(lock))

    def test_short_and_full_names_match(self):
        r, lock = self.write_lock([MATCH_POD])
        self.assertEqual(r.returncode, 0, r.stderr)
        full_list = f"docker.io/library/nginx:1.2@sha256:{HEX_A}\ndocker.io/alpine/k8s:1.37.4@sha256:{HEX_B}\n"
        d = self.diff(full_list, lock)
        self.assertEqual(d.returncode, 0, d.stdout + d.stderr)
        # The same names the other way round: a full-name lock against the short-name list.
        full_lock = self.write_text(
            "full.lock",
            f"docker.io/library/nginx:1.2@sha256:{HEX_A}\ndocker.io/alpine/k8s:1.37.4@sha256:{HEX_B}\n",
        )
        d = self.diff(f"nginx:1.2@sha256:{HEX_A}\nalpine/k8s:1.37.4@sha256:{HEX_B}\n", full_lock)
        self.assertEqual(d.returncode, 0, d.stdout + d.stderr)

    def test_a_running_sidecar_is_in_the_lock(self):
        # A sidecar is an init container with restartPolicy Always. It is still running while the pod runs.
        sidecar = pod(
            "tockmox",
            "web-2",
            [("web", "nginx:1.2", image_id("nginx", HEX_A), RUNNING)],
            init=[("proxy", "envoy:1.30", image_id("envoy", HEX_B), RUNNING)],
        )
        sidecar["spec"]["initContainers"][0]["restartPolicy"] = "Always"
        r, lock = self.write_lock([sidecar])
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(lock) as f:
            self.assertEqual(f.read(), f"envoy:1.30@sha256:{HEX_B}\nnginx:1.2@sha256:{HEX_A}\n")

    def test_a_running_sidecar_without_a_digest_fails_and_names_it(self):
        bad = pod(
            "tockmox",
            "web-3",
            [("web", "nginx:1.2", image_id("nginx", HEX_A), RUNNING)],
            init=[("proxy", "envoy:1.30", "docker-pullable://envoy", RUNNING)],
        )
        bad["spec"]["initContainers"][0]["restartPolicy"] = "Always"
        r, lock = self.write_lock([bad])
        self.assertEqual(r.returncode, 1)
        for word in ("tockmox", "web-3", "proxy"):
            self.assertIn(word, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(lock))


if __name__ == "__main__":
    unittest.main()
