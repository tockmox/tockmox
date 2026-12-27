#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Sign the test user in to an app through Authentik, without a browser, and keep the app's cookies.

    sign_in.py --start URL --cookies FILE

START is the app's own sign-in address. It leads to Authentik, by a redirect or by a form with one button.
Authentik's sign-in page is a program that asks its server one question after another, and this asks the
same ones. The user is in APPTEST_USER and APPTEST_PASSWORD, never on the command line.

Exit 0 signed in, and back at the app; 1 not. The reason is on stderr.
"""
import argparse
import html.parser
import http.cookiejar
import json
import os
import socket
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

AUTH = "auth."


class No(Exception):
    pass


class Forms(html.parser.HTMLParser):
    """The POST forms of a page, with the values they already hold."""

    def __init__(self):
        super().__init__()
        self.forms = []
        self.open = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.open = (attrs.get("method") or "").lower() == "post"
            if self.open:
                self.forms.append({"action": attrs.get("action") or "", "fields": {}, "typed": False})
        elif tag == "input" and self.open:
            if attrs.get("type", "text") == "hidden":
                if attrs.get("name"):
                    self.forms[-1]["fields"][attrs["name"]] = attrs.get("value") or ""
            elif attrs.get("type", "text") not in ("submit", "button"):
                self.forms[-1]["typed"] = True

    def handle_endtag(self, tag):
        if tag == "form":
            self.open = False


class Browser:
    def __init__(self, domain, cookies):
        self.auth_host = AUTH + domain
        self.cookies = cookies
        self.jar = http.cookiejar.CookieJar()
        context = ssl.create_default_context(cafile=os.environ.get("APPTEST_CA") or None)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar),
                                                  urllib.request.HTTPSHandler(context=context))

    def open(self, url, data=None, headers=None):
        """The address it ended at, and the text there."""
        request = urllib.request.Request(url, data=data, headers={"User-Agent": "app-test", **(headers or {})})
        try:
            with self.opener.open(request, timeout=60) as answer:
                return answer.geturl(), answer.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            raise No("%s answered %d" % (bare(err.geturl() or url), err.code))
        except (urllib.error.URLError, OSError) as err:
            raise No("%s could not be read: %s" % (bare(url), getattr(err, "reason", err)))

    def save(self):
        """The cookies as curl reads them. Python's own writer leaves a session cookie's end empty, and curl drops it."""
        with open(self.cookies, "w", encoding="utf-8") as fh:
            fh.write("# Netscape HTTP Cookie File\n")
            for c in self.jar:
                fh.write("\t".join([c.domain, "TRUE" if c.domain.startswith(".") else "FALSE", c.path,
                                    "TRUE" if c.secure else "FALSE", str(c.expires or 0), c.name, c.value or ""]) + "\n")

    def at_authentik(self, url):
        return urllib.parse.urlsplit(url).netloc == self.auth_host

    def flow(self, url, user, password):
        """Answer the questions of one Authentik flow. Returns the address it sends the browser to."""
        parts = urllib.parse.urlsplit(url)
        path = parts.path.strip("/").split("/")
        if path[:2] != ["if", "flow"] or len(path) != 3:
            raise No("Authentik stopped at %s, which is not a sign-in page" % bare(url))
        base = "%s://%s" % (parts.scheme, parts.netloc)
        ask = "%s/api/v3/flows/executor/%s/?%s" % (base, path[2], urllib.parse.urlencode({"query": parts.query}))
        answer = None
        for _ in range(12):
            headers = {"Accept": "application/json", "Referer": url}
            body = None
            if answer is not None:
                headers["Content-Type"] = "application/json"
                headers["X-authentik-CSRF"] = next((c.value for c in self.jar if c.name == "authentik_csrf"), "")
                body = json.dumps(answer).encode()
            try:
                asked = json.loads(self.open(ask, body, headers)[1])
            except ValueError:
                raise No("Authentik's sign-in did not answer with JSON")
            kind = asked.get("component", "")
            if asked.get("response_errors"):
                raise No("Authentik refused the answer at %s" % kind)
            if kind == "xak-flow-redirect":
                return urllib.parse.urljoin(base, asked["to"])
            answer = {"component": kind}
            if kind == "ak-stage-identification":
                answer["uid_field"] = user
                if asked.get("password_fields"):
                    answer["password"] = password
            elif kind == "ak-stage-password":
                answer["password"] = password
            elif kind == "ak-stage-consent":
                answer["token"] = asked.get("token", "")
            elif kind == "ak-stage-access-denied":
                raise No("Authentik denied the test user this application")
            else:
                raise No("Authentik asks for something this cannot answer: %s" % kind)
        raise No("Authentik's sign-in did not end")

    def press_button(self, url, text):
        """Send the page's form that asks for nothing, as its button would."""
        page = Forms()
        page.feed(text)
        for form in page.forms:
            if not form["typed"]:
                return self.open(urllib.parse.urljoin(url, form["action"]),
                                 urllib.parse.urlencode(form["fields"]).encode(), {"Referer": url})
        raise No("%s leads to no sign-in: no redirect, and no form with only a button" % bare(url))

    def sign_in(self, start, user, password):
        url, text = self.open(start)
        if not self.at_authentik(url):
            url, text = self.press_button(url, text)
        if not self.at_authentik(url):
            raise No("%s did not lead to %s" % (bare(start), self.auth_host))
        for _ in range(5):
            url, text = self.open(self.flow(url, user, password))
            if not self.at_authentik(url):
                self.save()
                return url
        raise No("Authentik did not send the user back to the app")


def bare(url):
    """An address without its query, which can hold a code."""
    return urllib.parse.urlunsplit(urllib.parse.urlsplit(url)[:3] + ("", ""))


def pin(domain, address):
    """Connect to one address for every name under the domain."""
    host = domain.split(":")[0]
    real = socket.getaddrinfo

    def getaddrinfo(name, *args, **kwargs):
        return real(address if isinstance(name, str) and name.endswith("." + host) else name, *args, **kwargs)
    socket.getaddrinfo = getaddrinfo


def main(argv):
    parser = argparse.ArgumentParser(description="Sign the test user in to an app through Authentik.")
    parser.add_argument("--start", required=True)
    parser.add_argument("--cookies", required=True)
    args = parser.parse_args(argv)
    domain = os.environ.get("APPTEST_DOMAIN", "")
    user, password = os.environ.get("APPTEST_USER", ""), os.environ.get("APPTEST_PASSWORD", "")
    if not (domain and user and password):
        print("sign_in: APPTEST_DOMAIN, APPTEST_USER and APPTEST_PASSWORD must be set", file=sys.stderr)
        return 1
    # urllib must reach the cluster itself, not a proxy that is set for the internet.
    os.environ["no_proxy"] = ",".join(filter(None, [os.environ.get("no_proxy", ""), domain.split(":")[0]]))
    if os.environ.get("APPTEST_INGRESS_IP"):
        pin(domain, os.environ["APPTEST_INGRESS_IP"])
    os.umask(0o077)
    try:
        print("signed in, back at %s" % bare(Browser(domain, args.cookies).sign_in(args.start, user, password)))
    except No as why:
        print("sign_in: %s" % why, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
