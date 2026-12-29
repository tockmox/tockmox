#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Supply-chain pins, asserted on the files themselves.
#
#   ./tools/check-action-pins.sh              run the assertions on this tree
#   ./tools/check-action-pins.sh --root DIR   run them on another tree
#   ./tools/check-action-pins.sh --selftest   prove they can go red
#
# P1  Every `uses:` in .github/workflows/*.y*ml is pinned to a full 40 hex
#     commit SHA and carries the tag as a trailing comment
#     (`uses: actions/checkout@<sha> # v4.4.0`), which is the form Renovate's
#     helpers:pinGitHubActionDigests keeps moving. A moving tag such as @v4 can
#     be repointed by whoever controls the action's repository. Local actions
#     (`uses: ./...`) are exempt.
# P2  Every download of a literal http(s) URL with curl or wget, in the
#     workflows, in tools/*.sh and in install/, is (a) written to a file rather
#     than piped into tar, sh, bash or sudo, and (b) followed, within 8 lines of
#     the same file, by a `sha256sum -c` / `shasum -a 256 -c` check. A download
#     that runs before it is verified is the failure this exists for. tools/
#     check-*.sh are not scanned: they hold curl strings as test fixtures.
#     A URL whose host is exactly 127.0.0.1, localhost or [::1] is this machine
#     and not a download. Any other URL in the same command still counts.
# LIMIT: this proves a check is WRITTEN after each download, not that it compares
#     the right hash, and it does not see downloads made by an action's own code
#     (azure/setup-helm fetches helm itself) or by a package manager. The live
#     half is a mutated hash making the CI job fail.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v python3 >/dev/null 2>&1 || { echo "check-action-pins: python3 missing" >&2; echo "SKIPPED: python3 is not on PATH" >&2; exit 2; }
self="$(pwd)/tools/check-action-pins.sh"

scan() {
python3 - "$1" <<'PY'
import sys, re, glob, os
root = sys.argv[1]
bad = 0
def fail(m):
    global bad; print("FAIL " + m); bad += 1
# ---- P1
npin = 0
for f in sorted(glob.glob(root + "/.github/workflows/*.y*ml")):
    for i, line in enumerate(open(f), 1):
        m = re.match(r"^\s*(?:-\s*)?uses:\s*(\S+)(.*)$", line.rstrip("\n"))
        if not m: continue
        ref, rest = m.group(1), m.group(2)
        if ref.startswith("./"): continue
        where = "%s:%d" % (os.path.relpath(f, root), i)
        if not re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", ref):
            fail("P1: %s uses %s, which is not pinned to a full 40 hex commit SHA. Resolve the tag to its commit (the peeled commit for an annotated tag) and write `uses: owner/repo@<sha> # <tag>`" % (where, ref))
        elif not re.match(r"^\s+#\s*v?\d", rest):
            fail("P1: %s pins %s but has no trailing `# <tag>` comment; without it Renovate and a reader cannot tell which release the SHA is" % (where, ref))
        else:
            npin += 1
# ---- P2
files = sorted(glob.glob(root + "/.github/workflows/*.y*ml")) + \
        [f for f in sorted(glob.glob(root + "/tools/*.sh")) if not os.path.basename(f).startswith("check-")] + \
        sorted(p for p in glob.glob(root + "/install/*") if os.path.isfile(p))
URL = re.compile(r"https?://(?!(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?(?:[/\s\"')]|$))")   # not this machine itself
CHK = re.compile(r"sha256sum\s+(-c|--check)\b|shasum\s+-a\s+256\s+(-c|--check)\b")
ndl = 0
for f in files:
    lines = open(f, errors="replace").read().split("\n")
    i = 0
    while i < len(lines):
        raw = lines[i]
        if raw.lstrip().startswith("#") or not re.search(r"\b(curl|wget)\b", raw):
            i += 1; continue
        j = i; stmt = raw
        while stmt.rstrip().endswith("\\") and j + 1 < len(lines):
            j += 1; stmt += "\n" + lines[j]
        if URL.search(stmt):
            ndl += 1
            where = "%s:%d" % (os.path.relpath(f, root), i + 1)
            if re.search(r"\|\s*(sudo\s+)?(tar|sh|bash|zsh|unzip)\b", stmt):
                fail("P2: %s pipes a download straight into a command, so nothing can check it first. Write it to a file, check its sha256, then unpack" % where)
            elif not any(CHK.search(l) for l in lines[j + 1:j + 9]):
                fail("P2: %s downloads a URL with no `sha256sum -c` in the next 8 lines" % where)
        i = j + 1
# ---- P3: a pip install must be hashed (--require-hashes -r <file>). A hard FAIL
# once tools/requirements-policy-gate.txt exists; until then it only prints WARN.
lock_here = os.path.isfile(root + "/tools/requirements-policy-gate.txt")
PIP = re.compile(r"\b(?:python3?\s+-m\s+pip|pip3?)\s+install\b")
npip = 0
for f in files:
    lines = open(f, errors="replace").read().split("\n")
    i = 0
    while i < len(lines):
        raw = lines[i]
        if raw.lstrip().startswith("#") or not PIP.search(raw):
            i += 1; continue
        j = i; stmt = raw
        while stmt.rstrip().endswith("\\") and j + 1 < len(lines):
            j += 1; stmt += "\n" + lines[j]
        npip += 1
        if not (re.search(r"--require-hashes\b", stmt) and re.search(r"(?:^|\s)-r\s*\S+", stmt)):
            where = "%s:%d" % (os.path.relpath(f, root), i + 1)
            msg = "P3: %s runs pip install without `--require-hashes -r <file>`, so PyPI can serve different bytes on any run. Install from a hashed lock file" % where
            if lock_here:
                fail(msg)
            else:
                print("WARN " + msg + " (warning only until tools/requirements-policy-gate.txt exists)")
        i = j + 1
if not bad:
    print("  ok: %d uses: lines are SHA-pinned with a tag comment; %d downloads are written to a file and followed by a sha256 check" % (npin, ndl))
sys.exit(1 if bad else 0)
PY
}

if [ "${1:-}" = "--root" ]; then scan "${2:?--root needs a directory}"; exit $?; fi

if [ "${1:-}" = "--selftest" ]; then
  tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
  SHA=11d5960a326750d5838078e36cf38b85af677262
  mk() { rm -rf "$tmp/t"; mkdir -p "$tmp/t/.github/workflows" "$tmp/t/tools" "$tmp/t/install"; }
  wf() { printf '%s\n' "$1" > "$tmp/t/.github/workflows/w.yaml"; }
  expect() { # name, grep-pattern ('' = must pass)
    local out
    if out=$(bash "$self" --root "$tmp/t" 2>&1); then
      [ -z "$2" ] || { echo "selftest FAIL: $1 passed"; exit 1; }
    else
      [ -n "$2" ] || { echo "selftest FAIL: $1 failed: $out"; exit 1; }
      printf '%s' "$out" | grep -- "$2" >/dev/null || { echo "selftest FAIL: $1: wrong message: $out"; exit 1; }
    fi
    echo "selftest ok: $1"
  }
  GOOD='steps:
  - uses: actions/checkout@'$SHA' # v4.4.0
  - run: |
      curl -fsSL -o t.tar.gz "https://example.com/t.tar.gz"
      echo "abc  t.tar.gz" | sha256sum -c -
      tar -xzf t.tar.gz'
  mk; wf "$GOOD";                                                          expect "a pinned action and a verified download pass" ""
  mk; wf "${GOOD//actions\/checkout@$SHA # v4.4.0/actions/checkout@v4}";   expect "a moving tag (@v4) is refused" "FAIL P1: .*not pinned"
  mk; wf "${GOOD//$SHA/${SHA:0:12}}";                                      expect "an abbreviated SHA is refused" "FAIL P1: .*not pinned"
  mk; wf "${GOOD// # v4.4.0/}";                                            expect "a SHA with no tag comment is refused" "FAIL P1: .*no trailing"
  mk; wf "${GOOD//echo \"abc  t.tar.gz\" | sha256sum -c -/true}";          expect "a download with no checksum is refused" "FAIL P2: .*no .sha256sum -c"
  mk; wf '  - run: curl -fsSL "https://example.com/t.tar.gz" | tar -xz';      expect "curl piped into tar is refused" "FAIL P2: .*pipes a download"
  mk; wf "$GOOD"; printf 'wget https://example.com/x\n' > "$tmp/t/tools/get.sh"; expect "an unverified download in tools/ is refused" "FAIL P2: tools/get.sh"
  mk; wf "$GOOD"; printf '# curl -fsSL https://example.com/x | sh\n' > "$tmp/t/tools/get.sh"; expect "a commented-out curl is ignored" ""
  mk; wf "$GOOD"; printf 'curl -fsS "$WEB/marker"\n' > "$tmp/t/tools/probe.sh"; expect "a curl of a variable URL (not a download) is ignored" ""
  for u in http://127.0.0.1:9090/metrics http://127.0.0.1/a http://localhost:8080/a 'http://[::1]:8080/a' http://127.0.0.1; do
    mk; wf "$GOOD"; printf 'wget -qO- %s\n' "$u" > "$tmp/t/install/probe.sh"; expect "$u is this machine, not a download" ""
  done
  for u in https://example.com/x https://example.com/127.0.0.1/x 'https://example.com/?u=http://127.0.0.1/x' https://127.0.0.1.example.com/x \
           https://localhost.example.com/x https://127.0.0.1@example.com/x https://127.0.0.1:80@example.com/x https://127.0.0.10/x \
           'http://127.0.0.1/a https://example.com/x'; do
    mk; wf "$GOOD"; printf 'wget -qO- %s\n' "$u" > "$tmp/t/install/probe.sh"; expect "$u is still refused" "FAIL P2: install/probe.sh"
  done
  mk; wf "  - uses: ./local-action";                                       expect "a local action is exempt" ""
  HASHED='  - run: pip install --require-hashes -r tools/requirements-policy-gate.txt'
  UNHASHED='  - run: pip install litellm==1.0.0'
  lock() { printf 'pyyaml==6.0.2 \\\n    --hash=sha256:%064d\n' 0 > "$tmp/t/tools/requirements-policy-gate.txt"; }
  mk; wf "$UNHASHED"; lock;                          expect "P3: an unhashed pip install is refused once the lock exists" "FAIL P3: .github/workflows/w.yaml:1"
  mk; wf "$HASHED"; lock;                            expect "P3: a hashed pip install passes" ""
  mk; wf "  - run: python3 -m pip install -r r.txt"; lock; expect "P3: --require-hashes is needed as well as -r" "FAIL P3: "
  mk; wf "  - run: pip3 install --require-hashes litellm"; lock; expect "P3: -r <file> is needed as well as --require-hashes" "FAIL P3: "
  mk; wf "$GOOD"; printf 'pip install foo\n' > "$tmp/t/install/setup"; lock; expect "P3: an unhashed install under install/ is refused" "FAIL P3: install/setup:1"
  mk; wf "$GOOD"; printf 'pip install foo\n' > "$tmp/t/tools/check-x.sh"; lock; expect "P3: tools/check-*.sh are not scanned" ""
  mk; wf "$UNHASHED"
  out=$(bash "$self" --root "$tmp/t" 2>&1) || { echo "selftest FAIL: P3 warn mode exited non-zero: $out"; exit 1; }
  printf '%s' "$out" | grep "WARN P3: .github/workflows/w.yaml:1" >/dev/null || { echo "selftest FAIL: P3 warn mode printed no WARN: $out"; exit 1; }
  echo "selftest ok: P3: with no lock yet an unhashed install only warns"
  echo "check-action-pins selftest: ok"
  exit 0
fi

echo "check-action-pins:"
scan "$(pwd)"
