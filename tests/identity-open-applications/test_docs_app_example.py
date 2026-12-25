# SPDX-License-Identifier: Apache-2.0
"""The worked example in docs/administration/adding-an-application.md leaves no warning on the console's Status page.

Two warnings came from following it: a database with no scrape target (TockmoxCNPGScrapeTargetAbsent looks for the
job `<namespace>/<Cluster name>`, so the PodMonitor must carry the Cluster's name), and an application with no group
bound to it. test_docs_blueprints.py holds the bindings; this file holds the rest of the example together."""
import os
import re

import yaml

from test_docs_blueprints import L

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAGE = "docs/administration/adding-an-application.md"


def objects(text):
    out = []
    for b in re.findall(r"```yaml\n(.*?)```", text, re.S):
        out += [d for d in yaml.load_all(b, Loader=L) if isinstance(d, dict) and d.get("kind")]
    return out


def page():
    return open(os.path.join(ROOT, PAGE)).read()


def key(o):
    return (o["metadata"]["namespace"], o["metadata"]["name"])


def unwatched(objs):
    """Clusters with no PodMonitor of their name that selects their instances on the metrics port."""
    good = {key(o) for o in objs if o["kind"] == "PodMonitor"
            and o["spec"]["selector"]["matchLabels"].get("cnpg.io/cluster") == o["metadata"]["name"]
            and any(e.get("port") == "metrics" for e in o["spec"]["podMetricsEndpoints"])}
    return sorted({key(o) for o in objs if o["kind"] == "Cluster"} - good)


def test_every_database_in_the_example_has_a_podmonitor_with_its_name():
    objs = objects(page())
    assert any(o["kind"] == "Cluster" for o in objs)
    assert unwatched(objs) == []


def test_prometheus_is_let_in_to_every_pod_of_a_namespace_that_denies_by_default():
    objs = objects(page())
    for ns in {key(o)[0] for o in objs if o["kind"] == "PodMonitor"}:
        pol = {o["metadata"]["name"]: o["spec"] for o in objs if o["kind"] == "NetworkPolicy" and key(o)[0] == ns}
        assert pol["default-deny-ingress"]["podSelector"] == {}
        scrape = pol["allow-prometheus-scrape"]
        assert scrape["podSelector"] == {} and all("ports" not in rule for rule in scrape["ingress"])


def test_the_monitors_are_in_the_section_a_site_without_observability_skips():
    sections = re.split(r"(?m)^## ", page())
    for s in sections:
        if any(o["kind"] in ("ServiceMonitor", "PodMonitor") for o in objects(s)):
            assert "**Skip this section if your site declines observability**" in s, s.splitlines()[0]


def test_the_blueprint_is_whole_and_the_open_choice_names_its_slug():
    maps = [o for o in objects(page()) if o["kind"] == "ConfigMap"]
    es = [e for m in maps for body in m["data"].values() for e in (yaml.load(body, Loader=L) or {}).get("entries") or []]
    apps = [e for e in es if e["model"] == "authentik_core.application"]
    provs = {e["id"]: e for e in es if e["model"] == "authentik_providers_oauth2.oauth2provider"}
    assert len(apps) == 1
    prov = provs[apps[0]["attrs"]["provider"][1]]
    assert prov["attrs"]["grant_types"] == ["authorization_code", "refresh_token"]
    bound = {e["identifiers"]["name"] for e in es if e["model"] == "authentik_core.group"}
    assert bound == {"tockmox-admins", "tockmox-users"}
    said = [yaml.load(b, Loader=L) for b in re.findall(r"```yaml\n(.*?)```", page(), re.S) if "everyone:" in b]
    assert [d["sso"]["access"]["everyone"] for d in said] == [[apps[0]["identifiers"]["slug"]]]


def test_the_check_goes_red_on_a_missing_and_on_a_misnamed_podmonitor():
    c = {"kind": "Cluster", "metadata": {"namespace": "n", "name": "db"}}

    def pm(name, cluster):
        return {"kind": "PodMonitor", "metadata": {"namespace": "n", "name": name},
                "spec": {"selector": {"matchLabels": {"cnpg.io/cluster": cluster}}, "podMetricsEndpoints": [{"port": "metrics"}]}}

    assert unwatched([c]) == [("n", "db")]
    assert unwatched([c, pm("db-metrics", "db")]) == [("n", "db")]
    assert unwatched([c, pm("db", "other")]) == [("n", "db")]
    assert unwatched([c, pm("db", "db")]) == []
