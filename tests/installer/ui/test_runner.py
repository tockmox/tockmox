# SPDX-License-Identifier: Apache-2.0
"""One command at a time, stop, and the event stream."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from harness import CTX, FAKE, PASSPHRASE, SERVER_URL, UI, Case, alive

KEYS = ["message", "next", "part", "seq", "state", "step", "ts"]


class Logged(Case):
    def setUp(self):
        super().setUp()
        self.login()
        self.answers()


class Stream(Logged):
    def test_a_json_command(self):
        self.run_step("apply")
        events = self.stream()
        for e in events:
            self.assertEqual(sorted(e), KEYS)
            self.assertRegex(e["ts"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            self.assertEqual(e["step"], "apply")
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
        got = [(e["part"], e["state"], e["message"]) for e in events]
        self.assertIn((None, "log", "words for people"), got)
        self.assertIn(("check", "ok", "checked"), got)
        self.assertEqual(got[-1], ("result", "ok", "done"))
        self.assertEqual(events[-1]["next"], "next thing")
        self.assertIn("apply --site", events[0]["message"])

    def test_a_text_command(self):
        self.run_step("secrets")
        events = self.stream()
        self.assertEqual([e["state"] for e in events], ["log", "running", "log", "ok"])
        self.assertEqual(events[2]["message"], "plain words")

    def test_waiting_and_failures(self):
        for mode, extra, step, state in (("waiting", {}, "apply", "waiting"),
                                         ("no-result", {}, "apply", "failed"),
                                         ("no-result", {"rc": 75}, "apply", "failed"),
                                         ("bad-exit", {}, "apply", "failed"),
                                         ("fail", {}, "secrets", "failed")):
            self.fake(mode, **extra)
            self.run_step(step)
            last = self.stream()[-1]
            self.assertEqual((last["part"], last["state"]), ("result", state), mode)
            self.assertEqual(self.req("GET", "/api/state")[2]["results"][step]["state"], state)

    def test_reconnect_gets_what_it_missed(self):
        self.run_step("apply")
        all_events = self.stream()
        missed = self.stream(last=2)
        self.assertEqual(missed, all_events[2:])
        self.assertEqual(self.stream(last=10 ** 9), all_events)
        self.assertEqual(self.stream(headers=[("Last-Event-ID", "junk")]), all_events)

    def test_events_arrive_while_the_command_runs(self):
        self.fake("hang")
        self.run_step("apply", wait=False)
        self.wait_file("kid.pid")
        events = self.stream(until=2)
        self.assertEqual(events[-1]["message"], "waiting")
        self.req("POST", "/api/stop")
        self.wait_idle()

    def test_numbers_only_rise_across_a_restart(self):
        self.run_step("apply")
        before = self.stream()
        self.stop_server()
        with open(os.path.join(self.work, ".tockmox-ui", "events.jsonl"), "a") as f:
            f.write('{"seq": 99')  # cut off while being written
        self.start()
        self.login()
        self.assertEqual(self.req("GET", "/api/state")[2]["results"]["apply"]["state"], "ok")
        self.assertEqual(self.req("GET", "/api/state")[2]["answers"]["context"], CTX)
        self.assertEqual(self.req("GET", "/api/state")[2]["have_secrets"], [])
        self.answers()
        self.run_step("apply")
        after = self.stream()
        self.assertEqual(after[:len(before)], before)
        self.assertEqual([e["seq"] for e in after], list(range(1, len(after) + 1)))
        self.stop_server()
        self.start()
        self.login()
        self.assertEqual(self.stream(), after)


class OneAtATime(Logged):
    def test_second_command_is_refused(self):
        self.fake("hang")
        self.assertEqual(self.run_step("apply", wait=False)[0], 202)
        self.wait_file("kid.pid")
        for step in ("apply", "check", "secrets"):
            self.assertEqual(self.run_step(step, wait=False)[0], 409, step)
        self.assertEqual(self.req("GET", "/api/state")[2]["running"], "apply")
        self.assertEqual(len(self.calls()), 1)
        self.req("POST", "/api/stop")
        self.wait_idle()
        self.fake("ok")
        self.assertEqual(self.run_step("apply")[0], 202)

    def test_the_next_step_can_start_as_soon_as_the_result_is_seen(self):
        for _ in range(5):
            start = self.app.log.seq
            self.assertEqual(self.run_step("apply", wait=False)[0], 202)
            end = time.time() + 10
            while not [e for e in self.app.log.after(start) if e["part"] == "result"]:
                self.assertLess(time.time(), end)
            self.assertIsNone(self.app.runner.running())

    def test_no_shell(self):
        self.run_step("apply")
        self.assertEqual(self.app.runner.last_argv[0], "bash")
        self.assertTrue(self.app.runner.last_argv[1].endswith("tockmox-install.sh"))
        with open(os.path.join(UI, "runner.py")) as f:
            source = f.read()
        for banned in ("shell=True", "os.system(", "os.popen("):
            self.assertNotIn(banned, source)


class Stop(Logged):
    def test_stop_interrupts_the_whole_group(self):
        self.fake("hang")
        self.run_step("secrets", wait=False)
        kid = int(self.wait_file("kid.pid"))
        call = self.calls()[0]
        self.assertEqual(call["pid"], call["pgid"], "a process group of its own")
        self.assertNotEqual(call["pgid"], os.getpgrp())
        self.assertEqual(self.req("POST", "/api/stop")[0], 200)
        self.wait_idle()
        self.assertFalse(alive(kid))
        self.assertFalse(alive(call["pid"]))
        last = self.stream()[-1]
        self.assertEqual((last["state"], last["message"]), ("failed", "stopped"))
        self.assertEqual(os.listdir(self.secrets_dir), [])

    def test_nothing_to_stop(self):
        self.assertEqual(self.req("POST", "/api/stop")[0], 409)

    def test_a_leftover_process_does_not_hold_the_lock(self):
        self.app.runner.drain_seconds = 0.3
        self.fake("leftover")
        self.run_step("secrets")
        kid = int(self.wait_file("kid.pid"))
        time.sleep(0.2)
        self.assertFalse(alive(kid))
        self.assertEqual(self.stream()[-1]["state"], "ok")

    def test_closing_the_server_stops_the_command(self):
        self.fake("hang")
        self.run_step("secrets", wait=False)
        kid = int(self.wait_file("kid.pid"))
        self.app.close()
        self.assertFalse(alive(kid))
        self.assertEqual(os.listdir(self.secrets_dir), [])


class Ending(Logged):
    def test_finish(self):
        self.assertFalse(self.app.should_exit())
        self.assertEqual(self.req("POST", "/api/finish")[0], 200)
        self.clock.t += 599
        self.assertFalse(self.app.should_exit())
        self.clock.t += 2
        self.assertTrue(self.app.should_exit())

    def test_finish_now_and_not_while_running(self):
        self.fake("hang")
        self.run_step("apply", wait=False)
        self.wait_file("kid.pid")
        self.assertEqual(self.req("POST", "/api/finish", {"now": True})[0], 409)
        self.req("POST", "/api/stop")
        self.wait_idle()
        self.assertEqual(self.req("POST", "/api/finish", {"now": True})[0], 200)
        self.assertTrue(self.app.should_exit())

    def test_finish_forgets_the_passwords(self):
        self.req("POST", "/api/finish")
        self.assertEqual(self.req("GET", "/api/state")[2]["have_secrets"], [])
        self.assertEqual(self.run_step("secrets")[0], 409)
        # A new run keeps the page open.
        self.assertEqual(self.run_step("apply")[0], 202)
        self.clock.t += 601
        self.assertFalse(self.app.should_exit())

    def test_twelve_idle_hours(self):
        self.clock.t += 12 * 3600 - 5
        self.assertFalse(self.app.should_exit())
        self.req("POST", "/api/answers", {"answers": {}})
        self.clock.t += 12 * 3600 - 5
        self.assertFalse(self.app.should_exit())
        self.clock.t += 10
        self.assertTrue(self.app.should_exit())

    def test_a_running_command_is_not_idle(self):
        self.fake("hang")
        self.run_step("apply", wait=False)
        self.wait_file("kid.pid")
        self.clock.t += 13 * 3600
        self.assertFalse(self.app.should_exit())
        self.req("POST", "/api/stop")
        self.wait_idle()
        self.assertFalse(self.app.should_exit())


class Process(unittest.TestCase):
    """server.py as the person starts it."""

    def test_start_login_run_and_signal(self):
        import http.client
        with tempfile.TemporaryDirectory() as tmp:
            work, secrets_dir = os.path.join(tmp, "work"), os.path.join(tmp, "s")
            os.makedirs(os.path.join(work, "tockmox-site"))
            os.makedirs(secrets_dir)
            with open(os.path.join(work, "fake.json"), "w") as f:
                json.dump({"mode": "hang"}, f)
            # Started with Ctrl-C ignored, as a background job is: Stop must still work.
            proc = subprocess.Popen(
                [sys.executable, "-B", os.path.join(UI, "server.py"), "--port", "0", "--work", work,
                 "--install-dir", FAKE, "--secrets-dir", secrets_dir],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_IGN))
            try:
                url = code = None
                while code is None:
                    line = proc.stdout.readline()
                    self.assertTrue(line, "no code printed")
                    for word in line.split():
                        if word.startswith("http://"):
                            url = word
                        if len(word) == 9 and word[4] == "-":
                            code = word
                port = int(url.rstrip("/").rsplit(":", 1)[1])
                headers = {"Content-Type": "application/json"}

                def post(path, obj):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    c.request("POST", path, json.dumps(obj), headers)
                    r = c.getresponse()
                    data = json.loads(r.read())
                    c.close()
                    return r, data

                r, data = post("/api/session", {"code": code})
                headers["Cookie"] = r.getheader("Set-Cookie").split(";")[0]
                headers["X-Tockmox-Token"] = data["token"]
                post("/api/answers", {"answers": {"context": CTX, "sealing_mode": "new"},
                                      "secrets": {"passphrase": PASSPHRASE, "ntfy_password": "abcdefgh-9"}})
                body = {"context": CTX, "server": SERVER_URL}

                def wait_kid():
                    path = os.path.join(work, "kid.pid")
                    end = time.time() + 10
                    while not (os.path.exists(path) and os.path.getsize(path)):
                        self.assertLess(time.time(), end)
                        time.sleep(0.02)
                    with open(path) as f:
                        kid = int(f.read())
                    os.remove(path)
                    return kid

                post("/api/run/secrets", body)
                kid = wait_kid()
                post("/api/stop", {})
                end = time.time() + 10
                while alive(kid) or os.listdir(secrets_dir):
                    self.assertLess(time.time(), end, "Stop did nothing")
                    time.sleep(0.05)
                for _ in range(100):
                    if post("/api/run/secrets", body)[0].status == 202:
                        break
                    time.sleep(0.05)
                kid = wait_kid()
                proc.send_signal(signal.SIGTERM)
                out, err = proc.communicate(timeout=20)
                self.assertFalse(alive(kid))
                self.assertEqual(os.listdir(secrets_dir), [])
                for text in (out, err):
                    self.assertNotIn(PASSPHRASE, text)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()


if __name__ == "__main__":
    unittest.main()
