#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The shared sign-in, plus the one thing Tandoor's first page does in a script: fetch the form token.

The page's button sends a form whose token a script fills in from a cookie. The shared sign-in reads forms and
runs no scripts, so this does that step, and leaves the rest to it. Same arguments, same exit codes.
"""
import importlib.util
import os
import sys
import urllib.parse

SPEC = importlib.util.spec_from_file_location("app_test_sign_in", os.path.join(os.environ["APPTEST_LIB"], "sign_in.py"))
shared = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shared)


class Browser(shared.Browser):
    def press_button(self, url, text):
        self.open(urllib.parse.urljoin(url, "/_allauth/browser/v1/config"))
        token = next((c.value for c in self.jar if c.name == "csrftoken"), "")
        if not token:
            raise shared.No("Tandoor gave no form token")
        empty = 'name="csrfmiddlewaretoken" value=""'
        if empty not in text:
            raise shared.No("%s is not the first sign-in page" % shared.bare(url))
        return super().press_button(url, text.replace(empty, 'name="csrfmiddlewaretoken" value="%s"' % token))


shared.Browser = Browser

if __name__ == "__main__":
    sys.exit(shared.main(sys.argv[1:]))
