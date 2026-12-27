# SPDX-License-Identifier: Apache-2.0
"""What each Tockmox capability is set to, and what is actually deployed for it.

Two facts per capability, kept apart on purpose, because they disagree in exactly the cases
worth seeing:

  configured  the capability's switch as the AI layer resolved it from site values (the chart
              renders it into this UI's config). Every layer reads the same `capabilities` map,
              but a site can set it in one layer's values file only, so this is the AI layer's
              view, and the page says so.
  deployed    whether Argo CD reports the capability's marker workload in the layer that owns
              it, from the Applications' status.resources. No Kubernetes permission beyond the
              Applications the UI already reads.

A capability whose owning layer is missing, never reconciled or stale reads `unknown`, never
`off`: absence of evidence is not "turned off" (the UI's standing rule, ABSENCE IS NOT GREEN).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ON, OFF, UNKNOWN = "on", "off", "unknown"


@dataclass(frozen=True)
class Capability:
    key: str
    name: str
    what: str
    layer: str                      # the layer chart that deploys the marker: charts/tockmox-<layer>
    markers: tuple                  # ((kind, name regex), ...): ANY present means deployed
    components: str
    adds: str                       # what turning it on gives, in plain words: "This adds <adds>."
    stops: str = ""                 # what turning it ON stops, said in full view on the panel; "" for nothing
    default: bool = True            # what every layer's chart does when no file sets it (a test holds the two equal)
    stability: str = "stable"       # experimental ones are listed in their own section, marked as such


# The marker is the one workload without which the capability is not there. Names are the
# rendered ones (release tockmox-<layer>); a regex so a site's release prefix does not matter.
CATALOG = (
    Capability("identity", "Single sign-on", "One sign-in across every console (Authentik).",
               "identity", (("Deployment", r"authentik-server$"),), "Authentik, its database and backup",
               "one sign-in for every console"),
    Capability("observability", "Metrics, logs and alerts", "What the platform is doing right now.",
               "observability", (("Prometheus", r"prometheus$"),), "Prometheus, Alertmanager, Grafana, Loki, Alloy",
               "metrics, logs, dashboards and alerts for the whole platform"),
    Capability("notifications", "Alerts that reach a person", "The phone path for alerts, and its heartbeat.",
               "observability", (("Deployment", r"(^|-)ntfy$"), ("Deployment", r"alert-bridge$")),
               "ntfy (or Apprise), the alert bridge",
               "alerts on your phone, and a regular check that they still arrive"),
    Capability("aiPlane", "Private AI", "A chat console and the model gateway in front of it.",
               "ai", (("StatefulSet", r"open-webui$"), ("Deployment", r"open-webui$"), ("Deployment", r"litellm$")),
               "Open WebUI, LiteLLM",
               "a private chat console and the model gateway in front of your models"),
    Capability("dataProtection", "Backups and restores", "Backups that go somewhere, and restores that are exercised.",
               "platform", (("StatefulSet", r"garage$"),), "Garage, the CNPG backup plugin, snapshot controller",
               "scheduled backups, and the storage they are kept in"),
    Capability("hardwareTelemetry", "Hardware telemetry", "Disk SMART and SNMP from physical hardware.",
               "exporters", (("DaemonSet", r"smartctl-exporter"), ("Deployment", r"snmp-exporter$")),
               "smartctl and SNMP exporters",
               "disk health and readings from your network hardware", default=False),
    Capability("workflowAutomation", "Workflow automation", "Jobs on a schedule or an event, with a console.",
               "devops", (("Deployment", r"workflow-controller$"),), "Argo Workflows",
               "jobs that run on a schedule or an event, with a console to watch them"),
    Capability("networkPolicy", "Network isolation", "Default-deny between namespaces.",
               "policy", (("NetworkPolicy", r".+"),), "the policy layer's NetworkPolicies",
               "rules that keep the platform's namespaces apart",
               "Connections into the platform's own namespaces that no rule allows stop working"),
)


@dataclass(frozen=True)
class AlwaysOn:
    why: str       # beside "Always on" in its row; "" leaves the row as it was
    off: str       # what a change made in Git that turns it off does, on the page that approves or reverts it


# What the console never turns off (actions.NEVER_OFF_FROM_THE_CONSOLE). It offers Turn on for one a site has off.
ALWAYS_ON = {
    "identity": AlwaysOn("", "Nobody can sign in while it is off."),
    "dataProtection": AlwaysOn("It makes and keeps your backups.",
                               "Every VolumeSnapshot and backup ObjectStore in the cluster is deleted for good, your own "
                               "too. No new backup is made while it is off. Websites and programs that use its storage "
                               "stop, the documentation site too. The storage that holds your backups stays."),
    "networkPolicy": AlwaysOn("It keeps the platform's parts apart.",
                              "Nothing keeps the platform's namespaces apart, or limits what Private AI can reach, while "
                              "it is off."),
}

# What turning a capability off from the console does to what an owner saved: (what stays, what is deleted, what else to know). "" is
# nothing to say. A capability with an entry here holds something an owner would miss, so the confirm page asks for its
# name. Kept in step with "What happens to your data" in docs/administration/capabilities.md; what stays, stays because
# the charts mark it Prune=false (tools/check-capabilities.sh, check 6).
OFF_DATA = {
    "aiPlane": ("Your chats, accounts and uploaded files, and the model gateway's database with its keys and budgets. "
                "The database keeps running.", "",
                "Nobody can chat, and programs that use the gateway stop working, until it is on again."),
    "observability": ("Grafana's dashboards and users, the metrics and logs already stored, and your own ServiceMonitor "
                      "and PrometheusRule objects.", "Every PodLogs object in the cluster, your own too. Tockmox uses none.",
                      "No alert reaches you while it is off. The platform and sign-in layers stop updating until you add "
                      "profiles/observability-off.yaml to both (docs/administration/capabilities.md)."),
    "notifications": ("The messages ntfy has stored.", "", "No alert reaches your phone while it is off."),
    "workflowAutomation": ("Every Workflow, CronWorkflow and workflow template in the cluster.", "",
                           "Nothing runs on its schedule while it is off."),
}

# The short panel for turning it off: (what stops, what happens to what people saved, what could hurt, whether to say "check
# your backup first" in view). What could hurt is one line each and only what is true for that capability; everything OFF_DATA
# says is under the panel's Details as well. Workflow automation's
# line is under Details: its data was seen to survive off and on, on a cluster. So was Private AI's, but that is people's
# chats, and a volume a site added itself is not checked, so its line stays in view.
_KEPT = "Nothing you saved is deleted."
OFF_PANEL = {
    "observability": ("metrics, logs, dashboards and alerts for the whole platform",
                      "Your dashboards, metrics and logs stay. Your own PodLogs objects are deleted.",
                      ("No alert reaches you while it is off",
                       "The platform and sign-in layers stop updating until you add a file. Details names it"), True),
    "notifications": ("alerts on your phone, and the regular check that they still arrive", _KEPT,
                      ("No alert reaches your phone, or anywhere else you send them, while it is off",), True),
    "aiPlane": ("the private chat console and the model gateway in front of your models", _KEPT,
                ("Nobody can chat, and programs that use the gateway stop working, until it is on again",), True),
    "hardwareTelemetry": ("disk health and readings from your network hardware, and any alert you set on them", _KEPT, (), False),
    "workflowAutomation": ("the program that runs your scheduled jobs, and its console", _KEPT,
                           ("No job runs, on its schedule or by hand, while it is off",), False),
}

LAYER_PATH = re.compile(r"^charts/tockmox-([a-z]+)$")


def _layer_of(app: dict) -> str | None:
    m = LAYER_PATH.match(str(app.get("path", "")).strip("/"))
    return m.group(1) if m else None


def evaluate(configured: dict, apps: list | None, stale_names: set) -> list[dict]:
    """One row per capability in CATALOG order. `apps` is ApplicationsSource data (None when
    Argo CD did not answer); `stale_names` the applications too old to trust."""
    layers = {}
    for a in apps or []:
        layer = _layer_of(a)
        if layer:
            layers[layer] = a
    rows = []
    for c in CATALOG:
        conf = configured.get(c.key)
        app = layers.get(c.layer)
        if apps is None:
            dep, why = UNKNOWN, "Argo CD could not be read just now"
        elif app is None:
            dep, why = UNKNOWN, f"no Argo CD application deploys charts/tockmox-{c.layer}"
        elif app["name"] in stale_names:
            dep, why = UNKNOWN, f"{app['name']} has not been reconciled recently"
        else:
            hit = [n for k, n in (app.get("resources") or ())
                   if any(k == mk and re.search(rx, n) for mk, rx in c.markers)]
            dep = ON if hit else OFF
            why = f"{app['name']}: {hit[0]}" if hit else f"{app['name']} deploys none of its workloads"
        agree = conf is None or dep == UNKNOWN or (conf is True) == (dep == ON)
        rows.append({"key": c.key, "name": c.name, "what": c.what, "components": c.components,
                     "stability": c.stability,
                     "configured": None if conf is None else (ON if conf else OFF),
                     "deployed": dep, "evidence": why, "agree": agree,
                     # the owning layer's application, for "Turning on" (applying.py); None: nothing to go by
                     "app": app if app is not None and app["name"] not in stale_names else None})
    return rows
