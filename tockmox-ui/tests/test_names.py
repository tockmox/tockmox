# SPDX-License-Identifier: Apache-2.0
"""A name that has an IPv4 address is found, also when the DNS server says "no such name" to the IPv6 question.

The image's C library (musl) asks for both kinds together, and drops the IPv4 answer when the other one is "no such
name". The stand-in below does the same. Seen while testing 0.9.1: sign-in to the console never came up.
"""
import socket
import subprocess
import sys
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent
FOUND = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.200", 443))]


def musl(calls, known=("auth.int.example.com",), code=socket.EAI_NONAME):
    def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        calls.append((host, family))
        if host in known and family == socket.AF_INET:
            return FOUND
        raise socket.gaierror(code, "Name does not resolve")
    return getaddrinfo


def test_the_ipv4_answer_is_used():
    from app import names
    calls = []
    assert names.patient(musl(calls))("auth.int.example.com", 443, type=socket.SOCK_STREAM) == FOUND
    assert calls == [("auth.int.example.com", 0), ("auth.int.example.com", socket.AF_INET)]


def test_a_name_that_does_not_exist_still_fails_with_the_first_answer():
    from app import names
    with pytest.raises(socket.gaierror) as e:
        names.patient(musl([]))("nowhere.int.example.com", 443)
    assert e.value.errno == socket.EAI_NONAME and e.value.__context__ is None


@pytest.mark.parametrize("family,code", [(socket.AF_INET6, socket.EAI_NONAME), (0, socket.EAI_AGAIN)])
def test_it_asks_once_when_ipv6_was_wanted_or_the_server_is_silent(family, code):
    from app import names
    calls = []
    with pytest.raises(socket.gaierror):
        names.patient(musl(calls, code=code))("auth.int.example.com", 443, family)
    assert len(calls) == 1


def test_a_good_answer_is_passed_on_untouched():
    from app import names
    calls = []

    def fine(*a, **kw):
        calls.append((a, kw))
        return FOUND
    assert names.patient(fine)("auth.int.example.com", 443, 0, socket.SOCK_STREAM) == FOUND
    assert calls == [(("auth.int.example.com", 443, 0, socket.SOCK_STREAM, 0, 0), {})]


def test_a_node_added_by_name_is_looked_up_the_same_way(monkeypatch):
    """The probe once took socket.getaddrinfo when the file was loaded, before names.install() had run."""
    from app import names
    from app.probe import Prober, Refused
    monkeypatch.setattr(socket, "getaddrinfo", names.patient(musl([])))
    assert Prober(["192.0.2.0/24"]).resolve("auth.int.example.com") == "192.0.2.200"
    with pytest.raises(Refused, match="outside"):          # the IPv4 answer is held to the same ranges
        Prober(["198.51.100.0/24"]).resolve("auth.int.example.com")


@pytest.mark.parametrize("module", ["main", "actions_service", "pr_opener", "watcher", "health_watch", "runner.__main__"])
def test_every_program_of_the_image_has_it(module):
    done = subprocess.run([sys.executable, "-c", f"import socket, app.{module}; print(socket.getaddrinfo.__module__)"],
                          cwd=UI, capture_output=True, text=True, timeout=60, check=False)
    assert done.stdout.strip() == "app.names", done.stderr[-300:]
