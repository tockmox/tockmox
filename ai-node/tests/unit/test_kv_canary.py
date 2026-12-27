# SPDX-License-Identifier: Apache-2.0
"""Tests of the KV-cache canary (bin/tockmox-ai-node-kv-canary): 16 concurrent requests, each with its own nonce.

The check is run with a fake send function in place of the HTTP call, so no server and no network are used.
The script has no .py suffix, so it is loaded from its path the way test_mlx_lm_guard.py loads the guard.

    python3 -m unittest discover -s ai-node/tests/unit -v
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AI = os.path.dirname(os.path.dirname(HERE))
CANARY_PATH = os.path.join(AI, "bin", "tockmox-ai-node-kv-canary")

_loader = importlib.machinery.SourceFileLoader("tockmox_ai_node_kv_canary", CANARY_PATH)
_spec = importlib.util.spec_from_loader("tockmox_ai_node_kv_canary", _loader)
K = importlib.util.module_from_spec(_spec)
_loader.exec_module(K)

URL = "fake-base-url"
MODEL = "org/Model-8bit"


class Fake:
    """A stand-in for the send function. Each call is one arrival; behave(arrival, nonce, seen) gives its answer."""

    def __init__(self, behave):
        self.behave = behave
        self.lock = threading.Lock()
        self.seen = []

    def __call__(self, base_url, model, nonce):
        with self.lock:
            self.seen.append(nonce)
            arrival = len(self.seen)
        return self.behave(arrival, nonce, self.seen)


def clean(arrival, nonce, seen):
    return "The code is %s." % nonce


def spliced(arrival, nonce, seen):
    # the fifth arrival answers with the first arrival's nonce
    return "The code is %s." % (seen[0] if arrival == 5 else nonce)


def failed(arrival, nonce, seen):
    if arrival == 7:
        raise OSError("connection reset")
    return "The code is %s." % nonce


def missing(arrival, nonce, seen):
    return "I cannot repeat that." if arrival == 3 else "The code is %s." % nonce


class Canary(unittest.TestCase):
    def run_canary(self, behave):
        fake = Fake(behave)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = K.main([URL, MODEL], send=fake)
        return code, fake, out.getvalue()

    def test_clean_answers_exit_0(self):
        code, fake, _ = self.run_canary(clean)
        self.assertEqual(code, 0)
        self.assertEqual(len(fake.seen), 16, "sixteen concurrent requests")
        self.assertEqual(len(set(fake.seen)), 16, "each request has its own nonce")

    def test_one_spliced_answer_exits_1(self):
        code, _, _ = self.run_canary(spliced)
        self.assertEqual(code, 1)

    def test_one_failed_request_exits_2(self):
        code, _, _ = self.run_canary(failed)
        self.assertEqual(code, 2)

    def test_an_answer_missing_its_own_nonce_exits_2(self):
        code, _, _ = self.run_canary(missing)
        self.assertEqual(code, 2)

    def test_only_counts_are_printed(self):
        _, fake, out = self.run_canary(spliced)
        self.assertTrue(out.strip(), "the counts are printed")
        for nonce in fake.seen:
            self.assertNotIn(nonce, out)
        self.assertNotIn("The code is", out)


if __name__ == "__main__":
    unittest.main()
