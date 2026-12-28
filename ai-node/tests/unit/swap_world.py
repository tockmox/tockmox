# SPDX-License-Identifier: Apache-2.0
"""A node in a temporary directory, for the tests of the swap window (test_swap.py).

The real scripts run, tick by tick, against stand-ins for launchctl, curl, sysctl, vm_stat, lsof, date and sleep that
share one small world: which jobs are loaded, what the clock says, which engine is sick. Time passes only when the
test or a stand-in's `sleep` says so. A fault can be planted at the Nth command a tick runs, so "it dies anywhere"
is a loop over N and not a guess. It is a model of launchd, not launchd: what only a Mac can show is listed in
ai-node/README.md.
"""
import atexit
import copy
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
AI = os.path.dirname(os.path.dirname(HERE))
SPEC = importlib.util.spec_from_file_location("tockmox_filters", os.path.join(AI, "playbooks/filter_plugins/tockmox.py"))
FILTERS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FILTERS)

PREFIX = "com.example.ai-node"
BIG, SMALL, CAND = PREFIX + ".mlx-lm-8083", PREFIX + ".mlx-lm-8080", PREFIX + ".omlx-8084"
BIN = os.environ.get("TOCKMOX_SWAP_BIN") or os.path.join(AI, "bin")     # swap_mutations.py points it at a broken copy
T0 = 1799100000                 # any evening
REV = "ab" * 20
PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>%s</string>
</dict>
</plist>
"""

STUB = r'''#!/bin/bash
# One stand-in for every command, by the name it is called under. W is the world.
me="${0##*/}"
n=$(( $(cat "$W/calls" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$W/calls"
if [ -e "$W/fault" ]; then
  read -r at how < "$W/fault"
  if [ "$n" = "$at" ]; then rm -f "$W/fault"; echo "$me $*" > "$W/struck"
    case "$how" in full) mkdir -p "$TOCKMOX_ROOT/var/swap/state.json.new" ;; *) echo "$how" > "$W/died"; kill -9 -- "-$PG" ;; esac
  fi
fi
clock() { cat "$W/clock"; }
pass() { echo $(( $(clock) + $1 )) > "$W/clock"; }
up() { # label: loaded and past its loading time
  [ -e "$W/loaded/$1" ] || return 1
  if [ -e "$W/waiting/$1" ]; then      # start-when-firewalled: not started until the mark is this boot's
    marked || return 1
    rm -f "$W/waiting/$1"; read -r p _ < "$W/loaded/$1"; echo "$p $(clock)" > "$W/loaded/$1"
  fi
  read -r _ since < "$W/loaded/$1"
  [ $(( $(clock) - since )) -ge "$(cat "$W/slow/$1" 2>/dev/null || echo 20)" ] && [ ! -e "$W/sick/$1" ]
}
marked() { [ "$(cat "$W/marker" 2>/dev/null)" = "{ sec = $(cat "$W/boottime"), usec = 0 }" ]; }
gate() { marked || : > "$W/waiting/$1"; }
case "$me" in
pf-load.sh) [ "$1" = --mark ] || exit 9; echo mark >> "$W/marks"
  [ -e "$W/pf-off" ] && { rm -f "$W/marker"; exit 1; }; echo "{ sec = $(cat "$W/boottime"), usec = 0 }" > "$W/marker" ;;
date) case "$*" in +%s) clock ;; *) echo "t$(clock)" ;; esac ;;
sleep) pass "$1" ;;
sync) ;;
launchctl)
  echo "$*" >> "$W/launchctl.log"
  verb="$1"; l="${2#system/}"
  case "$verb" in
    print) [ -e "$W/loaded/$l" ] || exit 113; read -r p _ < "$W/loaded/$l"; printf '%s = {\n\tpid = %s\n}\n' "$l" "$p" ;;
    bootstrap) l="$(sed -n 's/.*<string>\(.*\)<\/string>.*/\1/p' "$3" 2>/dev/null | head -1)"
      [ -n "$l" ] && [ ! -e "$W/loaded/$l" ] && [ ! -e "$W/refuse/$l" ] || exit 5
      p=$(( $(cat "$W/pid" 2>/dev/null || echo 500) + 1 )); echo "$p" > "$W/pid"
      echo "$p $(clock)" > "$W/loaded/$l"; gate "$l"
      echo "$(clock) up $l" >> "$W/events" ;;
    bootout) [ -e "$W/loaded/$l" ] || exit 113; pass 2; [ -e "$W/stubborn/$l" ] && exit 0; rm -f "$W/loaded/$l"; echo "$(clock) down $l" >> "$W/events" ;;
    kill) l="${3#system/}"; [ -e "$W/immortal/$l" ] || { rm -f "$W/loaded/$l"; echo "$(clock) killed $l" >> "$W/events"; } ;;
    kickstart) l="${3#system/}"; [ -e "$W/loaded/$l" ] || exit 113; rm -f "$W/sick/$l"; echo "1 $(clock)" > "$W/loaded/$l"; gate "$l"; echo "$(clock) kick $l" >> "$W/events" ;;
  esac ;;
curl)
  for u in "$@"; do :; done
  p="${u#http://127.0.0.1:}"; p="${p%%/*}"; l="$(cat "$W/ports/$p" 2>/dev/null)"
  case "$*" in
    */chat/completions*) if up "$l"; then echo '{"choices": [{}]}'; echo '"POST /v1/chat/completions HTTP/1.1" 200' >> "$TOCKMOX_ROOT/log/${l##*.}.log"; else pass 5; exit 7; fi ;;
    *) if up "$l"; then printf 200; else printf 000; exit 7; fi ;;
  esac ;;
sysctl)
  case "$2" in
    kern.bootsessionuuid) [ -e "$W/no-uuid" ] && exit 1; echo "BOOT-$(cat "$W/boot")" ;;
    kern.boottime) echo "{ sec = $(cat "$W/boottime"), usec = 0 } Thu Jan  1 00:00:00 2027" ;;
    hw.memsize) echo 274877906944 ;;
    vm.swapusage) [ -e "$W/no-memory" ] || echo "total = 4096.00M  used = $(cat "$W/swap").00M  free = 1.00M  (encrypted)" ;;
  esac ;;
vm_stat)
  used="$(cat "$W/mem/base")"
  for f in "$W"/loaded/*; do m="$(cat "$W/mem/${f##*/}" 2>/dev/null)"; used=$((used + ${m:-0})); done
  echo "Mach Virtual Memory Statistics: (page size of 16384 bytes)"
  printf 'Pages free: 1000.\nPages active: 5000.\nPages inactive: 3000.\nPages speculative: 1000.\nPages throttled: 0.\nPages wired down: %s.\n' $((used * 64))
  printf 'Pages purgeable: 2000.\nFile-backed pages: 7000.\nPages occupied by compressor: 0.\n' ;;
lsof) for a in "$@"; do case "$a" in -iTCP:*) p="${a#-iTCP:}" ;; esac; done
  [ -e "$W/connected/$p" ] && echo "python 1 x 5u IPv4 0x0 0t0 TCP 127.0.0.1:$p->127.0.0.1:50000 (ESTABLISHED)"; exit 0 ;;
esac
'''


class World:
    """One node with a big live engine (8083), a small one (8080) and a booked candidate on 8084."""

    def __init__(self, minutes=45, restore=15, idle=20, opening=8 * 3600):
        self.dir = tempfile.mkdtemp()
        self.root, self.ld = os.path.join(self.dir, "root"), os.path.join(self.dir, "ld")
        for d in ("root/etc/swap", "root/var", "root/textfile", "root/log", "ld", "bin", "loaded", "mem", "slow", "sick", "ports",
                  "refuse", "waiting", "stubborn", "immortal", "connected"):
            os.makedirs(os.path.join(self.dir, d))
        for c in ("date", "sleep", "sync", "launchctl", "curl", "sysctl", "vm_stat", "lsof", "pf-load.sh"):
            self.put("bin/" + c, STUB, 0o755)
        self.put("clock", T0)
        self.put("boot", 1)
        self.put("boottime", T0 - 86400)
        self.put("marker", "{ sec = %d, usec = 0 }\n" % (T0 - 86400))
        self.put("swap", 0)
        self.put("mem/base", 30 * 1024)
        for label, port, gib in ((BIG, 8083, 70), (SMALL, 8080, 40), (CAND, 8084, 80)):
            self.put("mem/" + label, gib * 1024)
            self.put("ports/%d" % port, label)
        for label in (BIG, SMALL):
            self.put("ld/%s.plist" % label, PLIST % label)
            self.put("loaded/" + label, "100 %d" % (T0 - 86400))
        self.put("root/etc/engines.tsv", "# x\n%s\t8080\t/health\n%s\t8083\t/health\n" % (SMALL, BIG))
        self.put("root/etc/facts.env", "AI_NODE_ID=example-mac\n")

        def inst(iid, engine, port, model):
            return {"id": iid, "engine": engine, "port": port, "gateway": "production", "auth": {"secretRef": None},
                    "models": [{"model": model, "artifact": {"kind": "huggingface", "ref": model, "revision": REV},
                                "aliases": ["a-next"], "contextTokens": None}]}
        self.instances = [inst("mlx-lm-8080", "mlx-lm", 8080, "org/small"), inst("mlx-lm-8083", "mlx-lm", 8083, "org/big")]
        iso = lambda t: subprocess.run(["date", "-u", "-d", "@%d" % t, "+%Y-%m-%dT%H:%M:%SZ"], capture_output=True, text=True).stdout.strip()
        self.start = T0 + 360
        self.end = self.start + 60 + minutes * 60     # it opens on the first tick inside
        self.swap = {"slotPorts": [8084], "limits": {"memoryUsedPercent": 92, "swapUsedGiB": 2, "strikes": 3},
                     "idleCloseMinutes": idle, "restoreMinutes": restore,
                     "window": {"id": "w-20270104-a", "instance": inst("omlx-8084", "omlx", 8084, "org/candidate"),
                                "memoryGuardGiB": 84, "stop": ["mlx-lm-8083"], "maxMinutes": minutes,
                                "openings": [{"notBefore": iso(self.start), "restoredBy": iso(self.start + opening)}]}}
        self.book()
        self.tick_alive = self.watch_alive = self.converge_alive = True
        self.log = ""

    _saved = {}

    @classmethod
    def at(cls, phase):
        """A copy of a node that has just reached a phase. Getting there takes a while, so it is done once."""
        if phase not in cls._saved:
            w = cls()
            if phase == "ready":      # the next tick opens
                w.until(lambda x: x.clock >= x.start)
            else:
                w.to(phase)
            cls._saved[phase] = w
            atexit.register(w.close)
        old = cls._saved[phase]
        w = copy.copy(old)
        w.dir = tempfile.mkdtemp()
        shutil.rmtree(w.dir)
        shutil.copytree(old.dir, w.dir)
        w.root, w.ld, w.log = os.path.join(w.dir, "root"), os.path.join(w.dir, "ld"), ""
        for rel in ("etc/swap/window.json", "var/swap/live.json", "var/swap/state.json"):
            p = os.path.join(w.root, rel)
            if os.path.exists(p):
                with open(p) as f:
                    text = f.read()
                w.put(p, text.replace(old.dir, w.dir))
        return w

    # ---- the node's files

    def path(self, rel):
        return os.path.join(self.dir, rel)

    def put(self, rel, text, mode=0o644):
        with open(self.path(rel), "w") as f:
            f.write(str(text))
        os.chmod(self.path(rel), mode)

    def book(self):
        """What the converge writes for a booking."""
        w = FILTERS.tockmox_swap_window(self.swap, self.instances, PREFIX, self.root, {"mlx-lm": "/health", "omlx": "/health"})
        os.makedirs(w["snapshot"], exist_ok=True)
        os.makedirs(os.path.dirname(w["verified"]), exist_ok=True)
        for rel, text in ((w["verified"], "{}"), (os.path.join(self.root, "etc/swap/candidate.plist"), PLIST % CAND),
                          (os.path.join(self.root, "etc/swap/completed.pattern"), '"POST /v1/[^"]*" 200\n'),
                          (os.path.join(self.root, "etc/swap/window.json"), json.dumps(w, indent=4, sort_keys=True) + "\n")):
            self.put(rel, text)

    def unbook(self):
        os.unlink(self.path("root/etc/swap/window.json"))

    def state(self, key="phase"):
        try:
            with open(self.path("root/var/swap/state.json")) as f:
                return json.load(f)[key]
        except (OSError, ValueError, KeyError):
            return None

    def booking(self, key):
        with open(self.path("root/etc/swap/window.json")) as f:
            return json.load(f)[key]

    def state_text(self):
        with open(self.path("root/var/swap/state.json")) as f:
            return f.read()

    def launchctl(self):
        try:
            with open(self.path("launchctl.log")) as f:
                return f.read()
        except OSError:
            return ""

    def metrics(self):
        with open(self.path("root/textfile/swap.prom")) as f:
            return f.read()

    def loaded(self, label):
        return os.path.exists(self.path("loaded/" + label))

    @property
    def clock(self):
        with open(self.path("clock")) as f:
            return int(f.read())

    # ---- running things

    def run(self, name, *args, fault=None):
        """Run one script. fault=(n, how): at the nth command it runs, kill (it dies there), reboot, or full (from
        then on the state cannot be written)."""
        self.put("calls", 0)
        if fault:
            self.put("fault", "%d %s" % fault)
        env = {"PATH": self.path("bin") + ":/usr/bin:/bin:/usr/sbin:/sbin", "W": self.dir, "TOCKMOX_ROOT": self.root,
               "TOCKMOX_LAUNCHCTL": self.path("bin/launchctl"), "TOCKMOX_LAUNCHD_DIR": self.ld, "TOCKMOX_BOOT_MARKER": self.path("marker"),
               "TOCKMOX_PF_LOAD": self.path("bin/pf-load.sh")}
        p = subprocess.Popen(["/bin/bash", "-c", 'PG=$$; export PG; exec /bin/bash "$@"', "x", os.path.join(BIN, name), *args],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        out, _ = p.communicate(timeout=120)
        self.log += out
        if os.path.exists(self.path("fault")):
            os.unlink(self.path("fault"))
        if os.path.exists(self.path("died")):
            with open(self.path("died")) as f:
                how = f.read().strip()
            os.unlink(self.path("died"))
            if how == "reboot":
                self.reboot()
        elif p.returncode < 0:
            raise AssertionError("%s was killed by %s" % (name, signal.Signals(-p.returncode)))
        return out

    def calls(self):
        with open(self.path("calls")) as f:
            return int(f.read())

    def reboot(self):
        """Every job ends; launchd loads what is in its start-up folder; the boot's own marks are new."""
        for l in os.listdir(self.path("loaded")):
            os.unlink(self.path("loaded/" + l))
        self.pass_time(90)
        self.put("boot", self.clock)
        self.put("boottime", self.clock)
        self.put("marker", "{ sec = %d, usec = 0 }\n" % self.clock)
        for f in os.listdir(self.ld):
            self.put("loaded/" + f[:-6], "7 %d" % self.clock)

    def pass_time(self, seconds):
        self.put("clock", self.clock + seconds)

    def set_clock(self, by):
        """Somebody, or the time service, sets the clock: this boot's kern.boottime moves with it."""
        self.pass_time(by)
        with open(self.path("boottime")) as f:
            t = int(f.read())
        self.put("boottime", t + by)

    def converge(self):
        """The parts of a converge that matter here, in its order: rescue, hold, start what is wanted and not held."""
        self.run("tockmox-ai-node-swap-rescue", "--rescue")
        held = [x.split("\t")[1] for x in self.run("tockmox-ai-node-swap-rescue", "--held").splitlines() if "\t" in x]
        for f in sorted(os.listdir(self.ld)):
            if f[:-6] not in held and not self.loaded(f[:-6]):
                self.put("loaded/" + f[:-6], "8 %d" % self.clock)
                self.put("events", self.events() + "%d converge-up %s\n" % (self.clock, f[:-6]))

    def events(self):
        try:
            with open(self.path("events")) as f:
                return f.read()
        except OSError:
            return ""

    def step(self, gap=60, fault=None):
        """One minute of the node: the swap job, the engine watch's rescue, and every 15 minutes a converge."""
        before = self.clock
        if self.tick_alive:
            self.run("tockmox-ai-node-swap", fault=fault)
        if self.watch_alive:
            self.run("tockmox-ai-node-swap-rescue", "--rescue")
        if self.converge_alive and (before - T0) // 900 != (self.clock + gap - T0) // 900:
            self.converge()
        self.pass_time(max(0, gap - (self.clock - before)))

    def until(self, cond, limit=120, gap=60):
        for _ in range(limit):
            if cond(self):
                return
            self.step(gap)
        raise AssertionError("it never happened; phase %s\n%s" % (self.state(), self.log[-3000:]))

    def to(self, phase):
        self.until(lambda w: w.state() == phase)

    def whole(self):
        """The property: the live engines are loaded and answering, and the candidate is gone."""
        out = []
        for label in (BIG, SMALL):
            if not self.loaded(label):
                out.append(label + " is not loaded")
            elif os.path.exists(self.path("sick/" + label)):
                out.append(label + " does not answer")
            elif os.path.exists(self.path("waiting/" + label)):
                out.append(label + " waits for the firewall mark")
        if self.loaded(CAND):
            out.append("the candidate is still loaded")
        return out

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)
