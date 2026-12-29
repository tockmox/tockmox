# SPDX-License-Identifier: Apache-2.0
"""Read-only looks at the cluster, for the check and review screens. Every call is a get."""
import ipaddress
import json
import os
import subprocess


class Look(Exception):
    """A look that could not be made. The words are for the person."""


class Cluster:
    def __init__(self, env=None):
        self.env = dict(env or {})

    def text(self, *args):
        try:
            done = subprocess.run(["kubectl"] + list(args), env=dict(os.environ, **self.env),
                                  capture_output=True, text=True, timeout=40, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Look("the cluster did not answer in time") from e
        if done.returncode != 0:
            lines = done.stderr.strip().splitlines()
            raise Look(lines[-1][:300] if lines else "kubectl failed")
        return done.stdout.strip()

    def get(self, context, *args):
        out = self.text("--context", context, "--request-timeout=30s", "get", *args, "-o", "json")
        try:
            return json.loads(out or "{}")
        except ValueError as e:
            raise Look("the cluster gave an answer that cannot be read") from e


def _gib(quantity):
    units = {"Ki": 2 ** 10, "Mi": 2 ** 20, "Gi": 2 ** 30, "Ti": 2 ** 40, "K": 10 ** 3, "M": 10 ** 6, "G": 10 ** 9}
    for unit, size in units.items():
        if quantity.endswith(unit):
            return float(quantity[:-len(unit)]) * size / 2 ** 30
    return float(quantity) / 2 ** 30


def _cpus(quantity):
    return float(quantity[:-1]) / 1000 if quantity.endswith("m") else float(quantity)


def _wide(address, prefix):
    return str(ipaddress.ip_network("%s/%d" % (address, prefix), strict=False))


def _node(item):
    status, spec = item.get("status", {}), item.get("spec", {})
    capacity = status.get("capacity", {})
    ips = [a["address"] for a in status.get("addresses", []) if a.get("type") == "InternalIP" and ":" not in a["address"]]
    pods = [c for c in spec.get("podCIDRs") or [spec.get("podCIDR")] if c and ":" not in c]
    return {"name": item["metadata"]["name"], "ip": ips[0] if ips else None, "pods": pods[0] if pods else None,
            "cpu": int(_cpus(capacity.get("cpu", "0"))),
            "memory": round(_gib(capacity.get("memory", "0"))),
            "disk": round(_gib(capacity.get("ephemeral-storage", "0")))}


def _workloads(found):
    return ["%s/%s" % (d["metadata"]["namespace"], d["metadata"]["name"]) for d in found.get("items", [])]


def look(cluster):
    """What is there, and what the installer would choose. Raises Look when there is no cluster."""
    context = cluster.text("config", "current-context")
    server = cluster.text("config", "view", "--minify", "--context", context,
                          "-o", "jsonpath={.clusters[0].cluster.server}")
    nodes = [_node(n) for n in cluster.get(context, "nodes").get("items", [])]
    if not nodes or not server:
        raise Look("the cluster has no machines to install on")
    argocd = _workloads(cluster.get(context, "deployments", "-A", "-l", "app.kubernetes.io/name=argocd-server"))
    sealed = _workloads(cluster.get(context, "deployments", "-A", "-l", "app.kubernetes.io/name=sealed-secrets"))
    classes = [c["metadata"]["name"] for c in cluster.get(context, "storageclasses").get("items", [])]
    default = [c["metadata"]["name"] for c in cluster.get(context, "storageclasses").get("items", [])
               if c["metadata"].get("annotations", {}).get("storageclass.kubernetes.io/is-default-class") == "true"]
    running = False
    if argocd:
        namespaces = {a.split("/")[0] for a in argocd}
        for namespace in namespaces:
            try:
                apps = cluster.get(context, "applications.argoproj.io", "-n", namespace)
            except Look:
                continue
            running = running or any(a["metadata"]["name"] == "tockmox-root" for a in apps.get("items", []))
    first = next((n for n in nodes if n["ip"]), None)
    if first is None:
        raise Look("no machine has a network address the installer can read")
    lan = _wide(first["ip"], 24)
    service = cluster.get(context, "service", "kubernetes", "-n", "default").get("spec", {}).get("clusterIP")
    net = ipaddress.ip_network(lan)
    return {
        "context": context, "server": server, "nodes": nodes, "argocd": argocd, "sealed": sealed,
        "classes": classes, "running": running,
        "lan": lan,
        "pod_range": _wide(first["pods"].split("/")[0], 16) if first["pods"] else "10.42.0.0/16",
        "service_range": _wide(service, 16) if service and ":" not in service else "10.43.0.0/16",
        "local_class": "local-path" if "local-path" in classes else (default[0] if default else "local-path"),
        "suggested_range": "%s-%s" % (net[200], net[209]),
    }


# The size in the guide, and how much less a machine of that size may report: 24 GB of memory reads as 23,
# and a 250 GB disk as 233 less what the system keeps. Several machines are measured one by one.
SIZE_ONE = {"cpu": (8, 8), "memory": (24, 23), "disk": (250, 200)}
SIZE_EACH = {"cpu": (8, 8), "memory": (32, 31), "disk": (500, 400)}
SIZE_LINK = {"path": "docs/deployment/prerequisites.md#2-get-the-hardware-ready", "text": "What to have ready"}
SHORT = (("cpu", "With too few cores, some parts may never start."),
         ("memory", "With too little memory, parts stop and start again, and the installation may not finish."),
         ("disk", "A disk that is too small fills up with logs and measurements, and then the databases stop."))


def _size(node):
    return "%d cores, %d GB of memory and %d GB of disk" % (node["cpu"], node["memory"], node["disk"])


def small(nodes):
    """The first machine below the documented size and what goes wrong on it, or None."""
    want = SIZE_ONE if len(nodes) == 1 else SIZE_EACH
    for node in nodes:
        why = [text for key, text in SHORT if node[key] < want[key][1]]
        if why:
            return node, why, {key: want[key][0] for key in want}
    return None


def checks(facts):
    """The rows of the check screen. state "stop" means the page cannot install here."""
    rows = []

    def row(state, word, title, text):
        rows.append({"state": state, "word": word, "title": title, "text": text})

    nodes = facts["nodes"]
    one = len(nodes) == 1
    row("ok", "Ready", "Cluster", "at %s, with %s." % (
        facts["server"], "one machine named " + nodes[0]["name"] if one else
        "%d machines: %s" % (len(nodes), ", ".join(n["name"] for n in nodes))))
    found = small(nodes)
    if found:
        node, why, want = found
        row("warning", "Small", "Below the recommended size.",
            "%s has %s. Have %s ready%s. %s You can go on, but it is better to give it more first." % (
                "This machine" if one else node["name"], _size(node), _size(want), "" if one else " on each machine",
                " ".join(why)))
        rows[-1]["link"] = SIZE_LINK
    else:
        row("ok", "Found", "Size.", "%d cores, %d GB of memory, %d GB of disk." % (
            sum(n["cpu"] for n in nodes), sum(n["memory"] for n in nodes), sum(n["disk"] for n in nodes)))
    if facts["running"]:
        row("stop", "Stop", "Tockmox is already here.", "This page only does a first install.")
    elsewhere = [a for a in facts["argocd"] if not a.startswith("argocd/")]
    if elsewhere:
        row("stop", "Stop", "Argo CD is in another place", "(%s). The page installs only beside one in the namespace "
                                                           "argocd." % elsewhere[0])
    elif facts["argocd"]:
        row("ok", "Ready", "Argo CD", "is here already. It is left as it is.")
    else:
        row("run", "Will install", "Argo CD", "is not here yet. The installer adds it.")
    if len(facts["sealed"]) > 1:
        row("stop", "Stop", "Two credential stores", "were found. The page cannot choose one. Use the terminal route.")
    elif facts["sealed"]:
        row("ok", "Ready", "The credential store", "(sealed-secrets) is here already. You are asked before it is used.")
    else:
        row("run", "Will install", "The credential store", "(sealed-secrets) is not here yet. The installer adds it.")
    row("unknown", "Not checked", "Storage packages and downloads.",
        "Each machine needs the storage packages and a way to download the release and its images.")
    if one:
        row("warning", "Good to know", "One machine.",
            "Everything works, but if this machine is lost, you rebuild from your recovery file.")
    return rows


def range_fault(text, facts):
    """Why these free addresses cannot be used, or None."""
    try:
        first, last = (ipaddress.ip_address(part.strip()) for part in text.split("-"))
        net = ipaddress.ip_network(facts["lan"])
    except ValueError:
        return "use two addresses with a hyphen between them"
    if first not in net or last not in net or last < first:
        return "use two addresses inside %s" % facts["lan"]
    for node in facts["nodes"]:
        if node["ip"] and first <= ipaddress.ip_address(node["ip"]) <= last:
            return "this range includes your cluster's own address, %s" % node["ip"]
    return None
