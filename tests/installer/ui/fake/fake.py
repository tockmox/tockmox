# SPDX-License-Identifier: Apache-2.0
"""A fake installer command. fake.json in the working directory says what it does.
It records what it was given in calls.jsonl, also there."""
import json
import os
import stat
import subprocess
import sys
import time

args = sys.argv[1:]
try:
    with open("fake.json") as f:
        cfg = json.load(f)
except FileNotFoundError:
    cfg = {}
name = args[0] if args and not args[0].startswith("-") else "site"
mode = cfg.get("mode", "ok")
# "by": {command: [mode, mode, ...]}, one for each call of that command; the last one stays.
if name in cfg.get("by", {}):
    try:
        with open("calls.jsonl") as f:
            before = [json.loads(x)["argv"] for x in f]
    except FileNotFoundError:
        before = []
    seen = sum(1 for a in before if (a[0] if a and not a[0].startswith("-") else "site") == name)
    modes = cfg["by"][name]
    mode = modes[min(seen, len(modes) - 1)]
time.sleep(cfg.get("sleep", 0))

files = {}
for flag in ("--passphrase-file", "--ntfy-password-file"):
    if flag in args:
        path = args[args.index(flag) + 1]
        with open(path) as f:
            files[flag] = {"path": path, "content": f.read(),
                           "mode": stat.S_IMODE(os.stat(path).st_mode)}
if name == "site":
    # The real generator writes one Application for each layer; the page reads whether sign-in is one.
    apps = os.path.join("tockmox-site", "bootstrap", "applications")
    os.makedirs(apps, exist_ok=True)
    if cfg.get("identity", True):
        open(os.path.join(apps, "tockmox-identity.yaml"), "w").close()
if "--backup-out" in args:
    with open(args[args.index("--backup-out") + 1], "a") as f:
        f.write("key backup stand-in\n")
if "--kit-out" in args:
    with open(args[args.index("--kit-out") + 1], "w") as f:
        f.write("recovery kit stand-in\n")
with open("calls.jsonl", "a") as f:
    f.write(json.dumps({"argv": args, "files": files, "pid": os.getpid(), "pgid": os.getpgrp(),
                        "environ": dict(os.environ)}) + "\n")


def line(step, state, message, nxt=None):
    print(json.dumps({"v": 1, "command": name, "step": step, "state": state,
                      "message": message, "next": nxt}), flush=True)


if mode == "ok":
    if "--json" in args:
        print("words for people", file=sys.stderr, flush=True)
        line("check", "ok", "checked")
        line("result", "ok", "done", "next thing")
    else:
        print("plain words", flush=True)
elif mode == "waiting":
    line("wait", "running", "14 of 23 ready")
    line("result", "waiting", "not ready yet", "run it again")
    sys.exit(75)
elif mode == "kit-then-fail":
    # The recovery kit was written and proven; a later part of the script failed.
    print("  ok recovery kit written and opened again with its passphrase: the kit", flush=True)
    sys.exit(1)
elif mode == "no-kit":
    # Failed while writing it: whatever file is there cannot be trusted.
    sys.exit(1)
elif mode == "no-record":
    line("result", "waiting", "no record yet",
         "add one wildcard record on your DNS server: *.int.example.com pointing to 192.0.2.200")
    sys.exit(75)
elif mode == "refused":
    line("check", "refused", "the values file is not the one that was checked")
    line("result", "refused", "the values file is not the one that was checked", "read it and run again")
    sys.exit(1)
elif mode == "no-result":
    line("check", "ok", "checked")
    sys.exit(int(cfg.get("rc", 0)))
elif mode == "bad-exit":
    line("result", "ok", "done")
    sys.exit(1)
elif mode == "fail":
    print("it broke", file=sys.stderr, flush=True)
    sys.exit(1)
elif mode == "leak":
    # Repeats every secret it was given, every way a careless command might.
    for item in files.values():
        secret = item["content"].rstrip("\n")
        print("plain " + secret, flush=True)
        print("err " + secret, file=sys.stderr, flush=True)
        print("quoted " + json.dumps(secret), flush=True)
        sys.stdout.write("split " + secret[:4])
        sys.stdout.flush()
        time.sleep(0.05)
        print(secret[4:], flush=True)
        line(secret, "running", "message " + secret, "next " + secret)
        line("x", secret, "in the state " + secret)
        sys.stdout.write("no newline at the end " + secret)
        sys.stdout.flush()
        sys.stdout.write("\n")
        print("x" * 70000 + secret, flush=True)
        print("y" * (2 * 1024 * 1024) + secret, flush=True)
    for secret in cfg.get("also", []):
        print("also " + secret, flush=True)
    sys.stdout.write("tail " + " ".join(i["content"].rstrip("\n") for i in files.values()))
elif mode == "straddle":
    # The value sits across the point where a reader would cut a line that is too long.
    value = cfg["value"]
    print("z" * (1024 * 1024 - 7) + value + "z" * 200000, flush=True)
    print("after it", flush=True)
    line("result", "ok", "done")
elif mode == "hang":
    # A command with a child of its own, as a shell script has.
    kid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    with open("kid.pid", "w") as f:
        f.write(str(kid.pid))
    print("waiting", flush=True)
    kid.wait()
    sys.exit(0 if kid.returncode == 0 else 130)
elif mode == "leftover":
    # Ends, but leaves a process holding its output open and ignoring Ctrl-C.
    kid = subprocess.Popen([sys.executable, "-c",
                            "import signal, time; signal.signal(signal.SIGINT, signal.SIG_IGN); time.sleep(60)"])
    with open("kid.pid", "w") as f:
        f.write(str(kid.pid))
    print("left one behind", flush=True)
