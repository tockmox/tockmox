# SPDX-License-Identifier: Apache-2.0
"""The one kubeconfig the launcher mounted: refuse what cannot work here, and correct a loopback address.

A kubeconfig holds credentials. Nothing read here is printed, logged or sent to the page. The
corrected copy goes into the directory for short-lived files (memory in the kit), mode 0600.
"""
import json
import os
import subprocess
import urllib.parse

import guard

LOOPBACK = ("127.0.0.1", "localhost", "::1")


class Access:
    def __init__(self, problem=None, detail="", env=None, corrected=False):
        self.problem = problem    # None, "none", "login-helper", "loopback" or "unreadable"
        self.detail = detail      # words for the person
        self.env = env or {}      # added to every command's environment
        self.corrected = corrected


def _named(entries, name, key):
    for entry in entries or []:
        if entry.get("name") == name:
            return entry.get(key) or {}
    return {}


def prepare(folder, kit_host=None, run=subprocess.run):
    """kit_host: this computer's name as seen from inside the kit; None when not in the kit."""
    try:
        done = run(["kubectl", "config", "view", "--raw", "--flatten", "-o", "json"],
                   capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return Access("none", "kubectl could not be run")
    if done.returncode != 0:
        return Access("unreadable", "The access file cannot be read. If it names certificate files, put them inside it "
                                    "first: kubectl config view --flatten --minify")
    try:
        config = json.loads(done.stdout)
        current = config.get("current-context") or ""
        context = _named(config.get("contexts"), current, "context")
    except (ValueError, AttributeError):
        return Access("unreadable", "The access file cannot be read")
    if not context:
        return Access("none", "No access file was found, or it names no current cluster")
    user = _named(config.get("users"), context.get("user"), "user")
    if user.get("exec") or user.get("auth-provider"):
        return Access("login-helper", "This access file signs in with a login helper, such as a cloud tool. The "
                                      "installer does not have that tool. Use an access file with a certificate or "
                                      "a token.")
    cluster = _named(config.get("clusters"), context.get("cluster"), "cluster")
    try:
        url = urllib.parse.urlsplit(cluster.get("server") or "")
        host, port = url.hostname, url.port
    except ValueError:
        return Access("unreadable", "The cluster's address in the access file cannot be read")
    if kit_host is None or host not in LOOPBACK:
        return Access()
    if not kit_host:
        return Access("loopback", "The access file points at this computer's own loopback address, which the "
                                  "installer cannot reach. Put the cluster's network address in it.")
    # Inside the kit that address is the kit. Reach this computer instead, and still check
    # the certificate against the name the file used.
    cluster["server"] = "https://%s:%d" % (kit_host, port or 443)
    cluster["tls-server-name"] = host
    path = os.path.join(folder, "tockmox-ui.kubeconfig")
    fd = guard.private_file(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    with os.fdopen(fd, "w") as f:
        json.dump(config, f)
    return Access(env={"KUBECONFIG": path}, corrected=True)
