# SPDX-License-Identifier: Apache-2.0
"""The session code, the token and the checks every request passes."""
import unittest

from harness import Case


class SessionCode(Case):
    def test_code_is_printed_and_readable(self):
        code = self.code().replace("-", "")
        self.assertEqual(len(code), 8)
        self.assertFalse(set(code) & set("0O1IL"))

    def test_login_sets_a_strict_cookie(self):
        status, hdrs, data = self.req("POST", "/api/session", {"code": self.code().lower().replace("-", "")})
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", hdrs["Set-Cookie"])
        self.assertIn("SameSite=Strict", hdrs["Set-Cookie"])
        self.assertNotIn(data["token"], hdrs["Set-Cookie"])
        self.assertGreaterEqual(len(data["token"]), 32)

    def test_wrong_code(self):
        status, hdrs, _ = self.req("POST", "/api/session", {"code": "AAAA-AAAA"})
        self.assertEqual(status, 403)
        self.assertNotIn("Set-Cookie", hdrs)

    def test_code_is_used_once(self):
        code = self.code()
        self.login()
        self.assertEqual(self.req("POST", "/api/session", {"code": code})[0], 403)

    def test_code_expires_after_ten_minutes(self):
        self.clock.t += 601
        self.assertEqual(self.req("POST", "/api/session", {"code": self.code()})[0], 403)

    def test_five_tries(self):
        for _ in range(5):
            self.assertEqual(self.req("POST", "/api/session", {"code": "AAAA-AAAA"})[0], 403)
        self.assertEqual(self.req("POST", "/api/session", {"code": self.code()})[0], 403)

    def test_new_code_at_most_once_a_minute(self):
        first = self.code()
        self.assertEqual(self.req("POST", "/api/code")[0], 429)
        self.clock.t += 61
        self.login()
        self.clock.t += 61
        self.assertEqual(self.req("POST", "/api/code")[0], 200)
        self.assertNotEqual(self.code(), first)

    def test_asking_again_does_not_give_more_tries(self):
        for _ in range(4):
            self.req("POST", "/api/session", {"code": "AAAA-AAAA"})
        first = self.code()
        self.clock.t += 61
        self.assertEqual(self.req("POST", "/api/code")[0], 200)
        self.assertEqual(self.code(), first)
        self.req("POST", "/api/session", {"code": "AAAA-AAAA"})
        self.assertEqual(self.req("POST", "/api/session", {"code": first})[0], 403)

    def test_a_new_session_ends_the_old_one(self):
        self.login()
        old = (self.cookie, self.token)
        self.clock.t += 61
        self.req("POST", "/api/code")
        self.login()
        self.cookie, self.token = old
        self.assertEqual(self.req("GET", "/api/state")[0], 401)
        self.assertEqual(self.req("POST", "/api/stop")[0], 401)


class Token(Case):
    def setUp(self):
        super().setUp()
        self.login()

    def test_reading_needs_the_cookie(self):
        for path in ("/api/state", "/api/events"):
            self.assertEqual(self.req("GET", path, cookie=False)[0], 401, path)

    def test_the_cookie_alone_changes_nothing(self):
        for path in ("/api/answers", "/api/run/check", "/api/stop", "/api/finish"):
            self.assertEqual(self.req("POST", path, token=False)[0], 401, path)
        self.assertEqual(self.calls(), [])

    def test_the_token_alone_changes_nothing(self):
        self.assertEqual(self.req("POST", "/api/run/check", cookie=False)[0], 401)

    def test_a_wrong_token(self):
        self.token = "x" * 43
        self.assertEqual(self.req("POST", "/api/run/check")[0], 401)
        self.token = "\xe9" * 43
        self.assertEqual(self.req("POST", "/api/run/check")[0], 401)
        self.assertEqual(self.calls(), [])


class Headers(Case):
    def setUp(self):
        super().setUp()
        self.login()

    def get(self, *headers, host=True):
        return self.raw("GET", "/api/state", [("Cookie", self.cookie)] + list(headers), host=host)[0]

    def test_host(self):
        self.assertEqual(self.get(), 200)
        self.assertEqual(self.get(("Host", "localhost:%d" % self.port), host=False), 200)
        for bad in ("evil.example", "evil.example:%d" % self.port, "127.0.0.1", "127.0.0.1:1",
                    "192.0.2.5:%d" % self.port, "127.0.0.1:%d.evil.example" % self.port, ""):
            self.assertEqual(self.get(("Host", bad), host=False), 403, bad)
        self.assertEqual(self.get(host=False), 403, "no Host")
        self.assertEqual(self.get(("Host", "evil.example")), 403, "two Hosts")

    def test_origin(self):
        self.assertEqual(self.get(("Origin", "http://" + self.host)), 200)
        for bad in ("http://evil.example", "null", "https://" + self.host,
                    "http://127.0.0.1:1", "http://localhost:%d" % self.port):
            self.assertEqual(self.get(("Origin", bad)), 403, bad)
        self.assertEqual(self.get(("Origin", "http://" + self.host), ("Origin", "http://evil.example")), 403)

    def test_a_bad_origin_cannot_use_the_code(self):
        self.clock.t += 61
        self.req("POST", "/api/code")
        status = self.req("POST", "/api/session", {"code": self.code()},
                          extra=[("Origin", "http://evil.example")])[0]
        self.assertEqual(status, 403)

    def test_security_headers_on_every_answer(self):
        answers = [self.raw("GET", "/api/state", [("Cookie", self.cookie)]),
                   self.raw("GET", "/api/state"),
                   self.raw("GET", "/nothing"),
                   self.raw("GET", "/api/state", [("Host", "evil.example")], host=False),
                   self.raw("OPTIONS", "/api/run/check",
                            [("Origin", "http://evil.example"), ("Access-Control-Request-Method", "POST")]),
                   self.raw("BREW", "/")]
        for status, hdrs, _ in answers:
            lower = {k.lower(): v for k, v in hdrs.items()}
            self.assertEqual(lower.get("content-security-policy"),
                             "default-src 'self'; frame-ancestors 'none'", status)
            self.assertEqual(lower.get("x-content-type-options"), "nosniff", status)
            self.assertEqual(lower.get("cache-control"), "no-store", status)
            self.assertFalse([k for k in lower if k.startswith("access-control-")], status)
        self.assertGreaterEqual(answers[4][0], 400)

    def test_bodies(self):
        auth = [("Cookie", self.cookie), ("X-Tockmox-Token", self.token)]
        ok = ("Content-Type", "application/json")
        post = lambda h, b: self.raw("POST", "/api/finish", auth + h, b)[0]
        self.assertEqual(post([("Content-Type", "text/plain")], b"{}"), 415)
        self.assertEqual(post([ok], b"not json"), 400)
        self.assertEqual(post([ok], b"[1]"), 400)
        self.assertEqual(post([ok, ("Content-Length", "10000000")], b"{}"), 413)
        self.assertEqual(post([ok, ("Content-Length", "-1")], b"{}"), 400)
        self.assertEqual(post([ok, ("Transfer-Encoding", "chunked")], b"0\r\n\r\n"), 400)


if __name__ == "__main__":
    unittest.main()
