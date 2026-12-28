# SPDX-License-Identifier: Apache-2.0
"""The swap window (bin/tockmox-ai-node-swap and -swap-rescue) on a stand-in node (swap_world.py).

THE PROPERTY: whatever fails, the live engine is back, answering, and the candidate gone, by the end of the opening.
Each way it could be broken has a test here, and swap_mutations.py breaks the scripts one line at a time to show that
these tests notice. The "it dies at the Nth command" sweep takes every 17th command by default; TOCKMOX_SWAP_SWEEP=1 takes every one
(about 15 minutes).
What this does not prove is anything about launchd or memory on a real Mac.

    python3 -m unittest discover -s ai-node/tests/unit -p 'test_swap*'
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swap_world import BIG, BIN, CAND, SMALL, World  # noqa: E402

EVERY = int(os.environ.get("TOCKMOX_SWAP_SWEEP") or 17)


class Case(unittest.TestCase):
    def node(self, phase=None, **kw):
        w = World.at(phase) if phase else World(**kw)
        self.addCleanup(w.close)
        return w

    def back_by_the_deadline(self, w, gap=120):
        """Run on until the end of the opening. The property must hold then, and stay."""
        end = w.end
        while w.clock < end - gap:
            w.step(gap)
        self.assertEqual(w.whole(), [], w.log[-2500:])

    def closes(self, w, reason, within=5, gap=60):
        w.until(lambda x: x.state() in ("restoring", "closed"), limit=within, gap=gap)
        self.assertEqual(w.state("reason"), reason, w.log[-1500:])
        w.until(lambda x: x.state() == "closed", limit=8)
        self.assertEqual(w.whole(), [], w.log[-1500:])


class Ordinary(Case):
    def test_a_window_from_booking_to_restored(self):
        w = self.node()
        w.to("booked")
        self.assertTrue(w.loaded(BIG))
        w.to("loading")
        self.assertGreaterEqual(w.clock, w.start + 60)
        self.assertFalse(w.loaded(BIG))
        self.assertTrue(w.loaded(SMALL))
        w.to("open")
        m = w.metrics()
        self.assertIn('swap_info{ai_node="example-mac",window="w-20270104-a",route="a-next",endpoint="omlx-8084",engine="omlx",'
                      'model="org/candidate",revision="%s"} 1' % ("ab" * 20), m)
        self.assertIn('swap_stopped{ai_node="example-mac",window="w-20270104-a",endpoint="mlx-lm-8083",port="8083"} 1', m)
        self.assertIn('swap_deadline_timestamp_seconds{ai_node="example-mac",window="w-20270104-a"} %d' % w.state("closeBy"), m)
        for line in m.splitlines():
            self.assertRegex(line, r'^(# (HELP|TYPE) |tockmox_ai_node_swap_[a-z_]+\{([a-z_]+="[^"]*",?)+\} \d+$)')
        self.assertLessEqual(w.state("restoredBy"), w.state("openedAt") + 45 * 60)
        self.closes(w, "deadline", within=40)
        m = w.metrics()
        self.assertIn('swap_result{ai_node="example-mac",window="w-20270104-a",reason="deadline"} 1', m)
        self.assertNotIn("swap_stopped{", m)
        self.assertLess(w.clock, w.end)
        # never both big models at once, and the start-up folder untouched
        up = set()
        for t, what, label in (x.split() for x in w.events().splitlines()):
            (up.add if what in ("up", "converge-up") else up.discard)(label)
            self.assertFalse({BIG, CAND} <= up, w.events())
        self.assertEqual(sorted(os.listdir(w.ld)), sorted([BIG + ".plist", SMALL + ".plist"]))
        self.assertNotIn("disable", w.launchctl())

    def test_without_a_booking_nothing_is_touched(self):
        w = self.node()
        w.unbook()
        for _ in range(12):
            w.step(120)
        self.assertEqual(w.state(), "idle")
        self.assertEqual([x for x in w.launchctl().splitlines() if not x.startswith("print ")], [])

    def test_an_id_opens_once_even_when_the_state_is_lost(self):
        w = self.node("open")
        w.unbook()
        self.closes(w, "withdrawn")
        os.unlink(w.path("root/var/swap/state.json"))
        w.book()
        for _ in range(9):
            w.step()
        self.assertEqual(w.state(), "closed")
        self.assertEqual(w.events().count("down " + BIG), 1)
        w.swap["window"]["id"] = "w-20270104-b"
        w.swap["window"]["openings"] = [{"notBefore": "2027-01-01T00:00:00Z", "restoredBy": "2027-01-20T00:00:00Z"}]
        w.book()
        w.to("loading")

    def test_an_engine_in_use_is_not_stopped_and_the_next_opening_is_tried(self):
        w = self.node()
        w.swap["window"]["openings"].append({"notBefore": "2027-01-10T00:00:00Z", "restoredBy": "2027-01-10T08:00:00Z"})
        w.book()
        w.put("connected/8083", "")
        w.to("draining")
        w.until(lambda x: x.state() == "booked", limit=15)
        self.assertEqual(w.state("reason"), "busy")
        os.unlink(w.path("connected/8083"))
        for _ in range(4):
            w.step()
        self.assertEqual(w.state(), "booked")
        self.assertEqual(w.events(), "")
        w.put("clock", 1799539200 + 3600)     # inside the next one
        w.to("loading")

    def test_what_must_hold_before_it_opens(self):
        for name, spoil in (
                ("a converge is running", lambda w: (os.makedirs(w.path("root/var/converge.lock")))),
                ("not on disk and verified", lambda w: os.unlink(w.booking("verified"))),
                ("firewall is not in force", lambda w: w.put("marker", "old")),
                ("mlx-lm-8080 is not healthy", lambda w: w.put("sick/" + SMALL, "")),
                ("mlx-lm-8083 is not loaded", lambda w: os.unlink(w.path("loaded/" + BIG))),
                ("memory use cannot be read", lambda w: w.put("no-memory", "")),
                ("memory is over the limits", lambda w: w.put("swap", 5000)),
                ("is already loaded", lambda w: w.put("loaded/" + CAND, "9 1"))):
            with self.subTest(name):
                w = self.node("booked")
                w.converge_alive = False
                spoil(w)
                for _ in range(9):
                    w.step()
                self.assertEqual(w.state(), "booked")
                self.assertIn(name, w.log)
                self.assertNotIn("down " + BIG, w.events())

    def test_no_opening_with_too_little_left_of_it(self):
        w = self.node(opening=62 * 60)
        w.put("connected/8083", "")
        w.pass_time(600)
        for _ in range(8):
            w.step()
        self.assertEqual(w.state(), "booked")


class ClosesByItself(Case):
    def test_deadline(self):
        w = self.node("open")
        t = w.state("closeBy")
        self.closes(w, "deadline", within=20, gap=120)
        self.assertLess(w.state("restoringSince"), t + 120)

    def test_idle_after_the_last_request_and_not_for_health_checks(self):
        w = self.node("open")
        w.put("root/log/omlx-8084.log", '"POST /v1/chat/completions HTTP/1.1" 200\n' * 9 + '"POST /v1/embeddings HTTP/1.1" 200\n')
        w.step()
        self.assertGreater(w.state("completions"), 0)
        t = w.state("lastDone")
        w.put("root/log/omlx-8084.log", '"GET /health HTTP/1.1" 200\n' * 99)
        self.closes(w, "idle", within=25)
        self.assertGreaterEqual(w.state("restoringSince"), t + 1200)

    def test_unused(self):
        w = self.node(minutes=120)
        w.to("open")
        self.closes(w, "unused", within=40, gap=120)

    def test_the_booking_left_git_or_changed_or_does_not_read(self):
        def change(w):
            w.swap["window"]["maxMinutes"] = 400
            w.book()
        for spoil in (World.unbook, change, lambda w: w.put("root/etc/swap/window.json", ""),
                      lambda w: w.put("root/etc/swap/window.json", "\0garbage")):
            w = self.node("open")
            spoil(w)
            self.closes(w, "withdrawn")

    def test_withdrawn_while_draining_stops_nothing(self):
        w = self.node()
        w.put("connected/8083", "")
        w.to("draining")
        w.unbook()
        w.step()
        self.assertEqual((w.state(), w.state("reason"), w.events()), ("closed", "withdrawn", ""))

    def test_memory_over_a_limit_or_unreadable_three_times(self):
        for spoil in (lambda w: w.put("mem/base", 200 * 1024), lambda w: w.put("swap", 2049), lambda w: w.put("no-memory", "")):
            w = self.node("open")
            spoil(w)
            w.step()
            w.step()
            self.assertEqual(w.state(), "open")
            self.closes(w, "memory", within=2)

    def test_a_short_spike_of_memory_does_not_close(self):
        w = self.node("open")
        for _ in range(2):
            w.put("swap", 5000)
            w.step()
            w.step()
            w.put("swap", 0)
            w.step()
        self.assertEqual(w.state(), "open")

    def test_a_neighbour_that_is_sick(self):
        w = self.node("open")
        w.put("sick/" + SMALL, "")
        w.until(lambda x: x.state() != "open", limit=5)
        self.assertEqual(w.state("reason"), "neighbour")
        w.until(lambda x: x.loaded(BIG), limit=3)

    def test_the_candidate_crashes(self):
        for spoil in (lambda w: os.unlink(w.path("loaded/" + CAND)), lambda w: w.put("loaded/" + CAND, "9999 1"),
                      lambda w: w.put("sick/" + CAND, "")):
            w = self.node("open")
            spoil(w)
            self.closes(w, "candidate-died")

    def test_the_candidate_never_answers_or_never_loads(self):
        w = self.node()
        w.put("sick/" + CAND, "")
        w.to("loading")
        self.closes(w, "load-failed", within=20)
        w = self.node()
        w.put("refuse/" + CAND, "")
        w.until(lambda x: x.state() == "closed", limit=20)
        self.assertEqual((w.state("reason"), w.whole()), ("load-failed", []))

    def test_the_candidate_does_not_start_without_room(self):
        w = self.node()
        w.put("mem/base", 120 * 1024)
        w.until(lambda x: x.state() in ("restoring", "closed"), limit=40)
        self.assertNotIn("up " + CAND, w.events())
        self.closes(w, "load-failed")

    def test_an_engine_that_will_not_stop(self):
        w = self.node()
        w.put("stubborn/" + BIG, "")
        w.put("immortal/" + BIG, "")
        w.until(lambda x: x.state() == "closed", limit=20)
        self.assertEqual((w.state("reason"), w.whole()), ("load-failed", []))
        self.assertNotIn("up " + CAND, w.events())

    def test_somebody_else_starts_the_engine(self):
        w = self.node("open")
        w.put("loaded/" + BIG, "77 1")
        self.closes(w, "outside")

    def test_the_firewall_mark_is_gone(self):
        w = self.node("open")
        w.put("marker", "")
        w.put("pf-off", "")
        w.step()
        self.assertEqual(w.state("reason"), "firewall")
        self.assertFalse(w.loaded(CAND))
        for _ in range(3):
            w.step()
        self.assertEqual(w.state(), "restoring")      # it does not claim to be done, and the engine does not listen
        os.unlink(w.path("pf-off"))
        self.closes(w, "firewall")


class Restarts(Case):
    def test_a_restart_at_any_phase(self):
        for phase in ("loading", "open", "restoring"):
            w = self.node(phase)
            w.reboot()
            self.assertEqual(w.whole(), [])         # launchd alone put it back
            w.until(lambda x: x.state() == "closed", limit=5)
            self.assertEqual(w.state("reason"), "deadline" if phase == "restoring" else "rebooted")
            self.assertEqual(w.whole(), [])

    def test_a_restart_with_no_boot_session_id_to_read(self):
        w = self.node()
        w.put("no-uuid", "")
        w.to("open")
        w.reboot()
        self.closes(w, "rebooted")

    def test_after_a_restart_the_same_id_does_not_open_again(self):
        w = self.node("open")
        w.reboot()
        for _ in range(12):
            w.step()
        self.assertEqual((w.state(), w.events().count("down " + BIG)), ("closed", 1))


class Clocks(Case):
    def test_the_clock_goes_back(self):
        w = self.node("open")
        w.pass_time(-4 * 3600)
        self.closes(w, "clock")

    def test_the_clock_goes_back_and_the_job_is_dead(self):
        w = self.node("open")
        w.tick_alive = w.converge_alive = False
        w.pass_time(-4 * 3600)
        w.step()
        self.assertTrue(w.loaded(BIG))

    def test_the_clock_goes_forward(self):
        w = self.node("open")
        w.pass_time(5 * 3600)
        self.closes(w, "deadline")

    def test_the_clock_is_set_and_the_boot_id_moves_with_it(self):
        """Nothing but the node itself writes the mark the engine waits for: the converge is broken here."""
        for alive in (True, False):          # the job alone, then the engine watch alone
            for by in (-7200, 3, 7200):
                w = self.node("open")
                w.converge_alive, w.tick_alive, w.watch_alive = False, alive, not alive
                w.set_clock(by)
                for _ in range(9):
                    w.step()
                self.assertEqual(w.whole(), [], (alive, by, w.log[-1500:]))

    def test_a_clock_that_keeps_slipping_back_buys_no_time(self):
        w = self.node("open")
        ticks = 0
        while w.state() == "open":
            w.step()
            w.pass_time(-55)
            ticks += 1
            self.assertLess(ticks, 45)
        w.until(lambda x: x.state() == "closed", limit=8)
        self.assertEqual(w.whole(), [])

    def test_a_clock_that_jumps_into_the_opening_does_not_open_it_at_once(self):
        w = self.node("booked")
        w.put("clock", w.start + 60)
        w.step()
        w.step()
        self.assertEqual(w.state(), "booked")


class SecondNet(Case):
    """The window's own job is gone: the engine watch or the converge, each on its own, puts the engines back."""

    def test_the_engine_watch_alone(self):
        for phase in ("loading", "open"):
            w = self.node(phase)
            w.tick_alive = w.converge_alive = False
            t = w.clock
            w.until(lambda x: x.loaded(BIG), limit=8)
            self.assertLessEqual(w.clock - t, 420)
            self.assertEqual(w.whole(), [])

    def test_the_converge_alone(self):
        w = self.node("open")
        w.tick_alive = w.watch_alive = False
        t = w.clock
        w.until(lambda x: x.loaded(BIG), limit=30)
        self.assertLessEqual(w.clock - t, 300 + 900 + 60)
        self.assertEqual(w.whole(), [])

    def test_a_job_that_runs_and_never_closes_is_overruled_at_the_deadline(self):
        w = self.node("open")
        w.tick_alive = w.converge_alive = False
        end = w.state("restoredBy")
        while w.clock < end - 600:
            w.put("root/var/swap/state.json", re.sub(r'"lastTick": \d+', '"lastTick": %d' % w.clock, w.state_text()))
            w.step()
        self.assertTrue(w.loaded(BIG))
        self.assertEqual(w.whole(), [])

    def test_during_a_live_window_neither_touches_anything(self):
        w = self.node("open")
        n = w.events()
        w.converge()
        w.run("tockmox-ai-node-swap-rescue", "--rescue")
        self.assertEqual(w.events(), n)
        self.assertEqual(w.run("tockmox-ai-node-swap-rescue", "--held").split(), ["mlx-lm-8083", BIG, "omlx-8084", CAND])

    def test_what_is_held(self):
        w = self.node("open")
        text, t = w.state_text(), w.clock
        held = lambda: BIG in w.run("tockmox-ai-node-swap-rescue", "--held")
        self.assertTrue(held())
        for a, b in ((r'"phase": "open"', '"phase": "closed"'), (r'"phase": "open"', '"phase": "booked"'),
                     (r'"lastTick": \d+', '"lastTick": %d' % (t - 300)), (r'"lastTick": \d+', '"lastTick": %d' % (t + 400)),
                     (r'"lastTick": \d+', '"lastTick": x'), (r'"holdUntil": \d+', '"holdUntil": %d' % t)):
            w.put("root/var/swap/state.json", re.sub(a, b, text))
            self.assertFalse(held(), b)
        w.put("root/var/swap/state.json", text)
        self.assertTrue(held())
        os.unlink(os.path.join(w.ld, BIG + ".plist"))      # only a converge can write it again
        self.assertFalse(held())

    def test_with_no_window_ever_the_rescue_does_nothing(self):
        w = self.node()
        w.run("tockmox-ai-node-swap-rescue", "--rescue")
        self.assertEqual((w.run("tockmox-ai-node-swap-rescue", "--held"), w.launchctl()), ("", ""))


class Broken(Case):
    def test_the_state_file_is_damaged_or_gone(self):
        half = lambda w: w.state_text()[:w.state_text().index("mlx-lm-8083|") + 20]
        for spoil in (lambda w: "", lambda w: '{\n "phase": "open",\n', half, lambda w: "{\n}\n",
                      lambda w: w.state_text().replace(BIG, ""), None):
            for alive in (True, False):          # the job alone, then the engine watch alone
                w = self.node("open")
                w.converge_alive, w.tick_alive, w.watch_alive = False, alive, not alive
                if spoil:
                    w.put("root/var/swap/state.json", spoil(w))
                else:
                    os.unlink(w.path("root/var/swap/state.json"))
                w.step()
                w.step()
                self.assertEqual(w.whole(), [], w.log[-1500:])
                if alive:
                    self.assertEqual((w.state(), w.state("reason")), ("closed", "state-lost"))

    def test_the_disk_fills_up(self):
        for phase in ("ready", "loading", "open", "restoring"):
            w = self.node(phase)
            os.makedirs(w.path("root/var/swap/state.json.new"))
            if phase == "ready":
                for _ in range(4):
                    w.step()
                self.assertEqual(w.events(), "")       # it does not open
                continue
            w.until(lambda x: not x.whole(), limit=6)
            self.back_by_the_deadline(w, gap=240)
            os.rmdir(w.path("root/var/swap/state.json.new"))
            w.until(lambda x: x.state() == "closed", limit=4)
            self.assertEqual(w.whole(), [])

    def test_the_scripts_use_nothing_that_needs_room_on_the_disk(self):
        """bash 3.2 keeps a here-document in a temporary file: on a full disk it is silently empty."""
        for name in ("tockmox-ai-node-swap", "tockmox-ai-node-swap-rescue"):
            with open(os.path.join(BIN, name)) as f:
                code = [x for x in f if not x.lstrip().startswith("#")]
            self.assertEqual([x for x in code if "<<" in x or "<(" in x], [], name)

    def test_the_live_engine_does_not_start_again_at_first(self):
        w = self.node("open")
        w.put("refuse/" + BIG, "")
        w.unbook()
        for _ in range(12):
            w.step()
        self.assertEqual(w.state(), "restoring")
        self.assertIn("could not load", w.log)
        os.unlink(w.path("refuse/" + BIG))
        w.until(lambda x: x.state() == "closed", limit=3)
        self.assertEqual(w.whole(), [])

    def test_the_live_engine_loads_and_hangs(self):
        w = self.node("open")
        w.put("sick/" + BIG, "")
        w.unbook()
        w.until(lambda x: "kick " + BIG in x.events(), limit=14)
        w.until(lambda x: x.state() == "closed", limit=3)
        self.assertEqual(w.whole(), [])

    def test_a_slow_live_engine_is_given_longer_each_time(self):
        w = self.node(minutes=300)
        w.to("open")
        w.put("slow/" + BIG, 1100)
        w.unbook()
        w.until(lambda x: x.state() == "closed", limit=45)
        self.assertLessEqual(w.events().count("kick"), 1)

    def test_the_live_engines_file_is_damaged_during_the_window(self):
        for text in ("", None):
            w = self.node("open")
            w.converge_alive = w.watch_alive = False
            if text is None:
                os.unlink(os.path.join(w.ld, BIG + ".plist"))
            else:
                w.put("ld/%s.plist" % BIG, text)
            w.unbook()
            w.until(lambda x: x.state() == "closed", limit=6)
            self.assertEqual(w.whole(), [])

    def test_a_change_that_no_longer_wants_the_engine_does_not_hang_the_window(self):
        w = self.node("open")
        os.unlink(os.path.join(w.ld, BIG + ".plist"))
        w.put("root/etc/engines.tsv", "%s\t8080\t/health\n" % SMALL)
        w.unbook()
        w.until(lambda x: x.state() == "closed", limit=6)
        self.assertFalse(w.loaded(BIG) or w.loaded(CAND))

    def test_a_candidate_that_will_not_go_does_not_keep_the_engine_out(self):
        for alive in (True, False):
            w = self.node("open")
            w.tick_alive, w.converge_alive = alive, False
            w.put("stubborn/" + CAND, "")
            w.put("immortal/" + CAND, "")
            w.unbook()
            w.until(lambda x: x.loaded(BIG), limit=9)
            os.unlink(w.path("stubborn/" + CAND))
            w.step()
            w.step()
            self.assertEqual(w.whole(), [])

    def test_a_candidate_that_ignores_the_first_signal_is_killed(self):
        w = self.node("open")
        w.put("stubborn/" + CAND, "")
        w.unbook()
        self.closes(w, "withdrawn")
        self.assertIn("killed " + CAND, w.events())

    def test_a_stale_lock_does_not_stop_the_job(self):
        w = self.node("open")
        w.put("root/var/swap/tick.lock", "1")
        w.unbook()
        self.closes(w, "withdrawn")

    def test_every_net_but_the_job_is_gone_and_nothing_can_be_fetched(self):
        w = self.node("open")
        w.converge_alive = w.watch_alive = False
        self.back_by_the_deadline(w, gap=240)


class DiesAnywhere(Case):
    """From just before the opening: the swap job dies, the machine restarts, or the disk fills, at the Nth command."""

    def sweep(self, how):
        for phase in ("ready", "open"):
            n = 1
            while True:
                w = World.at(phase)
                try:
                    w.converge_alive = n % 2 == 0      # half of them with no converge to help
                    if phase == "open":
                        w.unbook()
                    w.step(fault=(n, how))
                    if not os.path.exists(w.path("struck")):
                        break
                    with self.subTest(how=how, phase=phase, n=n):
                        self.back_by_the_deadline(w, gap=240)
                finally:
                    w.close()
                n += EVERY

    def test_the_job_is_killed(self):
        self.sweep("kill")

    def test_the_machine_restarts(self):
        self.sweep("reboot")

    def test_the_disk_fills(self):
        self.sweep("full")


if __name__ == "__main__":
    unittest.main()
