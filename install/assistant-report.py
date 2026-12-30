#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Write one file with the state of the platform, to read first and then hand to an assistant.

    tockmox-install.sh assistant report [--context NAME] [--out FILE]

It runs kubectl twice, both reads, and nothing else: no other command, no network
call, no shell. Python's standard library only.

THE ONE RULE. The file holds no free text from the cluster. Every word in it comes
from assistant-words.json, plus numbers, times and versions of the form v1.2.3 or
v1.2.3-rc4. A string from an answer is never copied: it is looked up, exactly, in a
table of the words file, and anything that is not in the table becomes "not known"
or a count. Nothing here searches for secrets and covers them, because that is a
list of what somebody thought of; a closed list of what may be said has no such gap.
A name an assistant could read as an instruction (an application called "ignore
your rules") is shown as APP-1 in the file, and its real name only on the screen.

A source that fails, is slow, is empty, is not JSON or has an unexpected shape reads
"not known", the file is still written and the exit is 0. Not able to write: exit 1.
"""
import calendar
import json
import os
import re
import stat
import subprocess
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
WORDS_FILE = os.path.join(HERE, "assistant-words.json")
DEFAULT_OUT = "tockmox-report.md"
STALE_AFTER_S = 600.0  # the console's rule, stale_after_s in tockmox-ui/app/sources.py
LAYER_PATH = "charts/tockmox-"  # tockmox_layers in tockmox-ui/app/sources.py
REQUEST_TIMEOUT = "--request-timeout=20s"
# Time limit of the whole kubectl call, a little more than its own request timeout.
# The variable is for the tests, which cannot wait half a minute for a slow answer.
DEFAULT_LIMIT_S = 30.0

APPS_CALL = ["get", "applications.argoproj.io", "-A", "-o", "json"]
NODES_CALL = ["get", "nodes", "-o", "json"]

TAG_RE = re.compile(r"^v[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(-rc[0-9]{1,3})?$")
COMMIT_RE = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})$")
KUBE_RE = re.compile(r"^v([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})(?:[+-]|$)")
TIME_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?Z$")
PRODUCT_APP_RE = re.compile(r"^apps/([a-z0-9-]+)/chart$")

USAGE = """\
Usage: tockmox-install.sh assistant report [--context NAME] [--out FILE]

Writes one file (default: ./tockmox-report.md) with the version, the state of each
part and the machines, in words from a fixed list. Read it first, then give it to
any assistant. It holds nothing the cluster wrote, no names, addresses or settings.

It runs two kubectl reads (applications and nodes), sends nothing anywhere and
changes nothing in the cluster. Alerts, backups and free space are not checked yet.
An existing file is replaced only when an earlier report wrote it.
"""


class Words:
    def __init__(self, path=WORDS_FILE):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.marker = data["marker"]
        self.text = data["text"]
        self.layers = data["layers"]
        self.other_layer = data["other_layer"]
        self.installer = data["installer"]
        self.apps = data["apps"]
        self.sync = data["sync"]
        self.health = data["health"]


def lookup(table, key):
    """An exact lookup of a string from the cluster. Anything else is None."""
    if isinstance(key, str) and key in table:
        return table[key]
    return None


def dig(obj, *keys):
    for k in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj


def clean(name):
    """A name for the screen only: no control or format characters."""
    if not isinstance(name, str):
        return ""
    return "".join(c for c in name if not unicodedata.category(c).startswith("C"))[:80]


def parse_time(s):
    if not isinstance(s, str) or not TIME_RE.match(s):
        return None
    try:
        return float(calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")))
    except (ValueError, OverflowError):
        return None


def usable(doc):
    """The items of an answer, or None when it is not the list this program expects or has nothing in it."""
    items = doc.get("items") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not items:
        return None
    if not all(isinstance(i, dict) and isinstance(i.get("metadata"), dict) for i in items):
        return None
    return items


def norm_repo(u):
    if not isinstance(u, str):
        return None
    u = u.rstrip("/")
    return (u[:-4] if u.endswith(".git") else u).lower()


def sources_of(app):
    spec = app.get("spec")
    srcs = dig(spec, "sources")
    if not isinstance(srcs, list):
        srcs = [dig(spec, "source")]
    return [s for s in srcs if isinstance(s, dict)]


def source_path(src):
    p = src.get("path")
    return p.strip("/") if isinstance(p, str) else ""


def kind_of_revision(rev):
    """('tag', v1.2.3) | ('commit',) | ('branch',) | None when there is no word at all."""
    if not isinstance(rev, str) or not rev:
        return None
    if TAG_RE.match(rev):
        return ("tag", rev)
    if COMMIT_RE.match(rev):
        return ("commit",)
    return ("branch",)


def verdict_of(pairs):
    """pairs: (raw word, the one word that is good, table). wrong beats not known beats good."""
    unknown = False
    for raw, good, table in pairs:
        if lookup(table, raw) is None:
            unknown = True
        elif raw != good:
            return "wrong"
    return "unknown" if unknown else "good"


def app_state(app, now, W):
    """(sync text, health text, verdict). Not fresh, or a word not on the list: not known."""
    st = app.get("status")
    when = parse_time(dig(st, "reconciledAt"))
    if when is None or when > now or now - when > STALE_AFTER_S:
        return None, None, "unknown"
    sync, health = dig(st, "sync", "status"), dig(st, "health", "status")
    unk = W.text["unknown"]
    return (lookup(W.sync, sync) or unk, lookup(W.health, health) or unk,
            verdict_of([(sync, "Synced", W.sync), (health, "Healthy", W.health)]))


def state_line(template, label, state, W, **kw):
    sync, health, _ = state
    if sync is None:
        return "- %s: %s" % (label, W.text["unknown"])
    return "- " + template.format(sync=sync, health=health, **kw)


def version_line(entries, W):
    """-> (line, verdict). entries: the targetRevision of each Tockmox layer's source."""
    kinds = [kind_of_revision(r) for r in entries]
    if not kinds or None in kinds:
        return W.text["version"].format(value=W.text["unknown"]), "unknown"
    if len(set(kinds)) == 1:
        k = kinds[0]
        value = k[1] if k[0] == "tag" else W.text["between"] if k[0] == "commit" else W.text["branch"]
        return W.text["version"].format(value=value), "good"
    parts = []
    for k in sorted(set(kinds)):
        n = kinds.count(k)
        if k[0] == "tag":
            parts.append(W.text["mixed_tag"].format(n=n, tag=k[1]))
        elif k[0] == "commit":
            parts.append(W.text["mixed_between"].format(n=n))
        else:
            parts.append(W.text["mixed_branch"].format(n=n))
    return W.text["version"].format(value=W.text["mixed"] + ". " + ". ".join(parts)), "good"


def read_apps(items, now, W):
    """-> (version line, part lines, turned-on lines, verdicts, [(APP-n, name)])"""
    layers, others = [], []
    for app in items:
        src = next((s for s in sources_of(app) if source_path(s).startswith(LAYER_PATH)), None)
        (layers if src else others).append((app, src))
    layers.sort(key=lambda t: source_path(t[1]))
    version, vv = version_line([s.get("targetRevision") for _, s in layers], W)
    verdicts, lines, on, names = [vv], [], [], []
    for app, src in layers:
        suffix = source_path(src)[len(LAYER_PATH):]
        word = lookup(W.layers, suffix)
        st = app_state(app, now, W)
        verdicts.append(st[2])
        lines.append(state_line(W.text["part"], word or W.other_layer, st, W, name=word or W.other_layer))
        if word:
            if word not in on:
                on.append(word)
    unnamed_layers = sum(1 for a, s in layers if lookup(W.layers, source_path(s)[len(LAYER_PATH):]) is None)
    turned_on = ["- " + w for w in on]
    if unnamed_layers:
        turned_on.append("- " + W.text["other_layers"].format(n=unnamed_layers))
    layer_repos = {norm_repo(s.get("repoURL")) for _, s in layers} - {None}
    n = 0
    for app, _ in others:
        st = app_state(app, now, W)
        verdicts.append(st[2])
        meta_name = dig(app, "metadata", "name")
        tm_name = lookup(W.installer, meta_name)
        shipped = next((lookup(W.apps, m.group(1)) for s in sources_of(app)
                        for m in [PRODUCT_APP_RE.match(source_path(s))]
                        if m and norm_repo(s.get("repoURL")) in layer_repos), None)
        if tm_name:
            lines.append(state_line(W.text["part"], tm_name, st, W, name=tm_name))
        elif shipped:
            lines.append(state_line(W.text["named_app"], shipped, st, W, name=shipped))
        else:
            n += 1
            lines.append(state_line(W.text["app"], "APP-%d" % n, st, W, n=n))
            names.append(("APP-%d" % n, clean(meta_name)))
    return version, lines, turned_on, verdicts, names


def condition(node, kind):
    for c in dig(node, "status", "conditions") or []:
        if isinstance(c, dict) and c.get("type") == kind:
            return c.get("status")
    return None


def machine_line(n, node, W):
    t, verdicts = W.text, []
    ready = condition(node, "Ready")
    if ready == "True":
        r = t["ready"]; verdicts.append("good")
    elif ready == "False":
        r = t["not_ready"]; verdicts.append("wrong")
    else:
        r = t["unknown"]; verdicts.append("unknown")
    parts = []
    for kind, ok, warn, unk in (("DiskPressure", "disk_ok", "disk_warn", "disk_unknown"),
                                ("MemoryPressure", "memory_ok", "memory_warn", "memory_unknown")):
        s = condition(node, kind)
        parts.append(t[ok] if s == "False" else t[warn] if s == "True" else t[unk])
        verdicts.append("good" if s == "False" else "wrong" if s == "True" else "unknown")
    off = dig(node, "spec", "unschedulable")
    if off is None or off is False:
        work = t["work_yes"]; verdicts.append("good")
    elif off is True:
        work = t["work_no"]; verdicts.append("wrong")
    else:
        work = t["work_unknown"]; verdicts.append("unknown")
    kv = dig(node, "status", "nodeInfo", "kubeletVersion")
    m = KUBE_RE.match(kv) if isinstance(kv, str) else None
    if m:
        kube = t["kube"].format(version="v%s.%s.%s" % m.groups()); verdicts.append("good")
    else:
        kube = t["kube_unknown"]; verdicts.append("unknown")
    line = "- " + t["machine"].format(n=n, ready=r, disk=parts[0], memory=parts[1], work=work, kube=kube)
    return line, verdicts


class Report:
    def __init__(self, text, names, healthy):
        self.text, self.names, self.healthy = text, names, healthy


def build_report(apps_doc, nodes_doc, now, W):
    """The file's text and the screen's names, from two decoded answers (None: a source that gave nothing)."""
    t = W.text
    unk = t["unknown"]
    verdicts, names = [], []
    items = usable(apps_doc)
    if items is None:
        version, parts, on = t["version"].format(value=unk), ["- " + unk], ["- " + unk]
        verdicts.append("unknown")
    else:
        version, parts, on, v, names = read_apps(items, now, W)
        verdicts += v
    nodes = usable(nodes_doc)
    if nodes is None:
        machines = ["- " + unk]
        verdicts.append("unknown")
    else:
        machines = []
        for i, node in enumerate(nodes, 1):
            line, v = machine_line(i, node, W)
            machines.append(line)
            verdicts += v
            names.append(("MACHINE-%d" % i, clean(dig(node, "metadata", "name"))))
    wrong, unknown = verdicts.count("wrong"), verdicts.count("unknown")
    healthy = not wrong and not unknown and items is not None and nodes is not None
    short = t["short_ok"] if healthy else t["short_bad"].format(wrong=wrong, unknown=unknown)
    when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(now))
    out = [W.marker, "", short, t["unchecked"], t["read_first"], "",
           t["version_head"], version, "",
           t["parts_head"]] + parts + ["", t["machines_head"]] + machines + ["", t["on_head"]] + on + \
          ["", t["made"].format(time=when), t["fixed"]]
    return Report("\n".join(out) + "\n", names, healthy)


def limit_s():
    try:
        v = float(os.environ.get("TOCKMOX_ASSISTANT_TIMEOUT", ""))
        return v if v > 0 else DEFAULT_LIMIT_S
    except ValueError:
        return DEFAULT_LIMIT_S


def kubectl(context, call):
    """One read. The decoded answer, or None for any failure: the reason is not kept, it could carry a secret."""
    argv = ["kubectl"] + (["--context=" + context] if context else []) + [REQUEST_TIMEOUT] + call
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=limit_s(), shell=False)
        if done.returncode != 0:
            return None
        return json.loads(done.stdout.decode("utf-8"))
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        return None


def replaceable(path, marker):
    """None when nothing stands in the way, else why. Only a regular file that one of our reports wrote is replaced."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return "it cannot be read"
    if not stat.S_ISREG(st.st_mode):
        return "it is not a regular file"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return "it cannot be read"
    try:
        head = os.read(fd, len(marker.encode("utf-8")))
    finally:
        os.close(fd)
    return None if head == marker.encode("utf-8") else "it is not a report this command wrote"


def write_file(path, text, marker):
    """Temporary file beside it, mode 0600, then rename. Returns an error text or None."""
    why = replaceable(path, marker)
    if why:
        return "will not replace %s: %s. Nothing was changed. Use --out to name another file." % (path, why)
    folder, base = os.path.split(os.path.abspath(path))
    tmp = os.path.join(folder, ".%s.%d.tmp" % (base, os.getpid()))
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        why = replaceable(path, marker)
        if why:
            os.unlink(tmp)
            return "will not replace %s: %s. Nothing was changed." % (path, why)
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return "could not write %s: %s" % (path, e.strerror or "error")
    return None


def parse(argv):
    """-> (context, out) or an exit code after help or a refusal."""
    if not argv or argv[0] in ("-h", "--help"):
        sys.stdout.write(USAGE)
        return 0
    if argv[0] != "report":
        sys.stderr.write("assistant: unknown word. Only 'report' is available.\n" + USAGE)
        return 2
    context, out, rest = None, DEFAULT_OUT, argv[1:]
    while rest:
        a = rest.pop(0)
        if a in ("-h", "--help"):
            sys.stdout.write(USAGE)
            return 0
        key, eq, val = a.partition("=")
        if key in ("--context", "--out"):
            if not eq:
                if not rest:
                    sys.stderr.write("assistant report: %s needs a value.\n" % key)
                    return 2
                val = rest.pop(0)
            if not val or (key == "--context" and val.startswith("-")):
                sys.stderr.write("assistant report: %s needs a usable value.\n" % key)
                return 2
            if key == "--context":
                context = val
            else:
                out = val
        else:
            sys.stderr.write("assistant report: unknown option.\n" + USAGE)
            return 2
    return context, out


def main(argv):
    got = parse(argv)
    if isinstance(got, int):
        return got
    context, out = got
    try:
        W = Words()
    except (OSError, ValueError, KeyError) as e:
        sys.stderr.write("assistant report: the words file is missing or broken (%s).\n" % type(e).__name__)
        return 1
    apps, nodes = kubectl(context, APPS_CALL), kubectl(context, NODES_CALL)
    try:
        report = build_report(apps, nodes, time.time(), W)
    except Exception:  # an answer this reader did not expect is a source that said nothing
        report = build_report(None, None, time.time(), W)
    err = write_file(out, report.text, W.marker)
    if err:
        sys.stderr.write("assistant report: %s\n" % err)
        return 1
    # The screen only: which name is APP-1 and MACHINE-1. Never in the file.
    print("Wrote %s" % out)
    print(report.text.splitlines()[2])
    for label, name in report.names:
        print("  %s is %s" % (label, name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
