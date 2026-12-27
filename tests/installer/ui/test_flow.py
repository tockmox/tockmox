# SPDX-License-Identifier: Apache-2.0
"""The whole page flow against the fake commands and the fake kubectl: what is found, what is written,
what is run and in which order, and what comes back after a restart."""
import json
import os
import unittest

import harness
from harness import ALERT, CTX, PASSPHRASE, SERVER_URL

import config
import detect
import kubeaccess
import server

ORDER = ["install-argocd", "site", "add-model", "write-node-sources", "bootstrap-secrets", "bootstrap-forge",
         "apply", "test-dns", "apply", "bootstrap-forge", "share-models"]
PEM = "-----BEGIN CERTIFICATE-----\nc3RhbmQtaW4=\n-----END CERTIFICATE-----\n"


class Flow(harness.Case):
    def setUp(self):
        self.kube_dir = harness.tempfile.TemporaryDirectory()
        self.addCleanup(self.kube_dir.cleanup)
        self.kube_file = os.path.join(self.kube_dir.name, "kube.json")
        self.cluster()
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ["PATH"] = os.path.join(harness.FAKE, "bin") + os.pathsep + os.environ["PATH"]
        os.environ["FAKE_KUBE"] = self.kube_file
        super().setUp()

    def start(self):
        super().start()
        self.app.pipeline.pause = 0.05

    def cluster(self, **kw):
        value = {"context": CTX, "server": SERVER_URL, "nodes": [["node-1", "192.0.2.31"]],
                 "certificate": PEM}
        value.update(kw)
        with open(self.kube_file, "w") as f:
            json.dump(value, f)

    def four(self, **kw):
        a = {"context": CTX, "domain": "int.example.com", "address_range": "192.0.2.200-192.0.2.209",
             "timezone": "Etc/UTC", "model_api_base": "http://192.0.2.20:11434/v1",
             "model_id": "qwen:7b", "model_name": "qwen:7b"}
        a.update(kw)
        status, _, data = self.req("POST", "/api/answers", {"answers": a, "secrets": {"passphrase": PASSPHRASE}})
        self.assertEqual(status, 200, data)

    def look(self):
        status, _, data = self.req("GET", "/api/look", token=False)
        self.assertEqual(status, 200, data)
        return data

    def press_install(self, **kw):
        body = {"context": CTX, "server": SERVER_URL}
        body.update(kw)
        status, _, data = self.req("POST", "/api/install", body)
        return status, data

    def wait_status(self, *wanted):
        end = harness.time.time() + 30
        while harness.time.time() < end:
            now = self.req("GET", "/api/state", token=False)[2]["install"]
            if now["status"] in wanted:
                return now
            harness.time.sleep(0.02)
        self.fail("never %s: %s" % (wanted, now))

    def names(self):
        return [c["argv"][0] if not c["argv"][0].startswith("-") else "site" for c in self.calls()]

    def finish_install(self):
        self.wait_status("you-admin")
        status, _, data = self.req("POST", "/api/continue")
        self.assertEqual(status, 200, data)
        self.wait_status("done")


class Looking(Flow):
    def test_what_is_found_and_written(self):
        self.login()
        self.assertIsNone(self.look()["review"])
        self.four()
        seen = self.look()
        self.assertFalse(seen["blocked"])
        self.assertEqual(seen["facts"]["suggested_range"], "192.0.2.200-192.0.2.209")
        self.assertEqual(seen["review"]["lan"], "192.0.2.0/24")
        self.assertEqual(seen["review"]["pods"], "10.42.0.0/16")
        self.assertEqual(seen["review"]["services"], "10.43.0.0/16")
        with open(os.path.join(self.work, config.NAME)) as f:
            text = f.read()
        for line in ("  internalDomain: int.example.com", "  range: 192.0.2.200-192.0.2.209",
                     "  forge: built-in", "  timezone: Etc/UTC", "  localStorageClass: local-path"):
            self.assertIn(line + "\n", text)
        self.assertNotIn(PASSPHRASE, text)
        self.assertNotIn("revision", text)

    def test_an_edited_file_is_kept(self):
        self.login()
        self.four()
        self.look()
        path = os.path.join(self.work, config.NAME)
        with open(path) as f:
            text = f.read().replace("Etc/UTC", "Europe/Paris")
        with open(path, "w") as f:
            f.write(text)
        review = self.look()["review"]
        self.assertTrue(review["edited"])
        self.assertEqual(review["timezone"], "Europe/Paris")
        with open(path) as f:
            self.assertEqual(f.read(), text)
        # The page looks again on every screen, and once more when Install is pressed.
        self.assertTrue(self.look()["review"]["edited"])
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        with open(path) as f:
            self.assertEqual(f.read(), text)

    def test_a_range_that_cannot_work(self):
        self.login()
        for bad in ("192.0.2.30-192.0.2.40", "198.51.100.1-198.51.100.9"):
            self.four(address_range=bad)
            self.assertTrue(self.look()["review"]["fault"], bad)
            self.assertEqual(self.press_install()[0], 409, bad)
        self.assertEqual(self.calls(), [])

    def test_no_cluster(self):
        self.login()
        self.cluster(down=True)
        self.assertTrue(self.look()["problem"])

    def test_a_cluster_that_has_tockmox_is_refused(self):
        self.login()
        self.cluster(argocd=["argocd/argocd-server"], apps=["tockmox-root"])
        self.four()
        self.assertTrue(self.look()["blocked"])
        self.assertEqual(self.press_install()[0], 409)
        self.assertEqual(self.calls(), [])

    def test_argo_cd_elsewhere_is_refused(self):
        self.login()
        self.cluster(argocd=["gitops/argocd-server"])
        self.assertTrue(self.look()["blocked"])


class Installing(Flow):
    def test_every_step_in_order(self):
        self.login()
        self.four()
        self.fake("ok", by={"test-dns": ["no-record", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        names = self.names()
        self.assertEqual([n for i, n in enumerate(names) if not i or n != names[i - 1]], ORDER)
        self.assertEqual(names.count("test-dns"), 2)
        self.assertEqual({i["state"] for i in self.app.pipeline.items()}, {"done"})
        secrets = [c for c in self.calls() if c["argv"][0] == "bootstrap-secrets"][0]
        made = secrets["files"]["--ntfy-password-file"]["content"].strip()
        self.assertGreaterEqual(len(made), 16)
        self.assertNotIn(PASSPHRASE, json.dumps([c["argv"] for c in self.calls()]))
        state = self.req("GET", "/api/state", token=False)[2]
        self.assertNotIn(made, json.dumps(state))
        self.assertEqual(state["alert"], "new")
        self.assertEqual(state["outputs"], {"kit": "backup/tockmox-recovery-kit.enc", "others": 0})
        status, _, data = self.req("POST", "/api/alert-password")
        self.assertEqual((status, data["password"]), (200, made))
        self.assertEqual(self.req("POST", "/api/alert-password")[0], 409)
        self.assertEqual(self.req("POST", "/api/finish")[0], 200)
        self.assertEqual(self.app.secrets.held(), {})

    def connects(self):
        return [c["argv"] for c in self.calls() if "--connect-sign-in" in c["argv"]]

    def test_the_git_server_is_connected_to_sign_in_after_everything_is_ready(self):
        self.login()
        self.four()
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("you-admin")
        self.assertEqual(self.connects(), [])
        self.finish_install()
        argv, = self.connects()
        self.assertEqual(argv, ["bootstrap-forge", "--site", os.path.join(self.app.work, "tockmox-site"),
                                "--context", CTX, "--yes-context", CTX, "--yes-server", SERVER_URL,
                                "--no-prompt", "--connect-sign-in"])
        calls = [c for c in self.calls() if "--connect-sign-in" in c["argv"]]
        self.assertEqual(calls[0]["files"], {})

    def test_a_site_without_sign_in_has_nothing_to_connect(self):
        self.login()
        self.four()
        self.fake("ok", identity=False)
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertEqual(self.connects(), [])
        self.assertNotIn("signin", [i["id"] for i in self.app.pipeline.items()])

    def test_sign_in_that_fails_stops_there_and_try_again_runs_it(self):
        self.login()
        self.four()
        # bootstrap-forge is called twice in a run: to publish, and to connect sign-in.
        self.fake("ok", by={"bootstrap-forge": ["ok", "fail", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("you-admin")
        self.req("POST", "/api/continue")
        self.assertEqual(self.wait_status("failed")["current"], "signin")
        self.assertNotIn("share-models", self.names())
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("done")
        self.assertEqual(len(self.connects()), 2)
        self.assertEqual(self.names().count("share-models"), 1)

    def test_no_model_means_nothing_to_share_and_the_install_still_ends(self):
        self.login()
        self.four(model_api_base=None, model_id=None, model_name=None)
        # What the real command says when chat has no model: "not yet", every time.
        self.fake("ok", by={"share-models": ["waiting"]})
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertNotIn("share-models", self.names())

    def test_no_model_no_model_step(self):
        self.login()
        self.four(model_api_base=None, model_id=None, model_name=None)
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertNotIn("add-model", self.names())

    def test_the_cluster_on_the_screen_is_the_cluster_installed(self):
        self.login()
        self.four()
        self.assertEqual(self.press_install(server="https://192.0.2.99:6443")[0], 409)
        self.cluster(server="https://192.0.2.99:6443")
        self.assertEqual(self.press_install()[0], 409)
        self.assertEqual(self.calls(), [])

    def test_a_controller_is_adopted_only_when_said(self):
        self.login()
        self.cluster(sealed=["kube-system/sealed-secrets-controller"])
        self.four()
        self.assertEqual(self.press_install()[0], 409)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.press_install(adopt="kube-system/sealed-secrets-controller")[0], 202)
        self.wait_status("you-admin")
        argv = [c["argv"] for c in self.calls() if c["argv"][0] == "bootstrap-secrets"][0]
        self.assertIn("--yes-adopt", argv)
        self.assertEqual(argv[argv.index("--mode") + 1], "reuse")

    def test_a_folder_with_a_site_in_it_is_not_written_over(self):
        self.login()
        self.four()
        with open(os.path.join(self.work, "tockmox-site", "mine.yaml"), "w") as f:
            f.write("mine\n")
        self.assertEqual(self.press_install()[0], 202)
        self.assertEqual(self.wait_status("failed")["current"], "settings")
        self.assertNotIn("site", self.names())

    def test_a_failure_stops_and_try_again_starts_there(self):
        self.login()
        self.four()
        self.fake("ok", by={"bootstrap-secrets": ["fail", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.assertEqual(self.wait_status("failed")["current"], "secrets")
        self.assertNotIn("bootstrap-forge", self.names())
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        names = self.names()
        self.assertEqual(names.count("site"), 1)
        self.assertEqual(names.count("bootstrap-secrets"), 2)

    def test_stop_while_waiting_for_the_record(self):
        self.login()
        self.four()
        self.fake("ok", by={"test-dns": ["no-record"]})
        self.assertEqual(self.press_install()[0], 202)
        self.assertIn("192.0.2.200", self.wait_status("you-dns")["next"])
        self.assertEqual(self.req("POST", "/api/finish")[0], 409)
        self.assertEqual(self.req("POST", "/api/stop")[0], 200)
        self.wait_status("stopped")

    def test_after_a_restart_the_passphrase_is_asked_again(self):
        self.login()
        self.four()
        self.fake("ok", by={"bootstrap-forge": ["fail", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("failed")
        self.stop_server()
        self.start()
        self.login()
        self.assertEqual(self.press_install()[0], 409)
        self.assertEqual(self.req("POST", "/api/answers", {"secrets": {"passphrase": PASSPHRASE}})[0], 200)
        os.makedirs(os.path.join(self.work, "tockmox-site", "secrets"), exist_ok=True)
        with open(os.path.join(self.work, "tockmox-site", "secrets", "a.sealed.yaml"), "w") as f:
            f.write("stand-in\n")
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        names = self.names()
        self.assertEqual(names.count("site"), 1)
        self.assertEqual(self.req("GET", "/api/state", token=False)[2]["alert"], "unknown")

    def test_the_certificate_and_never_a_key(self):
        self.login()
        self.four()
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("you-admin")
        status, hdrs, data = self.req("GET", "/api/certificate", token=False)
        self.assertEqual((status, data.decode()), (200, PEM))
        self.assertIn("tockmox-ca.crt", hdrs["Content-Disposition"])
        self.cluster(certificate=PEM + "-----BEGIN PRIVATE KEY-----\nx\n-----END PRIVATE KEY-----\n")
        self.assertEqual(self.req("GET", "/api/certificate", token=False)[0], 409)
        self.assertEqual(self.req("GET", "/api/certificate", cookie=False, token=False)[0], 401)

    def test_the_report(self):
        self.login()
        self.four()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertEqual(self.req("POST", "/api/report")[0], 200)
        with open(os.path.join(self.work, "install-report.txt")) as f:
            text = f.read()
        self.assertGreater(len(text.splitlines()), 5)
        self.assertNotIn(PASSPHRASE, text)


class Resuming(Flow):
    """The installer is closed and started again."""

    def restart(self):
        self.stop_server()
        self.start()
        self.login()
        self.assertEqual(self.req("POST", "/api/answers", {"secrets": {"passphrase": PASSPHRASE}})[0], 200)

    def publishes(self):
        return [c["argv"] for c in self.calls() if c["argv"][0] == "bootstrap-forge"]

    def kits(self):
        return sorted(n for n in os.listdir(os.path.join(self.work, "backup")) if "recovery-kit" in n)

    def installed_to_the_administrator(self):
        self.login()
        self.four()
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("you-admin")

    def outputs(self):
        return self.req("GET", "/api/state", token=False)[2]["outputs"]

    def test_publish_again_keeps_the_first_kit(self):
        self.installed_to_the_administrator()
        self.restart()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        again = self.publishes()[1]
        self.assertIn("--scratch-kit", again)
        scratch = again[again.index("--kit-out") + 1]
        self.assertEqual(os.path.dirname(os.path.dirname(scratch)), self.secrets_dir)
        self.assertFalse(os.path.exists(scratch))
        self.assertEqual(self.kits(), ["tockmox-recovery-kit.enc"])
        self.assertEqual(self.outputs(), {"kit": "backup/tockmox-recovery-kit.enc", "others": 0})

    def test_a_missing_kit_is_written_again(self):
        self.installed_to_the_administrator()
        os.remove(os.path.join(self.work, "backup", "tockmox-recovery-kit.enc"))
        self.restart()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertNotIn("--scratch-kit", self.publishes()[1])
        self.assertEqual(self.kits(), ["tockmox-recovery-kit.enc"])

    def test_a_new_forge_gets_a_new_kit_and_the_screen_names_it(self):
        self.installed_to_the_administrator()
        self.cluster(forge=False)
        self.restart()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertNotIn("--scratch-kit", self.publishes()[1])
        self.assertEqual(self.outputs(), {"kit": "backup/tockmox-recovery-kit-2.enc", "others": 1})

    def test_a_kit_proven_before_a_failure_is_the_one_kept(self):
        self.login()
        self.four()
        self.fake("ok", by={"bootstrap-forge": ["kit-then-fail", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("failed")
        self.restart()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertIn("--scratch-kit", self.publishes()[1])
        self.assertEqual(self.kits(), ["tockmox-recovery-kit.enc"])

    def test_a_kit_that_was_never_proven_is_not_trusted(self):
        self.login()
        self.four()
        self.fake("ok", by={"bootstrap-forge": ["no-kit", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("failed")
        self.restart()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertNotIn("--scratch-kit", self.publishes()[1])
        self.assertEqual(self.outputs(), {"kit": "backup/tockmox-recovery-kit-2.enc", "others": 1})

    def test_the_single_step_route_keeps_it_too(self):
        self.installed_to_the_administrator()
        self.assertEqual(self.req("POST", "/api/stop")[0], 200)
        self.wait_status("stopped")
        self.assertEqual(self.run_step("publish")[0], 202)
        self.assertIn("--scratch-kit", self.publishes()[1])

    def test_closed_during_the_first_step(self):
        self.login()
        self.four()
        self.fake("hang")
        self.assertEqual(self.press_install()[0], 202)
        self.wait_file("kid.pid")
        self.fake("ok")
        self.restart()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()

    def test_closed_after_the_site_was_started(self):
        self.login()
        self.four()
        self.fake("ok", by={"site": ["hang", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_file("kid.pid")
        with open(os.path.join(self.work, "tockmox-site", "half.yaml"), "w") as f:
            f.write("half\n")
        self.restart()
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        sites = [c["argv"] for c in self.calls() if c["argv"][0] == "--config"]
        self.assertIn("--force", sites[-1])

    def test_stopped_at_sign_in_then_closed_comes_back_to_finish_it(self):
        self.login()
        self.four()
        self.fake("ok", by={"bootstrap-forge": ["ok", "hang"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("you-admin")
        self.req("POST", "/api/continue")
        self.wait_file("kid.pid")
        self.assertEqual(self.req("POST", "/api/stop")[0], 200)
        self.assertEqual(self.wait_status("stopped")["current"], "signin")
        self.fake("ok")
        self.restart()
        self.assertFalse(self.req("GET", "/api/state", token=False)[2]["complete"])
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertEqual(self.results_of("signin"), "ok")
        self.assertTrue(self.req("GET", "/api/state", token=False)[2]["complete"])

    def results_of(self, step):
        return self.req("GET", "/api/state", token=False)[2]["results"][step]["state"]

    def test_closed_after_everything_was_ready(self):
        self.installed_to_the_administrator()
        self.req("POST", "/api/continue")
        self.wait_status("done")
        self.stop_server()
        self.start()
        self.login()
        state = self.req("GET", "/api/state", token=False)[2]
        self.assertEqual(state["results"]["ready"]["state"], "ok")
        self.assertTrue(state["complete"])
        self.assertIsNone(state["alert"])
        self.assertEqual(state["outputs"]["kit"], "backup/tockmox-recovery-kit.enc")


class Refusals(Flow):
    def test_a_link_is_not_written_through(self):
        self.login()
        self.four()
        target = os.path.join(self.tmp, "elsewhere")
        os.symlink(target, os.path.join(self.work, config.NAME))
        self.assertEqual(self.req("GET", "/api/look", token=False)[0], 409)
        self.assertFalse(os.path.exists(target))

    def test_a_value_from_the_cluster_that_could_break_the_file(self):
        with self.assertRaises(server.Refused):
            config.render({"domain": "int.example.com", "address_range": "x"},
                          {"lan": "a", "pod_range": "b", "service_range": "c", "local_class": "d\nforge: x"})

    def test_looking_needs_the_cookie(self):
        self.assertEqual(self.req("GET", "/api/look", cookie=False, token=False)[0], 401)

    def test_install_needs_the_passphrase(self):
        self.login()
        status, _, data = self.req("POST", "/api/answers", {"answers": {
            "context": CTX, "domain": "int.example.com", "address_range": "192.0.2.200-192.0.2.209"}})
        self.assertEqual(status, 200, data)
        self.assertEqual(self.press_install()[0], 409)
        self.assertEqual(self.calls(), [])

    def test_nothing_changes_under_a_running_install(self):
        self.login()
        self.four()
        self.fake("ok", by={"test-dns": ["no-record"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("you-dns")
        self.assertEqual(self.req("POST", "/api/answers", {"answers": {"domain": "other.example.com"}})[0], 409)
        self.assertEqual(self.press_install()[0], 409)
        self.assertEqual(self.req("POST", "/api/finish")[0], 409)
        self.assertIn("passphrase", self.app.secrets.held())

    def test_no_answer_changes_while_a_step_is_under_way(self):
        self.login()
        self.four()
        self.fake("ok", by={"bootstrap-secrets": ["hang"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_file("kid.pid")
        status, _, data = self.req("POST", "/api/answers", {"answers": {"domain": "other.example.com"}})
        self.assertEqual(status, 409, data)
        self.assertEqual(self.req("POST", "/api/stop")[0], 200)
        self.wait_status("stopped")

    def test_settings_cannot_change_once_they_are_in_the_git_server(self):
        self.login()
        self.four()
        self.fake("ok", by={"test-dns": ["fail"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("failed")
        status, _, data = self.req("POST", "/api/answers", {"answers": {"domain": "other.example.com"}})
        self.assertEqual(status, 409, data)
        self.assertIn("already in the Git server", data["error"])
        with open(os.path.join(self.work, config.NAME)) as f:
            text = f.read()
        with open(os.path.join(self.work, config.NAME), "w") as f:
            f.write(text.replace("int.example.com", "by-hand.example.com"))
        self.assertEqual(self.press_install()[0], 409)

    def test_a_changed_answer_before_that_makes_the_settings_again(self):
        self.login()
        self.four()
        self.fake("ok", by={"bootstrap-secrets": ["fail", "ok"]})
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("failed")
        self.four(domain="other.example.com")
        self.assertEqual(self.look()["review"]["domain"], "other.example.com")
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertEqual(self.names().count("site"), 2)


class Forced(Flow):
    def test_a_second_stop_after_30_seconds_kills(self):
        self.login()
        self.app.runner.clock = self.clock
        self.answers()
        self.fake("hang")
        self.assertEqual(self.run_step("argocd", wait=False)[0], 202)
        self.wait_file("kid.pid")
        sent = []
        self.app.runner._signal = sent.append
        self.req("POST", "/api/stop")
        self.clock.t += 29
        self.req("POST", "/api/stop")
        self.clock.t += 2
        self.req("POST", "/api/stop")
        del self.app.runner._signal
        self.assertEqual([int(n) for n in sent], [2, 2, 9])
        self.app.runner._signal(9)
        self.wait_idle()


class Files(Flow):
    def test_the_page_and_its_parts(self):
        status, hdrs, data = self.req("GET", "/", cookie=False, token=False)
        self.assertEqual(status, 200)
        self.assertEqual(hdrs["Content-Security-Policy"], server.CSP)
        page = data.decode()
        self.assertNotIn(" style=", page)
        for found in harness.re.findall(r'(?:src|href)="(/static/[^"]+)"', page):
            self.assertEqual(self.req("GET", found, cookie=False, token=False)[0], 200, found)
        for bad in ("/static/../server.py", "/server.py", "/static/index.html", "/static/%2e%2e/guard.py"):
            self.assertEqual(self.req("GET", bad)[0], 404, bad)


class Access(unittest.TestCase):
    def prepare(self, server_url, kit_host, user=None):
        folder = harness.tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        config_ = {"current-context": CTX, "contexts": [{"name": CTX, "context": {"cluster": "c", "user": "u"}}],
                   "clusters": [{"name": "c", "cluster": {"server": server_url}}],
                   "users": [{"name": "u", "user": user or {"token": "stand-in"}}]}

        class Done:
            returncode, stdout = 0, json.dumps(config_)

        return kubeaccess.prepare(self.folder, kit_host, run=lambda *a, **k: Done())

    def test_login_helpers_are_refused(self):
        for user in ({"exec": {"command": "tool"}}, {"auth-provider": {"name": "x"}}):
            self.assertEqual(self.prepare(SERVER_URL, "h", user).problem, "login-helper")

    def test_loopback_outside_the_kit_is_left_alone(self):
        got = self.prepare("https://127.0.0.1:6443", None)
        self.assertEqual((got.problem, got.env), (None, {}))

    def test_loopback_in_the_kit_is_copied_and_checked_by_the_same_name(self):
        got = self.prepare("https://127.0.0.1:6443", "host.docker.internal")
        path = got.env["KUBECONFIG"]
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(os.path.dirname(path), self.folder)
        with open(path) as f:
            cluster = json.load(f)["clusters"][0]["cluster"]
        self.assertEqual(cluster, {"server": "https://host.docker.internal:6443", "tls-server-name": "127.0.0.1"})

    def test_loopback_with_no_way_to_this_computer(self):
        self.assertEqual(self.prepare("https://localhost:6443", "").problem, "loopback")


class Ranges(unittest.TestCase):
    def test_faults(self):
        facts = {"lan": "192.0.2.0/24", "nodes": [{"ip": "192.0.2.31"}]}
        self.assertIsNone(detect.range_fault("192.0.2.200-192.0.2.209", facts))
        for bad in ("192.0.2.200", "192.0.2.209-192.0.2.200", "x-y", "192.0.3.1-192.0.3.2", "192.0.2.31-192.0.2.31"):
            self.assertTrue(detect.range_fault(bad, facts), bad)


if __name__ == "__main__":
    unittest.main()
