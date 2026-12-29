# SPDX-License-Identifier: Apache-2.0
"""What a person met on the first complete installation in a browser: a button that was gone after the browser was
closed, a step that read Done before it began, and an empty list."""
import os
import re
import unittest

import harness
import test_flow
from harness import CTX, SERVER_URL


class Reopened(test_flow.Flow):
    """The page asks to quit the browser once, to trust the certificate. The next tab knows nothing of the first."""

    def test_a_new_browser_is_told_which_cluster_was_confirmed(self):
        self.login()
        self.four()
        self.assertIsNone(self.req("GET", "/api/state", token=False)[2]["cluster"])   # nothing confirmed yet
        self.assertEqual(self.press_install()[0], 202)
        self.wait_status("you-admin")
        self.app.print_code()
        self.cookie = self.token = None
        self.login()
        cluster = self.req("GET", "/api/state", token=False)[2]["cluster"]
        self.assertEqual(cluster, {"context": CTX, "server": SERVER_URL})
        self.finish_install()
        self.assertEqual(self.run_step("test-alert", dict(cluster))[0], 202)
        self.assertEqual(self.calls()[-1]["argv"][0], "test-alert")

    def test_the_page_uses_it_for_the_test_alert_and_never_to_install(self):
        with open(os.path.join(harness.UI, "static", "page.js"), encoding="utf-8") as f:
            page = f.read()
        self.assertEqual(page.count("state.cluster"), 1)
        self.assertRegex(page, r"function alertCluster\(\) \{ return confirmed \|\| state\.cluster; \}")
        self.assertIn('$("test").hidden = !alertCluster();', page)
        self.assertNotRegex(page, r"install\(alertCluster")


class Rows(test_flow.Flow):
    def state_of(self, ident):
        return next(r["state"] for r in self.app.pipeline.items() if r["id"] == ident)

    def test_a_step_that_has_not_begun_is_not_done(self):
        self.login()
        self.four()
        self.assertEqual({r["state"] for r in self.app.pipeline.items()}, {"next"})
        self.assertEqual(self.press_install()[0], 202)
        self.finish_install()
        self.assertEqual(self.state_of("signin"), "done")


class Hidden(unittest.TestCase):
    def test_a_field_that_is_hidden_does_not_show(self):
        with open(os.path.join(harness.UI, "static", "page.css"), encoding="utf-8") as f:
            sheet = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        self.assertRegex(sheet, r"\.field \[hidden\] \{ display: none; \}")


if __name__ == "__main__":
    unittest.main()
