#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The images a running cluster pulled, as a lock, and the lock's diff against images.txt.

    python3 tools/images_lock.py write --pods FILE --out FILE   the lock from a saved pod list
    python3 tools/images_lock.py diff --list FILE --lock FILE   the lock against images.txt

WHY. images.txt is a grep for `image:` over the renders. It misses what a controller pulls on its own,
such as a database operator's PostgreSQL image or a storage engine's images. A running pod carries the
resolved digest of each container that ran, in status.containerStatuses[].imageID. The pod list is
saved with `kubectl get pods -A -o json` from the cluster at a tag.

WHAT WRITE DOES. For each running container, and each init container that is running (a sidecar) or exited 0, it pairs the spec
image with the imageID of the same container name, and writes `<reference>@sha256:<64 hex>`, sorted and
distinct. If a container's imageID has no sha256, it prints the namespace, pod and container, exits 1
and writes nothing.

WHAT DIFF DOES. It compares name and tag, after docker.io/ and library/ are added where missing. It
prints each line that is on one side only, and exits 1 if there is any.

Exit 0 clean; 1 a difference, or a container with no digest; 2 bad input.
"""
import argparse
import json
import re
import sys

DIGEST = re.compile(r"sha256:[0-9a-f]{64}$")


def is_running(state):
    return "running" in state


def exited_zero(state):
    return state.get("terminated", {}).get("exitCode") == 0


def running_or_exited_zero(state):
    # A sidecar is an init container with restartPolicy Always, so it is still running while the pod runs.
    return is_running(state) or exited_zero(state)


# The spec key, the status key, and the test that a container status counts as having run.
RAN = (
    ("containers", "containerStatuses", is_running),
    ("initContainers", "initContainerStatuses", running_or_exited_zero),
)


def ran_containers(pod):
    # (container name, spec image, imageID) for each container that ran in this pod.
    spec = pod.get("spec", {})
    status = pod.get("status", {})
    for spec_key, status_key, ran in RAN:
        images = {c["name"]: c.get("image", "") for c in spec.get(spec_key, [])}
        for s in status.get(status_key, []):
            if ran(s.get("state", {})):
                yield s["name"], images.get(s["name"], s.get("image", "")), s.get("imageID", "")


def load_items(path):
    with open(path) as f:
        doc = json.load(f)
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        raise ValueError(f"{path} is not a pod list (no items)")
    return doc["items"]


def write(args):
    lines = set()
    missing = []
    for pod in load_items(args.pods):
        meta = pod.get("metadata", {})
        for name, image, image_id in ran_containers(pod):
            digest = DIGEST.search(image_id)
            if digest is None:
                missing.append((meta.get("namespace", ""), meta.get("name", ""), name))
                continue
            lines.add(f"{image.split('@', 1)[0]}@{digest.group(0)}")
    if missing:
        for namespace, pod, container in missing:
            print(f"no sha256 in imageID: namespace {namespace} pod {pod} container {container}", file=sys.stderr)
        return 1
    with open(args.out, "w") as f:
        f.write("".join(line + "\n" for line in sorted(lines)))
    return 0


def canonical(ref):
    # The name and the tag, with docker.io/ and library/ added where a reference leaves them out.
    ref = ref.split("@", 1)[0]
    head, slash, last = ref.rpartition("/")
    name, _, tag = last.partition(":")
    parts = (head + "/" + name if slash else name).split("/")
    if "." not in parts[0] and ":" not in parts[0] and parts[0] != "localhost":
        parts.insert(0, "docker.io")
    if parts[0] == "docker.io" and len(parts) == 2:
        parts.insert(1, "library")
    return "/".join(parts), tag


def references(path):
    # canonical name and tag -> the reference as the file spells it, without its digest.
    refs = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            refs[canonical(line)] = line.split("@", 1)[0]
    return refs


def diff(args):
    listed = references(args.list)
    locked = references(args.lock)
    only_list = [listed[key] for key in sorted(set(listed) - set(locked))]
    only_lock = [locked[key] for key in sorted(set(locked) - set(listed))]
    for ref in only_list:
        print(f"only in list: {ref}")
    for ref in only_lock:
        print(f"only in lock: {ref}")
    return 1 if only_list or only_lock else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write an image lock from a pod list, or diff it against images.txt.")
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("write", help="write the lock from a saved pod list")
    w.add_argument("--pods", required=True, help="kubectl get pods -A -o json, saved to a file")
    w.add_argument("--out", required=True, help="the lock file to write")
    d = sub.add_parser("diff", help="compare the lock with images.txt")
    d.add_argument("--list", required=True, help="images.txt")
    d.add_argument("--lock", required=True, help="the lock written by write")
    args = parser.parse_args(argv)
    try:
        return write(args) if args.command == "write" else diff(args)
    except (OSError, ValueError) as e:
        print(f"images_lock: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
