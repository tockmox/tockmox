#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Sign the test user in to Actual through Authentik, and write Actual's token into a file.

    actual_sign_in.py URL TOKEN_FILE

Actual is not signed in by a cookie: its page asks the server where to sign in, and gets back a token in the
address it returns to. The questions Authentik asks are answered by the shared sign-in (APPTEST_LIB).
Exit 0 signed in, 1 not. The token is never printed.
"""
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.environ["APPTEST_LIB"])
import sign_in  # noqa: E402  the shared one


def token_for(url, user, password, domain):
    browser = sign_in.Browser(domain, os.devnull)
    asked = browser.open(url + "/account/login", json.dumps({"loginMethod": "openid", "returnUrl": url}).encode(),
                         {"Content-Type": "application/json"})[1]
    try:
        start = json.loads(asked)["data"]["returnUrl"]
    except (ValueError, KeyError, TypeError):
        raise sign_in.No("Actual did not say where to sign in")
    at = browser.open(start)[0]
    if not browser.at_authentik(at):
        raise sign_in.No("Actual did not lead to %s" % browser.auth_host)
    for _ in range(5):
        at = browser.open(browser.flow(at, user, password))[0]
        if not browser.at_authentik(at):
            token = urllib.parse.parse_qs(urllib.parse.urlsplit(at).query).get("token", [""])[0]
            if not token:
                raise sign_in.No("Actual took the sign-in and gave no token, at %s" % sign_in.bare(at))
            return token
    raise sign_in.No("Authentik did not send the user back to Actual")


def main(argv):
    url, into = argv
    domain = os.environ.get("APPTEST_DOMAIN", "")
    user, password = os.environ.get("APPTEST_USER", ""), os.environ.get("APPTEST_PASSWORD", "")
    if not (domain and user and password):
        print("APPTEST_DOMAIN, APPTEST_USER and APPTEST_PASSWORD must be set", file=sys.stderr)
        return 1
    # urllib must reach the cluster itself, not a proxy that is set for the internet.
    os.environ["no_proxy"] = ",".join(filter(None, [os.environ.get("no_proxy", ""), domain.split(":")[0]]))
    if os.environ.get("APPTEST_INGRESS_IP"):
        sign_in.pin(domain, os.environ["APPTEST_INGRESS_IP"])
    os.umask(0o077)
    try:
        token = token_for(url, user, password, domain)
    except sign_in.No as why:
        print("sign_in: %s" % why, file=sys.stderr)
        return 1
    # A header line, as curl reads it from a file, so that the token is in no argument.
    with open(into, "w", encoding="utf-8") as fh:
        fh.write("X-ACTUAL-TOKEN: %s\n" % token)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
