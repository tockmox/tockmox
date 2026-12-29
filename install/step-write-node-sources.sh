#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
#   tockmox-install.sh write-node-sources --site DIR --context NAME
#
# The install page's "name each node's gateway address for the policy layer" as
# one command that can be run twice. The list comes from the installer's own
# --print-netpol-node-sources; this writes it into site/values/policy.yaml
# between two marker lines, and replaces only what is between them next time.
# It reads the cluster and writes one file in your site folder.
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=step-lib.sh disable=SC1091
. "$SELF/step-lib.sh"

SITE="./tockmox-site"; ARGO_NS="argocd"; TMP=""; ERRS=""
step_cleanup() { rm -f ${TMP:+"$TMP"} ${ERRS:+"$ERRS"}; }

usage() {
  cat <<USAGE
Tockmox installer: write the node addresses into the site

  tockmox-install.sh write-node-sources --site DIR --context NAME [options]

  --site DIR             the generated site repository (default ./tockmox-site)
  --argocd-namespace NS  default $ARGO_NS
$(common_usage)

  Run it again after you add a node.
USAGE
}

step_begin write-node-sources
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --site) SITE="${2:?--site needs a directory}"; shift 2 ;;
    --argocd-namespace) ARGO_NS="${2:?--argocd-namespace needs a name}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; refuse "unknown argument: $1" ;;
  esac
done

POLICY="$SITE/site/values/policy.yaml"
[[ -f "$SITE/site/values/global.yaml" ]] || refuse "$SITE is not a site repository: site/values/global.yaml is missing" "name it with --site"
[[ -f "$POLICY" ]] || refuse "$POLICY is missing: this site has no policy layer" "nothing to write for this site"
[[ ! -L "$POLICY" ]] || refuse "$POLICY is a link; it is not replaced" "make it an ordinary file, or add the block by hand"
command -v python3 >/dev/null 2>&1 || refuse "python3 is not installed"
name_cluster

# ---------------------------------------------------------------- is it running?
STEP_NOW="check"
ERRS="$(mktemp "${TMPDIR:-/tmp}/tockmox-step.XXXXXX")"
site_is_read "$SITE" "$ARGO_NS" "$ERRS"

# ---------------------------------------------------------------- read
STEP_NOW="read-nodes"
if ! NEW="$(NO_COLOR=1 bash "$SELF/tockmox-install.sh" --print-netpol-node-sources --context "$CONTEXT" 2>"$ERRS")"; then
  if grep -q 'no IPv4 podCIDR' "$ERRS"; then
    refuse "$(grep 'no IPv4 podCIDR' "$ERRS" | head -n 1)" \
      "see docs/deployment/install-notes.md, \"When the node list cannot be made\""
  fi
  fail "could not read the nodes: $(tail -n 1 "$ERRS")" "check that the cluster answers, then run this again"
fi
cat "$ERRS" >&2
COUNT="$(printf '%s\n' "$NEW" | grep -cE '^    - [0-9.]+/31' || true)"
[[ "$COUNT" -gt 0 ]] || fail "the node list came back empty" "run this again"
step ok read-nodes "$COUNT node(s) read"

# ---------------------------------------------------------------- write
STEP_NOW="write"
TMP="$(mktemp "$SITE/site/values/.policy.yaml.tmp.XXXXXX")"
cp -p "$POLICY" "$TMP"
PLAN="$(NEW="$NEW" python3 -I - "$POLICY" "$TMP" <<'PY'
import os, re, sys

src, out = sys.argv[1:]
BEGIN, END = "# tockmox:begin write-node-sources", "# tockmox:end write-node-sources"
text = open(src, encoding="utf-8").read()
lines = text.split("\n")
new = [l for l in os.environ["NEW"].split("\n") if l.strip() and not l.lstrip().startswith("#")]
block = [BEGIN + " (written by tockmox-install.sh; run it again to refresh)"] + new + [END]

def done(word):
    print(word)
    sys.exit(0)

def lists(body):
    """nodeOriginSources and nodeAddresses of a platformNetpol block, as sorted lists."""
    got, key = {}, None
    for raw in body:
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        m = re.match(r"^\s+(nodeOriginSources|nodeAddresses):\s*(.*)$", line)
        if m:
            key = m.group(1)
            got[key] = [x.strip(" '\"") for x in m.group(2).strip("[]").split(",") if x.strip()]
            continue
        item = re.match(r"^\s*-\s+['\"]?([^'\"\s]+)", line)
        if item and key:
            got[key].append(item.group(1))
        elif line:
            key = None
    return {k: sorted(v) for k, v in got.items()}

b = [i for i, l in enumerate(lines) if l.startswith(BEGIN)]
e = [i for i, l in enumerate(lines) if l.startswith(END)]
if len(b) != len(e) or len(b) > 1 or (b and e[0] < b[0]):
    done("markers")
outside = lines[:b[0]] + lines[e[0] + 1:] if b else lines
tops = [i for i, l in enumerate(outside) if re.match(r"""^["']?platformNetpol["']?\s*:""", l)]
if b:
    if tops:
        done("twice")
    ours = (r"^\s*(#.*)?$", r"^platformNetpol:\s*$", r"^  (nodeOriginSources|nodeAddresses):\s*$",
            r"^    - [0-9./]+(\s+#.*)?$")
    if not all(any(re.match(p, l) for p in ours) for l in lines[b[0] + 1:e[0]]):
        done("edited")
    result = "\n".join(lines[:b[0]] + block + lines[e[0] + 1:])
elif tops:
    if len(tops) > 1:
        done("twice")
    body = []
    for l in lines[tops[0] + 1:]:
        if l.strip() and not l[0].isspace() and not l.startswith("#"):
            break
        body.append(l)
    done("same" if lists(body) == lists(new) else "hand")
else:
    result = text + ("" if not text or text.endswith("\n") else "\n") + "\n".join(block) + "\n"
if result == text:
    done("same")
with open(out, "w", encoding="utf-8") as fh:
    fh.write(result)
done("write")
PY
)" || fail "could not work out the new $POLICY"

case "$PLAN" in
  same) finish skipped "$POLICY already lists these $COUNT node(s); nothing to write" ;;
  write) ;;
  hand) refuse "$POLICY already has a platformNetpol block written by hand, and it does not match the cluster's nodes" \
    "remove your nodeOriginSources and nodeAddresses lines (or merge the output of --print-netpol-node-sources into that block yourself)" ;;
  edited) refuse "settings were added inside the block this command writes in $POLICY" \
    "move them below the '# tockmox:end write-node-sources' line, then run this again" ;;
  twice) refuse "$POLICY has platformNetpol more than once; only the last one would count" "keep one, then run this again" ;;
  markers) refuse "the marker lines in $POLICY are not a matching pair" "restore or remove both '# tockmox:' lines and what is between them" ;;
  *) fail "unexpected result while reading $POLICY" ;;
esac

if $DRY_RUN; then
  printf '%s\n' "$NEW"
  finish ok "dry run: $POLICY was not changed"
fi
confirm_cluster
STEP_NOW="write"
mv -f "$TMP" "$POLICY"; TMP=""
step ok write "wrote $COUNT node(s) into $POLICY"

finish ok "node addresses written" "$(site_next "$SITE")"
