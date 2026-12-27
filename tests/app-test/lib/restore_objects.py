#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Turn a live object into the one a restore needs. Object in on stdin, object out on stdout.

    restore_objects.py secrets                                   the Secrets an ObjectStore reads, one a line
    restore_objects.py move NAMESPACE RUN                        the same object, in another namespace
    restore_objects.py cluster NAMESPACE RUN STORE DATABASE OWNER
                                                                 a database cluster that recovers from STORE
"""
import json
import sys

LABEL = "tockmox.io/app-test"
PLUGIN = "barman-cloud.cloudnative-pg.io"


def secret_names(value):
    """Every {name, key} pair in an ObjectStore's spec points at a Secret."""
    if isinstance(value, dict):
        if set(value) == {"name", "key"}:
            return {value["name"]}
        value = list(value.values())
    if isinstance(value, list):
        return set().union(*(secret_names(v) for v in value))
    return set()


def move(obj, namespace, run):
    kept = {k: v for k, v in obj.items() if k not in ("metadata", "status")}
    kept["metadata"] = {"name": obj["metadata"]["name"], "namespace": namespace, "labels": {LABEL: run}}
    return kept


def recovering(live, namespace, run, store, database, owner):
    spec, name = live["spec"], live["metadata"]["name"]
    image = spec.get("imageName") or live.get("status", {}).get("image")
    if not image:
        sys.exit("the live database does not say which image it runs")
    # The folder in the store has the live cluster's name, unless its plugin settings give another.
    server = name
    for plugin in spec.get("plugins", []):
        if plugin.get("name") == PLUGIN:
            server = plugin.get("parameters", {}).get("serverName") or name
    new = {
        "instances": 1,
        "imageName": image,
        "storage": spec["storage"],
        "bootstrap": {"recovery": {"source": "origin", "database": database, "owner": owner}},
        "externalClusters": [{"name": "origin", "plugin": {
            "name": PLUGIN, "parameters": {"barmanObjectName": store, "serverName": server}}}],
    }
    # Recovery refuses settings lower than the ones the backup was made with. No plugins: the copy must not write
    # to the store.
    for key in ("postgresql", "walStorage", "resources"):
        if key in spec:
            new[key] = spec[key]
    return {"apiVersion": live["apiVersion"], "kind": "Cluster", "spec": new,
            "metadata": {"name": name, "namespace": namespace, "labels": {LABEL: run}}}


def main(argv):
    actions = {"secrets": 0, "move": 2, "cluster": 5}
    if not argv or actions.get(argv[0]) != len(argv) - 1:
        sys.exit(__doc__)
    obj = json.load(sys.stdin)
    if argv[0] == "secrets":
        print("\n".join(sorted(secret_names(obj["spec"]))))
    else:
        json.dump((move if argv[0] == "move" else recovering)(obj, *argv[1:]), sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1:])
