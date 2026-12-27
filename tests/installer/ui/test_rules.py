# SPDX-License-Identifier: Apache-2.0
"""The five safety rules of the page server."""
import glob
import json
import os
import unittest

from harness import ALERT, CTX, PASSPHRASE, SERVER_URL, Case

SECRETS = (PASSPHRASE, ALERT)
ORDER = ["check", "argocd", "site", "model", "nodes", "secrets", "publish", "apply", "dns", "ready",
         "share-models", "test-alert"]


def every_value(events):
    """The text of the events as they read, not as Python would quote it."""
    return "\n".join(str(v) for e in events for v in e.values())


class Logged(Case):
    def setUp(self):
        super().setUp()
        self.login()


class Rule1(Logged):
    """Only the listed steps, fixed options, every value checked before use."""

    def test_only_listed_steps(self):
        self.answers()
        for step in ("shell", "bootstrap-secrets", "..", "check/../apply", "CHECK", "check%20", ""):
            self.assertEqual(self.run_step(step)[0], 404, step)
        self.assertEqual(self.calls(), [])

    def test_bad_values_are_refused_and_nothing_is_kept(self):
        bad = {
            "context": ["-x", "--kubeconfig=/x", "a b", "a;id", "$(id)", "a\n", "", "x" * 300, 5, ["a"]],
            "sealing_mode": ["recover", "--mode", "New", ""],
            "model_name": ["--replace", "a b", "a\nb", "a`id`"],
            "model_id": ["-m", "a'b", "a\n"],
            "model_api_base": ["http://example.com/v1", "http://user:pw@192.0.2.1/v1", "ftp://192.0.2.1",
                               "http://127.0.0.1:1/v1", "http://192.0.2.999/v1", "http://169.254.169.254/v1",
                               "http://192.0.2.1/v1?key=1", "http://192.0.2.1/v1 --replace"],
        }
        for key, values in bad.items():
            for value in values:
                status, _, data = self.req("POST", "/api/answers",
                                           {"answers": {"context": "good", key: value}})
                self.assertEqual(status, 400, (key, value))
        self.assertEqual(self.req("GET", "/api/state")[2]["answers"], {})

    def test_no_free_text_becomes_an_option(self):
        for body in ({"answers": {"--force": "1"}}, {"answers": {"args": ["--dry-run"]}},
                     {"secrets": {"--x": "12345678"}}, {"extra": {}}, {"answers": []}):
            self.assertEqual(self.req("POST", "/api/answers", body)[0], 400, body)
        self.answers()
        for extra in ({"args": ["--force"]}, {"options": "--force"}, {"--force": True}):
            body = dict({"context": CTX, "server": SERVER_URL}, **extra)
            self.assertEqual(self.run_step("apply", body)[0], 400, extra)
        self.assertEqual(self.calls(), [])

    def test_every_step_is_a_fixed_argument_list(self):
        self.answers()
        for step in ORDER:
            status, data = self.run_step(step)
            self.assertEqual(status, 202, (step, data))
        site = os.path.join(self.work, "tockmox-site")
        yes = ["--context", CTX, "--yes-context", CTX, "--yes-server", SERVER_URL, "--no-prompt"]
        got = [c["argv"] for c in self.calls()]
        for argv in got:
            for i, a in enumerate(argv):
                if a.endswith("-file"):
                    argv[i + 1] = "FILE"
        backup = os.path.join(self.work, "backup")
        key = os.path.join(backup, "sealed-secrets-key.enc")
        self.assertEqual(got, [
            ["kit-check"],
            ["install-argocd"] + yes + ["--json"],
            ["--config", os.path.join(self.work, "tockmox.yaml"), "--context", CTX],
            ["add-model", "--site", site, "--name", "local", "--model", "qwen:7b",
             "--api-base", "http://192.0.2.20:11434/v1"] + yes + ["--json"],
            ["write-node-sources", "--site", site] + yes + ["--json"],
            ["bootstrap-secrets", "--mode", "new", "--site", site] + yes
            + ["--backup-out", key, "--passphrase-file", "FILE", "--ntfy-password-file", "FILE"],
            ["bootstrap-forge", "--site", site] + yes
            + ["--kit-out", os.path.join(backup, "tockmox-recovery-kit.enc"),
               "--passphrase-file", "FILE"]
            + ["--sealing-key-backup", key],
            ["apply", "--site", site, "--until", "platform"] + yes + ["--json"],
            ["test-dns", "--site", site] + yes + ["--json"],
            ["apply", "--site", site, "--until", "ready"] + yes + ["--json"],
            ["share-models"] + yes + ["--json"],
            ["test-alert"] + yes + ["--json"],
        ])

    def test_steps_that_lack_an_answer_do_not_run(self):
        self.assertEqual(self.run_step("apply")[0], 409)
        self.answers(secrets=False)
        self.assertEqual(self.run_step("secrets")[0], 409)
        self.req("POST", "/api/answers", {"answers": {"model_id": None}})
        self.assertEqual(self.run_step("model")[0], 409)
        self.assertEqual(self.calls(), [])


class Rule2(Logged):
    """--yes-context and --yes-server are what the person confirmed, never filled in."""
    WRITES = ["argocd", "model", "nodes", "secrets", "publish", "apply", "dns", "ready", "share-models", "test-alert"]

    def test_no_confirmation_no_run(self):
        self.answers()
        # A confirmation sent once is not remembered.
        self.assertEqual(self.run_step("apply")[0], 202)
        os.remove(os.path.join(self.work, "calls.jsonl"))
        for step in self.WRITES:
            for body in ({}, {"context": CTX}, {"server": SERVER_URL}, {"context": "", "server": ""}):
                self.assertIn(self.run_step(step, body)[0], (400, 409), (step, body))
        self.assertEqual(self.calls(), [])

    def test_the_confirmed_context_is_the_answered_one(self):
        self.answers()
        self.assertEqual(self.run_step("apply", {"context": "other", "server": SERVER_URL})[0], 409)
        self.assertEqual(self.calls(), [])

    def test_exactly_what_was_confirmed_is_passed(self):
        self.answers()
        self.run_step("apply", {"context": CTX, "server": "https://k8s.example.test:6443"})
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[argv.index("--yes-server") + 1], "https://k8s.example.test:6443")

    def test_a_server_address_is_checked(self):
        self.answers()
        for bad in ("--force", "https://a b", "https://u:p@192.0.2.1", "file:///x", "https://x\n", 1):
            self.assertEqual(self.run_step("apply", {"context": CTX, "server": bad})[0], 400, bad)
        self.assertEqual(self.calls(), [])

    def test_adopting_a_controller_is_confirmed_too(self):
        self.answers(sealing_mode="reuse")
        self.assertEqual(self.run_step("secrets")[0], 409)
        body = {"context": CTX, "server": SERVER_URL, "adopt": "--force"}
        self.assertEqual(self.run_step("secrets", body)[0], 400)
        body["adopt"] = "kube-system/sealed-secrets-controller"
        self.assertEqual(self.run_step("secrets", body)[0], 202)
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[argv.index("--yes-adopt") + 1], "kube-system/sealed-secrets-controller")


class Rule3(Logged):
    """Secrets go in 0600 files that are removed; never on a command line, in notes or the stream."""

    def test_files_are_private_and_hold_the_value(self):
        self.answers()
        self.run_step("secrets")
        files = self.calls()[0]["files"]
        self.assertEqual(files["--passphrase-file"]["content"], PASSPHRASE + "\n")
        self.assertEqual(files["--ntfy-password-file"]["content"], ALERT + "\n")
        for f in files.values():
            self.assertEqual(f["mode"], 0o600)
            self.assertTrue(f["path"].startswith(self.secrets_dir + os.sep))
            self.assertFalse(os.path.exists(f["path"]))
        self.assertEqual(os.listdir(self.secrets_dir), [])

    def test_nothing_secret_on_the_command_line_or_in_the_environment(self):
        self.answers()
        for step in ORDER:
            self.run_step(step)
        for call in self.calls():
            for secret in SECRETS:
                self.assertNotIn(secret, "\0".join(call["argv"]))
                self.assertNotIn(secret, "\0".join(call["environ"].values()))

    def test_files_are_removed_after_a_failure(self):
        self.answers()
        self.fake("fail")
        self.run_step("secrets")
        self.assertEqual(os.listdir(self.secrets_dir), [])

    def test_files_are_removed_when_the_command_cannot_start(self):
        self.answers()
        self.app.runner.shell = "/nonexistent/bash"
        self.run_step("secrets")
        self.assertEqual(os.listdir(self.secrets_dir), [])
        self.assertEqual(self.stream()[-1]["state"], "failed")

    def test_a_secret_inside_a_setting_is_not_passed_on(self):
        self.answers()
        for body in ({"answers": {"model_name": ALERT}},
                     {"answers": {"context": "x" + ALERT}},
                     {"answers": {"model_name": "Plainword99-and-more"}, "secrets": {"passphrase": "Plainword99-and-more"}}):
            status, _, data = self.req("POST", "/api/answers", body)
            self.assertEqual(status, 400, body)
            self.assertNotIn(ALERT, str(data))
        self.assertEqual(self.run_step("apply", {"context": CTX, "server": "https://" + ALERT})[0], 400)
        self.assertEqual(self.calls(), [])

    def test_an_argument_that_holds_a_secret_stops_the_run(self):
        # Here the value is part of a path the server builds itself.
        self.answers()
        self.req("POST", "/api/answers", {"secrets": {"passphrase": "work/tockmox-site"}})
        self.assertEqual(self.run_step("nodes")[0], 400)
        self.assertEqual(self.calls(), [])

    def test_bad_secrets_are_refused_without_being_repeated(self):
        for bad in ("short", "has\nnewline-in-it", "tab\tin-the-middle", "x" * 2000, 12345678):
            status, _, data = self.req("POST", "/api/answers", {"secrets": {"passphrase": bad}})
            self.assertEqual(status, 400, bad)
            self.assertNotIn(str(bad), str(data))

    def test_secrets_are_never_read_back_or_written_down(self):
        self.answers()
        self.fake("leak")
        self.run_step("secrets")
        state = self.req("GET", "/api/state")[2]
        self.assertEqual(sorted(state["have_secrets"]), ["ntfy_password", "passphrase"])
        notes = glob.glob(os.path.join(self.work, ".tockmox-ui", "*"))
        self.assertEqual(sorted(os.path.basename(n) for n in notes), ["events.jsonl", "state.json"])
        seen = [json.dumps(state), "\n".join(self.printed)]
        for path in notes:
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600, path)
            with open(path) as f:
                seen.append(f.read())
        for text in seen:
            self.check_clean(text)

    def check_clean(self, text):
        for secret in SECRETS:
            for form in (secret, json.dumps(secret)[1:-1], json.dumps(json.dumps(secret)[1:-1])[1:-1]):
                self.assertNotIn(form, text)


class Rule4(Logged):
    """Any secret value the server holds is replaced in every output line."""

    def test_stream_is_clean(self):
        self.answers()
        self.fake("leak")
        self.run_step("secrets")
        events = self.stream()
        text = "\n".join(e["message"] for e in events)
        for want in ("plain ***", "err ***", 'quoted "***"', "split ***", "no newline at the end ***", "tail ***"):
            self.assertIn(want, text)
        for secret in SECRETS:
            for e in events:
                for value in e.values():
                    self.assertNotIn(secret, str(value))
            self.assertNotIn(secret.encode(), self.raw_stream)

    def test_stream_from_a_json_command_is_clean(self):
        # apply is given no secret, but one the server holds can still come out.
        self.answers()
        self.fake("leak", also=list(SECRETS))
        self.run_step("apply")
        text = every_value(self.stream())
        self.assertIn("also ***", text)
        for secret in SECRETS:
            self.assertNotIn(secret, text)
            self.assertNotIn(secret.encode(), self.raw_stream)

    def test_fields_of_a_json_line(self):
        self.answers()
        # a command whose JSON lines carry the secret
        self.req("POST", "/api/answers", {"secrets": {"passphrase": "Json-secret-value-55"}})
        self.fake("leak")
        self.run_step("secrets")
        self.assertNotIn("Json-secret-value-55", str(self.stream()))

    def test_a_very_long_line_cannot_cut_a_secret_in_two(self):
        self.answers()
        self.fake("straddle", value=ALERT)
        self.run_step("apply")
        text = every_value(self.stream())
        self.assertIn("a very long line was left out", text)
        self.assertIn("after it", text)
        self.assertNotIn(ALERT[:4], text)
        self.assertNotIn(ALERT[-4:], text)

    def test_an_earlier_passphrase_stays_hidden(self):
        self.answers()
        self.req("POST", "/api/answers", {"secrets": {"passphrase": "Second-passphrase-41"}})
        self.fake("leak", also=[PASSPHRASE])
        self.run_step("apply")
        text = every_value(self.stream())
        self.assertIn("also ***", text)
        self.assertNotIn(PASSPHRASE, text)


class Rule5(Logged):
    """Recovery files go under /work, never into the site repository."""

    def outputs(self):
        out = []
        for call in self.calls():
            argv = call["argv"]
            out += [argv[i + 1] for i, a in enumerate(argv) if a in ("--backup-out", "--kit-out")]
        return out

    def test_under_work_and_outside_the_site(self):
        self.answers()
        self.run_step("secrets")
        self.run_step("publish")
        work, site = os.path.realpath(self.work), os.path.realpath(os.path.join(self.work, "tockmox-site"))
        self.assertEqual(len(self.outputs()), 2, "secrets and publish each name a recovery file")
        for path in self.outputs():
            self.assertTrue(os.path.realpath(path).startswith(work + os.sep), path)
            self.assertFalse(os.path.realpath(path).startswith(site + os.sep), path)
            self.assertEqual(os.stat(os.path.dirname(path)).st_mode & 0o077, 0)

    def test_a_link_into_the_site_or_out_of_work_is_refused(self):
        self.answers()
        site = os.path.join(self.work, "tockmox-site")
        for target in (site, self.tmp):
            link = os.path.join(self.work, "backup")
            os.symlink(target, link)
            self.assertEqual(self.run_step("secrets")[0], 409, target)
            os.remove(link)
        os.makedirs(os.path.join(self.work, "backup"))
        os.symlink(os.path.join(site, "key"), os.path.join(self.work, "backup", "sealed-secrets-key.enc"))
        self.assertEqual(self.run_step("secrets")[0], 409)
        self.assertEqual(self.calls(), [])

    def test_an_existing_kit_is_never_overwritten(self):
        self.answers()
        self.run_step("secrets")
        with open(os.path.join(self.work, "backup", "sealed-secrets-key.enc"), "w") as f:
            f.write("x")
        kit = os.path.join(self.work, "backup", "tockmox-recovery-kit.enc")
        with open(kit, "w") as f:
            f.write("old kit")
        self.run_step("publish")
        self.assertEqual(self.outputs()[-1], os.path.join(self.work, "backup", "tockmox-recovery-kit-2.enc"))
        with open(kit) as f:
            self.assertEqual(f.read(), "old kit")


if __name__ == "__main__":
    unittest.main()
