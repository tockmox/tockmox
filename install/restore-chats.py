#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bring a bundle of chats from the nightly backup back to a console.

  restore-chats.py --bundle FILE --manifest FILE [--identity AGE_KEY_FILE] --check
  restore-chats.py --bundle FILE --manifest FILE [--identity AGE_KEY_FILE] --context CONTEXT

--check opens the bundle on this machine, checks every file in it, says what it holds and
changes nothing. Run it on a schedule of your own: a bundle nobody has opened is a hope.

--context does the same, then puts the copy of the database and the uploaded files on the
running console's volume. It replaces nothing. The console goes on with the database it has
until you commit the block this prints, which has the console's own init container put the
copy in place (docs/operations/backup-restore.md, "The nightly backup of the chats").

Needs python3, age for an encrypted bundle, and kubectl for --context. Standard library only.
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
SHARED = os.path.join(HERE, "..", "charts", "tockmox-ai", "files", "chats-export", "bundle.py")
CONSOLE_DB = os.path.join(HERE, "..", "charts", "tockmox-ai", "files", "console-db", "console_db.py")

# Runs inside the console's pod, with the checked files as a tar archive on stdin. Two passes over
# the names: nothing is moved into place until every file has arrived whole.
PLACE = r'''
import hashlib, os, shutil, sys, tarfile
need = int(sys.argv[1])
os.umask(0o077)
data = os.path.realpath(os.environ.get("DATA_DIR") or "/app/backend/data")
work = os.path.join(data, "chats-restore-work")
def stop(m):
    shutil.rmtree(work, ignore_errors=True)
    print("restore chats: " + m); sys.exit(1)
def digest(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
shutil.rmtree(work, ignore_errors=True)
free = shutil.disk_usage(data).free
if free < need: stop("the volume has %d MiB free and this needs %d MiB. Nothing was placed." % (free >> 20, need >> 20))
names, ended = [], False
try:
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as tar:
        for m in tar:
            if m.name == "end": ended = True; continue
            if not m.isreg() or m.name.split("/")[0] not in ("pre-upgrade", "uploads") or ".." in m.name.split("/"): stop("unexpected path")
            p = os.path.join(work, m.name); os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f: shutil.copyfileobj(tar.extractfile(m), f, 1 << 20)
            names.append(m.name)
except (OSError, tarfile.TarError) as e: stop("%s: %s" % (type(e).__name__, e))
if not ended: stop("the files did not all arrive. Nothing was placed.")
todo = []
for n in names:
    there = os.path.join(data, n)
    if n == "pre-upgrade/console_db.py" or not os.path.lexists(there): todo.append(n)
    elif digest(there) != digest(os.path.join(work, n)): stop("the console already has a different file at %s. Nothing was placed." % n)
for n in todo:
    there = os.path.join(data, n); os.makedirs(os.path.dirname(there), exist_ok=True)
    os.replace(os.path.join(work, n), there)
shutil.rmtree(work, ignore_errors=True)
print("restore chats: placed %d of %d files; the others were there already" % (len(todo), len(names)))
'''


def stop(message):
    print("restore chats: " + message, file=sys.stderr)
    sys.exit(1)


def shared():
    spec = importlib.util.spec_from_file_location("bundle", SHARED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def version(text):
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(n) for n in m.groups()) if m else None


def place(args, inner, folder):
    kubectl = ["kubectl", "--context", args.context, "-n", args.namespace]
    answer = subprocess.run(kubectl + ["get", "pod", args.pod, "-o", "json"], capture_output=True, text=True)
    if answer.returncode:
        stop("cannot read the console's pod %s: %s" % (args.pod, answer.stderr.strip()))
    images = [c["image"] for c in json.loads(answer.stdout)["spec"]["containers"] if c["name"] == args.container]
    runs = images[0].split("@")[0].rsplit(":", 1)[-1] if images else ""
    have, want = version(runs), version(inner["contents"]["consoleVersion"])
    if not have or not want or have < want:
        stop("the bundle comes from console %s and this one runs %s. A console cannot read a newer one's database: install that version or a later one first."
             % (inner["contents"]["consoleVersion"], runs or "an unknown version"))
    if not args.yes:
        print("\nThis writes %d files to the console in context %s. It replaces nothing." % (len(inner["files"]), args.context))
        if input("Type the context's name to go on: ") != args.context:
            stop("not confirmed. Nothing was changed.")
    need = sum(f["bytes"] for f in inner["files"].values()) + 64 * 1024 * 1024
    run = subprocess.Popen(kubectl + ["exec", "-i", args.pod, "-c", args.container, "--", "python3", "-c", PLACE, str(need)],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=False)
    try:
        with tarfile.open(fileobj=run.stdin, mode="w|") as tar:
            for name in inner["files"]:
                # The restore script is this checkout's, not the one in the bundle: whoever can write to a
                # store must not choose what runs beside the chats.
                tar.add(CONSOLE_DB if name == "pre-upgrade/console_db.py" else os.path.join(folder, name), name, recursive=False)
            tar.addfile(tarfile.TarInfo("end"))
        run.stdin.close()
    except BrokenPipeError:
        pass  # the pod stopped reading: what it says is below
    said = run.stdout.read().decode(errors="replace").strip()
    print(said)
    if run.wait() or "restore chats: placed" not in said:
        stop("the console's pod did not take the files. Its database was not touched.")
    print("""
Nothing has changed for the console yet. To put the copy into service, commit this to your
site repository (site/values/ai.yaml, merged into the blocks you have), then follow "Restore
the console's database" in docs/operations/backup-restore.md from step 3:

open-webui:
  copyAppData:
    command: ["python3", "/tmp/app-data/pre-upgrade/console_db.py"]
    args: ["restore", "%s"]
""" % inner["database"])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bundle", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--identity", help="the age private key file")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true")
    what.add_argument("--context", help="the kubectl context of the cluster to restore to")
    p.add_argument("--namespace", default="tockmox-ai")
    p.add_argument("--pod", default="tockmox-ai-open-webui-0")
    p.add_argument("--container", default="open-webui")
    p.add_argument("--yes", action="store_true", help="do not ask for the context's name")
    args = p.parse_args()
    lib = shared()
    # The chats lie here in the clear while this runs: a private directory, removed at the end.
    with tempfile.TemporaryDirectory(prefix="restore-chats-") as folder:
        try:
            inner = lib.open_bundle(args.bundle, args.manifest, args.identity, folder)
            if inner["kind"] != "chats":
                stop("this bundle holds a database (%s), not the chats." % inner["kind"])
            held = inner["contents"]
            print("restore chats: the bundle is whole. Made %s by console %s: %d chats, %d accounts, %d uploaded files."
                  % (inner["created"], held["consoleVersion"], held["chats"], held["accounts"], held["uploads"]))
            if args.context:
                place(args, inner, folder)
        except (OSError, EOFError, ValueError, KeyError, tarfile.TarError) as error:
            stop("%s" % error)


if __name__ == "__main__":
    main()
