# SPDX-License-Identifier: Apache-2.0
"""Look up a name again for IPv4 alone when asking for both kinds of address finds nothing.

A name has an IPv4 and an IPv6 side, and a DNS server should answer "nothing here" for the one it lacks. Some say "no
such name" instead: dnsmasq does with `local=` on the parent of the domain. The C library in this image (musl) then
drops the IPv4 answer too, so the console never found the sign-in address, on a site where every check was green. The
C library of most other images (glibc) and Go keep the answer. Only a failed look-up costs a second question.
"""
import functools
import socket


def patient(real):
    """getaddrinfo, with that second question."""
    @functools.wraps(real)
    def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        try:
            return real(host, port, family, type, proto, flags)
        except socket.gaierror as e:
            if family != socket.AF_UNSPEC or e.errno != socket.EAI_NONAME:
                raise
            first = e
        try:
            return real(host, port, socket.AF_INET, type, proto, flags)
        except socket.gaierror:
            pass
        raise first
    getaddrinfo.__module__ = __name__
    return getaddrinfo


def install():
    """Each program of this image calls this once, before it opens a connection."""
    if getattr(socket.getaddrinfo, "__module__", "") != __name__:
        socket.getaddrinfo = patient(socket.getaddrinfo)
