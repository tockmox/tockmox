# SPDX-License-Identifier: Apache-2.0
"""Writes tockmox.yaml from the answers and what was found. Block style only: the installer's reader needs it.

Every value here has passed guard.py or came from the cluster and passes `plain` below.
A file the person has edited is never written over.
"""
import hashlib
import os
import re

import guard

PLAIN = re.compile(r"[A-Za-z0-9._/:+-]*\Z")
NAME = "tockmox.yaml"


def render(answers, facts):
    values = {
        "domain": answers["domain"], "lan": facts["lan"], "pods": facts["pod_range"],
        "services": facts["service_range"], "timezone": answers.get("timezone") or "UTC",
        "local": facts["local_class"], "addresses": answers["address_range"],
    }
    for value in values.values():
        if not PLAIN.match(value):
            raise guard.Refused(409, "a value read from the cluster cannot be written into the settings")
    return """# Written by the Tockmox installer page. You may edit it before the install starts.
# Every setting is explained in install/tockmox.yaml.example.
site:
  name: home
  path: ./tockmox-site
  forge: built-in
global:
  internalDomain: %(domain)s
  certIssuer: tockmox-ca
  lanCIDR: %(lan)s
  clusterCIDR: %(pods)s
  serviceCIDR: %(services)s
  timezone: %(timezone)s
  storageClass: longhorn
  localStorageClass: %(local)s
addressPool:
  range: %(addresses)s
argocd:
  namespace: argocd
""" % values


def digest(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except FileNotFoundError:
        return None


def write(work, text, last_digest):
    """Writes the file unless the person changed it since we did. Returns (digest, kept_theirs).
    The digest is always of what we wrote: handing back theirs would make the next look take it for ours."""
    path = os.path.join(work, NAME)
    if os.path.islink(path):
        raise guard.Refused(409, "tockmox.yaml is a link; make it an ordinary file")
    now = digest(path)
    if now is not None and now != last_digest:
        return last_digest, True
    temp = path + ".new"
    fd = guard.private_file(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(temp, path)
    return digest(path), False


def value(path, key):
    """One `  key: value` line of the file, for showing what will be used."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                found = re.match(r"\s+%s:\s*[\"']?([^\"'#\s]*)" % re.escape(key), line)
                if found:
                    return found.group(1)
    except OSError:
        pass
    return ""
