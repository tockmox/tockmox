#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# ============================================================================
# forge-move-in.sh ... move a RUNNING site whose repository lives on an external
# forge (GitHub, another Forgejo, GitLab) into the built-in forge, with its whole
# history, and cut Argo CD over to it.
#
#   ./install/tockmox-install.sh move-in-forge --site ./my-site --context NAME \
#       --from https://github.com/me/my-site.git --from-credentials FILE \
#       -- --kit-out ~/keys/tockmox-recovery-kit.tar.age --age-recipient age1... \
#          --sealing-key-backup ~/keys/sealed-secrets.key.enc
#
# The inverse of move-forge. Everything after `--` goes to bootstrap-forge as it is
# (the recovery kit and its encryption, sign-in, namespaces), because this command
# installs the forge THROUGH bootstrap-forge rather than beside it: one installer
# path, one set of refusals.
#
# IN ORDER, every refusal before anything is written:
#   1. Refusals. The site checkout has no uncommitted or untracked change; it is on
#      main; Argo CD's root Application reads --from (in any spelling of it: https
#      or ssh, with or without .git); the checkout's main is the revision Argo CD is
#      synced to; every Application is Synced and Healthy; --from answers to
#      --from-credentials (its certificate checked against --from-ca, when a private
#      CA signed it); and if a built-in forge is already installed, the history it
#      holds is this site's (an earlier run of this command), never another site's.
#   2. The migration commit, in a scratch copy (your checkout is never changed):
#      every `repoURL:` that names --from names the built-in forge's in-cluster
#      address instead, and the built-in values are added (global.siteForge:
#      built-in, sso.apps.forge.enabled: true where the identity layer is on,
#      siteForge.enabled: true where the observability layer is on), and, when
#      bootstrap-forge will connect sign-in (the identity layer is on and
#      --no-sign-in is not passed after --), the approvers watcher's two switches
#      bootstrap-forge would otherwise commit itself (approverWatch: true under
#      sso.apps.forge and under siteForge; a value already there is left alone).
#      ONE commit, with a fixed author and date, so a re-run makes the same commit,
#      and bootstrap-forge finds nothing of its own to commit on top of it.
#   3. A copy of Argo CD's credential for --from, beside the original, so Argo CD
#      can still read the old repository at every moment of the cutover.
#   4. bootstrap-forge installs the forge, pushes the whole history plus the
#      migration commit, protects main, and gives Argo CD its credential for the
#      forge (replacing tockmox-site-repo when that named --from). --from is NOT
#      touched yet.
#   5. The cutover: the root Application is applied from the migrated tree.
#   6. The check: every Application that read --from reads the forge, the root and
#      every Application that reads the forge are synced to the forge's main, every
#      Application is Synced and Healthy, every resource each one managed before is
#      still there (nothing pruned), and the identity layer's Authentik worker has
#      started on the blueprints the cluster now holds (it restarts itself onto the
#      ones the migration commit changed, a minute or more after Argo CD synced them,
#      which Argo CD cannot see coming). Then the credential copy from step 3 is removed.
#   7. The forge's sign-in, when the forge has one: Authentik knows the forge only now, so bootstrap-forge
#      --connect-sign-in runs here, and is tried again for a few minutes. If it does not come right the move goes on,
#      but ends with exit 2, never as a success, and prints the command that finishes it (this one: a re-run connects
#      a sign-in that is missing and changes nothing else).
#   8. Only now, unless --no-offsite-copy: bootstrap-forge again, with --from as the
#      off-site copy (a push mirror of main), which pushes the migration commit there.
#      --from-ca goes with it as --offsite-git-ca, the option bootstrap-forge already
#      has for a remote on a private CA: the push mirror and the copy job trust it.
#
# Argo CD needs nothing new for a --from on a private CA: it reads --from today, so
# its own trust for that host (argocd-tls-certs-cm) is in place, and the move never
# changes it. The credential copy in step 3 is a whole copy of the Secret.
#
# If step 6 does not come right within --wait-seconds, nothing is undone for you:
# it prints what is wrong and the one command that points Argo CD back at --from
# (your checkout's own bootstrap/root.yaml, which this command never changed). That
# works because --from's main is still the revision Argo CD read before: nothing is
# pushed to it until the cutover has been checked.
# A re-run after the move is a no-op when the forge's sign-in is connected: Argo CD already reads the forge.
#
# CI: the built-in forge runs no CI (its actions are off). A site that had
# workflows on --from stops running them on changes made in the forge; the push
# mirror still pushes main to --from, where they run after the fact, if at all.
# docs/administration/site-forge.md says what to do about it.
# ============================================================================
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RELEASE="tockmox-forge"; ORG="tockmox"; REPO="site"
ROOT_APP="tockmox-root"

if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; X=$'\e[0m'
else B=""; G=""; Y=""; R=""; X=""; fi
say()  { printf '\n%s== %s%s\n' "$B" "$*" "$X"; }
ok()   { printf '%s  ✓%s %s\n' "$G" "$X" "$*"; }
warn() { printf '%s  !%s %s\n' "$Y" "$X" "$*"; }
err()  { printf '%s  ✗%s %s\n' "$R" "$X" "$*" >&2; }
die()  { err "$*"; exit 1; }
info() { printf '    %s\n' "$*"; }

usage() {
  cat <<'USAGE'
tockmox-install.sh move-in-forge --site DIR --context NAME --from URL (--from-credentials FILE | --no-offsite-copy) [options] -- BOOTSTRAP-FORGE OPTIONS

Move a running site whose repository is on an external forge into the built-in forge,
with its whole history, and cut Argo CD over to it. Refuses before it writes anything.
It takes about 5 minutes on a small single-node site, longer where images are pulled slowly.

  --site DIR              a checkout of the site repository at the revision Argo CD reads (never changed)
  --context NAME          the site's cluster (required; never the current context by default)
  --yes-context NAME      confirm it without a prompt (must equal --context); needs --yes-server
  --yes-server URL        confirm the API server the same way
  --no-prompt             never ask; refuse unless --yes-context and --yes-server confirm
  --from URL              the site repository Argo CD reads today, as https:// (its ssh spelling in the
                          site's files is matched too)
  --from-credentials FILE two lines, user then token, that can PUSH to --from: it becomes the off-site copy
  --from-ca FILE          the CA (PEM) that signed --from's certificate, if it is private. This command reads
                          --from with it, and the forge's push mirror trusts it (bootstrap-forge's --offsite-git-ca)
  --no-offsite-copy       leave --from as it is (give bootstrap-forge another destination after --, or none)
  --namespace NS          the forge's namespace (default tockmox-forge)
  --argocd-namespace NS   default argocd
  --wait-seconds N        how long the cutover check waits (default 900). Settled means every Application
                          reads Synced and Healthy at the forge's main, and the Authentik worker runs on the
                          current blueprints, twice in a row, 10 s apart
  --accept-unsettled APP  an Application that is not Synced and Healthy before the move and that you accept
                          as it is (repeatable). It must still read the forge afterwards and lose nothing.
  --dry-run               run every refusal and show the migration commit; change nothing
  --                      the rest goes to bootstrap-forge (--kit-out, --age-recipient, ...)
  -h, --help              this

Exit code 0: done. 1: stopped, and it says what was and was not changed. 2: the site is moved, but one step is
missing (the off-site copy, or the forge's sign-in), and it prints the command that finishes it.
USAGE
}

SITE=""; CONTEXT=""; YES_CONTEXT=""; YES_SERVER=""; NO_PROMPT=false; FROM=""; FROM_CREDS=""; FROM_CA=""
NO_OFFSITE=false; FORGE_NS="tockmox-forge"; ARGO_NS="argocd"; WAIT_S=900; DRY_RUN=false
SETTLE_S="${TOCKMOX_TEST_POLL_S:-10}"   # the gap between the two reads that call it settled
PASS=(); ACCEPT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --site) SITE="${2:?--site needs a directory}"; shift 2 ;;
    --context) CONTEXT="${2:?--context needs a name}"; shift 2 ;;
    --yes-context) YES_CONTEXT="${2:?--yes-context needs the context name}"; shift 2 ;;
    --yes-server) YES_SERVER="${2:?--yes-server needs the API server URL}"; shift 2 ;;
    --no-prompt) NO_PROMPT=true; shift ;;
    --from) FROM="${2:?--from needs a URL}"; shift 2 ;;
    --from-credentials) FROM_CREDS="${2:?--from-credentials needs a file}"; shift 2 ;;
    --from-ca) FROM_CA="${2:?--from-ca needs a file}"; shift 2 ;;
    --no-offsite-copy) NO_OFFSITE=true; shift ;;
    --namespace) FORGE_NS="${2:?--namespace needs a name}"; shift 2 ;;
    --argocd-namespace) ARGO_NS="${2:?--argocd-namespace needs a name}"; shift 2 ;;
    --wait-seconds) WAIT_S="${2:?--wait-seconds needs a number}"; shift 2 ;;
    --dry-run) DRY_RUN=true; shift ;;
    --accept-unsettled) ACCEPT="${ACCEPT:+$ACCEPT,}${2:?--accept-unsettled needs an Application name}"; shift 2 ;;
    --) shift; PASS=("$@"); break ;;
    -h|--help) usage; exit 0 ;;
    *) usage; die "unknown argument: $1 (bootstrap-forge's options go after --)" ;;
  esac
done

# ---------------------------------------------------------------- the request
say "Checking the request"
[[ -n "$CONTEXT" ]] || die "--context is required: name the site's cluster. This never falls back to the current context."
[[ -z "$YES_CONTEXT" || "$YES_CONTEXT" == "$CONTEXT" ]] || die "--yes-context '$YES_CONTEXT' does not match --context '$CONTEXT'. Nothing was touched."
[[ -n "$SITE" ]] || die "--site is required: a checkout of the site repository Argo CD reads"
if [[ -n "${TOCKMOX_TEST_ALLOW_HTTP:-}" && "$FROM" =~ ^http://127\.0\.0\.1:[0-9]+/ ]]; then :
else [[ "$FROM" =~ ^https://[^@[:space:]]+/[^[:space:]]+$ ]] || die "--from must be the repository's https URL, with no credentials in it: '${FROM}'"; fi
if $NO_OFFSITE; then
  [[ -z "$FROM_CREDS" ]] || die "--no-offsite-copy and --from-credentials contradict each other"
else
  [[ -n "$FROM_CREDS" && -r "$FROM_CREDS" && "$(grep -c . "$FROM_CREDS")" -ge 2 ]] \
    || die "--from-credentials FILE is required: two lines, a user and a token that can push to $FROM, which becomes
       the off-site copy. To leave $FROM as it is, pass --no-offsite-copy instead."
fi
if [[ -n "$FROM_CA" ]]; then
  $NO_OFFSITE && die "--from-ca goes with --from-credentials: with --no-offsite-copy this command never connects to $FROM"
  [[ -r "$FROM_CA" && -s "$FROM_CA" ]] || die "cannot read --from-ca $FROM_CA"
  grep -q -- '-----BEGIN CERTIFICATE-----' "$FROM_CA" || die "--from-ca $FROM_CA holds no PEM certificate"
fi
[[ "$WAIT_S" =~ ^[0-9]+$ ]] || die "--wait-seconds must be a whole number: '$WAIT_S'"
[[ "$FORGE_NS" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?$ ]] || die "--namespace is not a namespace name: '$FORGE_NS'"
for a in "${PASS[@]+"${PASS[@]}"}"; do
  case "$a" in
    --site|--context|--yes-context|--yes-server|--no-prompt|--replace-argocd-credential|--dry-run|--connect-sign-in|--inside-move|--scratch-kit|--restore-history|--namespace|--argocd-namespace)
      die "$a is this command's to set; do not pass it to bootstrap-forge after --" ;;
    --offsite-git|--offsite-git-credentials)
      $NO_OFFSITE || die "$a after --: --from is the off-site copy unless you pass --no-offsite-copy" ;;
    --offsite-git-ca)
      $NO_OFFSITE || die "$a after --: give the CA that signed --from's certificate as --from-ca FILE, before --" ;;
  esac
done
for t in kubectl git python3; do command -v "$t" >/dev/null 2>&1 || die "missing: $t"; done
BOOTSTRAP="$HERE/bootstrap-forge.sh"
# The tests replace bootstrap-forge with a stand-in; only with the test switch, never otherwise.
[[ -z "${TOCKMOX_TEST_ALLOW_HTTP:-}" || -z "${TOCKMOX_TEST_BOOTSTRAP_FORGE:-}" ]] || BOOTSTRAP="$TOCKMOX_TEST_BOOTSTRAP_FORGE"
[[ -r "$BOOTSTRAP" ]] || die "missing $BOOTSTRAP"

IN_CLUSTER="http://${RELEASE}-http.${FORGE_NS}.svc.cluster.local:3000/${ORG}/${REPO}.git"
K=(--context "$CONTEXT")
TMPD="$(mktemp -d "${TMPDIR:-/tmp}/tockmox-move-in.XXXXXX")"; PF_PID=""
cleanup() { [[ -z "$PF_PID" ]] || kill "$PF_PID" 2>/dev/null || true; rm -rf "$TMPD"; }
trap cleanup EXIT

# One repository, any spelling: https://host/a/b(.git), ssh://git@host/a/b, git@host:a/b.git.
norm() {
  python3 - "$1" <<'PY'
import re, sys
u = sys.argv[1].strip().strip('"').strip("'")
m = re.match(r'^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$', u)
print((m.group(1).lower() + "/" + m.group(2)) if m else u)
PY
}
FROM_N="$(norm "$FROM")"; IN_N="$(norm "$IN_CLUSTER")"

# ---------------------------------------------------------------- the site checkout
say "Your site checkout"
git -C "$SITE" rev-parse --git-dir >/dev/null 2>&1 || die "$SITE is not a git checkout"
SITE="$(cd "$SITE" && pwd)"
[[ -f "$SITE/bootstrap/root.yaml" ]] || die "$SITE has no bootstrap/root.yaml; it is not a site repository"
[[ "$(git -C "$SITE" rev-parse --abbrev-ref HEAD)" == main ]] || die "$SITE is not on main; the Applications read main"
[[ -z "$(git -C "$SITE" status --porcelain)" ]] || die "$SITE has uncommitted or untracked changes:
$(git -C "$SITE" status --porcelain | head -10)
       Commit and push them (so Argo CD reads them first), or clean them away. Nothing was touched."
SITE_HEAD="$(git -C "$SITE" rev-parse HEAD)"
ok "$SITE is clean, on main at ${SITE_HEAD:0:12}"

# ---------------------------------------------------------------- the cluster
say "The cluster"
SERVER="$(kubectl config view --minify --context "$CONTEXT" -o jsonpath='{.clusters[0].cluster.server}' 2>/dev/null || true)"
[[ -n "$SERVER" ]] || die "cannot read the API server address for context '$CONTEXT'. Refusing."
if [[ -n "$YES_CONTEXT" ]]; then
  [[ -n "$YES_SERVER" ]] || die "--yes-context was given without --yes-server. Re-run with --yes-server '$SERVER' if that is the one."
  [[ "$YES_SERVER" == "$SERVER" ]] || die "--yes-server '$YES_SERVER' does not match the API server in use, '$SERVER'. Nothing was touched."
elif ! $DRY_RUN; then
  $NO_PROMPT && die "--no-prompt without --yes-context and --yes-server: the cluster cannot be confirmed. Nothing was touched."
  (: < /dev/tty) 2>/dev/null || die "no terminal to confirm on. Re-run with --yes-context '$CONTEXT' --yes-server '$SERVER'."
  printf '    It takes about 5 minutes on a small single-node site, longer where images are pulled slowly.\n' > /dev/tty
  printf '    Move the site of %s (%s) into the built-in forge? Type the context name to go on: ' "$CONTEXT" "$SERVER" > /dev/tty
  read -r answer < /dev/tty || answer=""
  [[ "$answer" == "$CONTEXT" ]] || die "not confirmed. Nothing was touched."
fi
kubectl "${K[@]}" -n "$ARGO_NS" get applications.argoproj.io -o json > "$TMPD/apps-before.json" 2>"$TMPD/err" \
  || die "cannot list Argo CD's Applications in ${ARGO_NS}: $(tail -1 "$TMPD/err")"

# apps_check MODE: before | after FORGE_MAIN. Reads $TMPD/apps-now.json (and apps-before.json).
apps_check() {
  python3 - "$TMPD/apps-before.json" "$TMPD/apps-now.json" "$1" "$ROOT_APP" "$FROM_N" "$IN_N" "${2:-}" "$ACCEPT" <<'PY'
import json, re, sys
before_p, now_p, mode, root, from_n, in_n, forge_main, accept = sys.argv[1:9]
accept = set(x for x in accept.split(",") if x)
def norm(u):
    u = (u or "").strip()
    m = re.match(r'^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$', u)
    return (m.group(1).lower() + "/" + m.group(2)) if m else u
def load(p):
    try:
        return {a["metadata"]["name"]: a for a in json.load(open(p)).get("items", [])}
    except (OSError, ValueError, KeyError):
        return {}
def srcs(a):
    s = a.get("spec", {})
    return [x.get("repoURL", "") for x in ([s["source"]] if s.get("source") else []) + s.get("sources", [])]
def state(a):
    st = a.get("status", {})
    return st.get("sync", {}).get("status", "?"), st.get("health", {}).get("status", "?")
def res(a):
    return {(r.get("group", ""), r.get("kind", ""), r.get("namespace", ""), r.get("name", ""))
            for r in a.get("status", {}).get("resources", [])}
before = load(before_p)
bad = []
if mode == "before":
    if root not in before:
        print("NOROOT"); sys.exit(0)
    r = before[root]
    print("ROOT " + " ".join(norm(u) for u in srcs(r)) + " " + r.get("status", {}).get("sync", {}).get("revision", ""))
    for n, a in sorted(before.items()):
        s, h = state(a)
        if (s != "Synced" or h != "Healthy") and n not in accept:
            bad.append("%s is %s/%s" % (n, s, h))
    for n in sorted(accept - set(before)):
        bad.append("--accept-unsettled names %s, which is not an Application" % n)
    print("APPS %d READ_FROM %d" % (len(before), sum(1 for a in before.values() if from_n in map(norm, srcs(a)))))
    for b in bad: print("BAD " + b)
    sys.exit(0)
now = load(now_p)
def forge_revs(a):
    # The revision Argo CD last compared for each source that reads the forge: status.sync.revision for one
    # source, status.sync.revisions (in the order of spec.sources) for several.
    s, st = a.get("spec", {}), a.get("status", {}).get("sync", {})
    if s.get("sources"):
        revs = st.get("revisions") or []
        return [revs[i] if i < len(revs) else "" for i, x in enumerate(s["sources"]) if norm(x.get("repoURL", "")) == in_n]
    return [st.get("revision", "")] if s.get("source") and norm(s["source"].get("repoURL", "")) == in_n else []
# Synced and Healthy is Argo CD's word about the revision it last compared. Each Application that reads the
# forge must have compared the forge's main (the root's revision when that is not known, as on a re-run),
# or its Synced is about an older commit and says nothing about this one.
want = forge_main or now.get(root, {}).get("status", {}).get("sync", {}).get("revision", "")
for n, a in sorted(now.items()):
    if n == root or n in accept or not want:
        continue
    old = [r for r in forge_revs(a) if r != want]
    if old:
        bad.append("%s is synced to %s, not the forge's main %s yet" % (n, (old[0] or "no revision")[:12], want[:12]))
idapp = now.get("tockmox-identity", {}).get("spec", {}).get("destination", {}).get("namespace", "")
if idapp and "tockmox-identity" not in accept:
    print("IDNS " + idapp)
for n, a in sorted(before.items()):
    if n not in now:
        bad.append("%s is gone" % n); continue
    b, c = now[n], None
    if from_n in map(norm, srcs(b)):
        bad.append("%s still reads the old repository" % n)
    s, h = state(b)
    if (s != "Synced" or h != "Healthy") and n not in accept:
        bad.append("%s is %s/%s" % (n, s, h))
    lost = res(a) - res(b)
    if lost:
        bad.append("%s no longer manages %d resource(s), e.g. %s" % (n, len(lost), "/".join(x for x in sorted(lost)[0] if x)))
r = now.get(root, {})
if in_n not in map(norm, srcs(r)):
    bad.append("%s does not read the built-in forge yet" % root)
elif forge_main and r.get("status", {}).get("sync", {}).get("revision", "") != forge_main:
    bad.append("%s is not synced to the forge's main %s yet" % (root, forge_main[:12]))
for x in bad: print("BAD " + x)
print("OK" if not bad else "WAIT %d" % len(bad))
PY
}

# blueprints_check NS: has the identity layer's Authentik worker started on the blueprints the cluster holds?
# The worker restarts ITSELF onto a changed blueprint (its liveness probe compares the mounted files with what
# they were when it started; charts/tockmox-identity values.yaml, RESTART ONTO A CHANGED BLUEPRINT), and the
# migration commit changes them (sso.apps.forge, the approvers watcher). That restart comes only after kubelet
# has put the new ConfigMap into the running pod's volume, which can be a minute or more after Argo CD synced
# it, and the worker reads Progressing while it starts again. Argo CD cannot see a restart that is still to
# come, so this reads the worker: every file under its blueprint mounts must be the current ConfigMap's or
# Secret's (kubelet has projected them), and the probe's own two hashes must agree (it started on them).
# Prints BAD lines and WAIT N, or OK.
blueprints_check() {
  local ns="$1" d="$TMPD/bp" kind name pod ctr dirs
  rm -rf "$d"; mkdir -p "$d"
  if ! kubectl "${K[@]}" -n "$ns" get pods -o json > "$d/pods.json" 2>/dev/null; then
    printf 'BAD tockmox-identity: cannot list the pods in %s\nWAIT 1\n' "$ns"; return 0
  fi
  python3 - "$d" > "$d/plan.txt" <<'PY'
import json, sys
d = sys.argv[1]
try:
    pods = json.load(open(d + "/pods.json")).get("items", [])
except (OSError, ValueError):
    pods = []
plan = {}
for p in pods:
    m, sp, st = p.get("metadata", {}), p.get("spec", {}), p.get("status", {})
    if m.get("deletionTimestamp") or st.get("phase") in ("Succeeded", "Failed"):
        continue
    vols = {v.get("name"): v for v in sp.get("volumes", [])}
    for c in sp.get("containers", []):
        mounts = []
        for vm in c.get("volumeMounts", []):
            path, v = vm.get("mountPath", ""), vols.get(vm.get("name"), {})
            if not path.startswith("/blueprints/mounted/") or vm.get("subPath"):
                continue
            if v.get("configMap"):
                src = ("configmap", v["configMap"].get("name", ""), v["configMap"].get("items"), v["configMap"].get("optional", False))
            elif v.get("secret"):
                src = ("secret", v["secret"].get("secretName", ""), v["secret"].get("items"), v["secret"].get("optional", False))
            else:
                continue
            mounts.append({"dir": path.rstrip("/"), "kind": src[0], "name": src[1], "items": src[2], "optional": src[3]})
        if not mounts:
            continue
        key = "%s %s" % (m.get("name", ""), c.get("name", ""))
        plan[key] = mounts
        if st.get("phase") != "Running":
            print("BAD tockmox-identity: the Authentik worker %s is %s, not running yet" % (m.get("name", ""), st.get("phase", "?")))
            continue
        print("POD %s %s" % (key, " ".join(x["dir"] for x in mounts)))
        for x in mounts:
            print("OBJ %s %s" % (x["kind"], x["name"]))
json.dump(plan, open(d + "/plan.json", "w"))
PY
  while read -r kind name; do
    [[ -s "$d/$kind-$name.json" ]] && continue
    kubectl "${K[@]}" -n "$ns" get "$kind" "$name" -o json > "$d/$kind-$name.json" 2>/dev/null || : > "$d/$kind-$name.json"
  done < <(sed -n 's/^OBJ //p' "$d/plan.txt")
  # In the worker: a sha256 of every file under each blueprint mount, then the probe's two hashes, made the way
  # the probe makes them (the start file is written by the container's postStart).
  # shellcheck disable=SC2016  # expanded by the pod's shell, not this one
  local script='for m in "$@"; do for f in "$m"/*; do [ -f "$f" ] && printf "F %s %s\n" "$(sha256sum < "$f" | cut -c1-64)" "$f"; done; done
printf "START %s\n" "$(cut -c1-64 /tmp/.blueprints-at-start 2>/dev/null)"
printf "NOW %s\n" "$(cat /blueprints/mounted/*/* 2>/dev/null | sha256sum | cut -c1-64)"'
  while read -r pod ctr dirs; do
    # shellcheck disable=SC2086  # the mount directories, one word each
    kubectl "${K[@]}" -n "$ns" exec "$pod" -c "$ctr" -- sh -c "$script" sh $dirs > "$d/exec-$pod-$ctr.txt" 2>/dev/null \
      || printf 'EXECFAILED\n' >> "$d/exec-$pod-$ctr.txt"
  done < <(sed -n 's/^POD //p' "$d/plan.txt")
  python3 - "$d" <<'PY'
import base64, hashlib, json, sys
d = sys.argv[1]
bad = [l[4:].rstrip("\n") for l in open(d + "/plan.txt") if l.startswith("BAD ")]
plan = json.load(open(d + "/plan.json"))
def obj(kind, name):
    try:
        return json.load(open("%s/%s-%s.json" % (d, kind, name)))
    except (OSError, ValueError):
        return None
for key, mounts in sorted(plan.items()):
    pod, ctr = key.split(" ", 1)
    try:
        out = open("%s/exec-%s-%s.txt" % (d, pod, ctr)).read().splitlines()
    except OSError:
        continue   # not running: named above
    if "EXECFAILED" in out:
        bad.append("tockmox-identity: the Authentik worker %s cannot be read yet (it may be starting)" % pod); continue
    have = {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in out if l.startswith("F ") and len(l.split(" ", 2)) == 3}
    start = next((l[6:].strip() for l in out if l.startswith("START ")), "")
    now = next((l[4:].strip() for l in out if l.startswith("NOW ")), "")
    want, missing = {}, []
    for x in mounts:
        o = obj(x["kind"], x["name"])
        if not o:
            if not x["optional"]:
                missing.append("%s %s" % (x["kind"], x["name"]))
            continue
        files = {}
        if x["kind"] == "configmap":
            files.update({k: v.encode("utf-8") for k, v in (o.get("data") or {}).items()})
            files.update({k: base64.b64decode(v) for k, v in (o.get("binaryData") or {}).items()})
        else:
            files.update({k: base64.b64decode(v) for k, v in (o.get("data") or {}).items()})
        paths = {i.get("key"): i.get("path") for i in (x["items"] or [])} if x["items"] else {k: k for k in files}
        for k, path in paths.items():
            if k in files:
                want["%s/%s" % (x["dir"], path)] = hashlib.sha256(files[k]).hexdigest()
    if missing:
        bad.append("tockmox-identity: cannot read %s, which the Authentik worker %s mounts" % (", ".join(missing), pod)); continue
    if have != want:
        n = len(set(have) ^ set(want)) + sum(1 for k in set(have) & set(want) if have[k] != want[k])
        bad.append("tockmox-identity: the Authentik worker %s does not hold the current blueprints yet (%d file(s) differ: kubelet has not put them into its volume)" % (pod, n))
    elif start and start != now:
        bad.append("tockmox-identity: the Authentik worker %s has not restarted onto the blueprints it now holds (its liveness probe restarts it, and it reads Progressing while it starts)" % pod)
for b in bad: print("BAD " + b)
print("OK" if not bad else "WAIT %d" % len(bad))
PY
}

# settle_eval WANT: the one predicate every "settled" read uses, the move's checks and the re-run's alike:
# apps_check on $TMPD/apps-now.json (WANT is the forge's main, or empty on a re-run), then, when that is clean
# and the identity layer is there, the Authentik worker (blueprints_check). Sets RESULT: BAD lines, then OK or WAIT N.
settle_eval() {
  local ns
  RESULT="$(apps_check after "$1")"
  ns="$(sed -n 's/^IDNS //p' <<<"$RESULT" | head -1)"
  if grep -q '^OK$' <<<"$RESULT" && [[ -n "$ns" ]]; then RESULT="$(blueprints_check "$ns")"; fi
  RESULT="$(grep -v '^IDNS ' <<<"$RESULT" || true)"
}
# settle_read WANT: read every Application now, then settle_eval.
settle_read() {
  kubectl "${K[@]}" -n "$ARGO_NS" get applications.argoproj.io -o json > "$TMPD/apps-now.json" 2>/dev/null || : > "$TMPD/apps-now.json"
  settle_eval "$1"
}

# ---- the forge's sign-in: bootstrap-forge can connect it only once Authentik knows the forge, which is after the cutover.
# The options after -- that say where Authentik and the forge are, for bootstrap-forge --connect-sign-in and for the
# command printed when it did not work.
SIGN_ARGS=(); prev=""
for a in "${PASS[@]+"${PASS[@]}"}"; do
  case "$prev" in
    --forge-host|--auth-host|--console-host|--admin-group|--identity-namespace|--identity-service|--platform-namespace|--monitoring-namespace|--ai-namespace)
      SIGN_ARGS+=("$prev" "$a") ;;
  esac
  prev="$a"
done
# has_sign_in: was the forge installed with one? (its OIDC client, which bootstrap-forge makes unless there is no sign-in)
has_sign_in() {
  local s
  s="$(kubectl "${K[@]}" -n "$FORGE_NS" get secret "${RELEASE}-oidc" --ignore-not-found -o name 2>/dev/null)" \
    || die "cannot read the forge's Secrets in ${FORGE_NS}, so I cannot tell whether its sign-in is connected. Nothing was touched."
  [[ -n "$s" ]]
}
# signed_in: does the forge hold the sign-in source, enabled? A forge that cannot be asked counts as no.
signed_in() {
  kubectl "${K[@]}" -n "$FORGE_NS" exec deploy/"$RELEASE" -c forgejo -- forgejo admin auth list --vertical-bars 2>/dev/null \
    | awk -F'|' '{for (i=1;i<=NF;i++) gsub(/^[ \t]+|[ \t]+$/, "", $i)} $2=="authentik" && $3=="OAuth2" && $4=="true" {f=1} END {exit !f}'
}
# connect_sign_in DIR: DIR is a site tree that names the forge. Tries for up to three minutes (never past --wait-seconds):
# Authentik answers for the forge only once its worker has applied the blueprint. 1, with the last try's words, if not.
connect_sign_in() {
  local deadline wait=180
  [[ "$WAIT_S" -ge "$wait" ]] || wait="$WAIT_S"
  deadline=$(( $(date +%s) + wait ))
  while :; do
    if bash "$BOOTSTRAP" --site "$1" --context "$CONTEXT" --yes-context "$CONTEXT" --yes-server "$SERVER" --no-prompt \
        --namespace "$FORGE_NS" --argocd-namespace "$ARGO_NS" --connect-sign-in --inside-move "$SITE" \
        "${SIGN_ARGS[@]+"${SIGN_ARGS[@]}"}" > "$TMPD/sign-in.log" 2>&1; then
      ok "people sign in to the forge through Authentik"
      return 0
    fi
    [[ "$(date +%s)" -lt "$deadline" ]] || break
    sleep "${TOCKMOX_TEST_POLL_S:-15}"
  done
  grep -E '^ +! ' "$TMPD/sign-in.log" >&2 || grep -E '^ +✗ ' "$TMPD/sign-in.log" >&2 || tail -3 "$TMPD/sign-in.log" >&2
  return 1
}
# finish_sign_in: the command that connects it later. It is this command: on a moved site it does that and nothing else.
finish_sign_in() {
  local a line
  line="$(printf '%q' "$HERE/tockmox-install.sh") move-in-forge --site $(printf '%q' "$SITE") --context $(printf '%q' "$CONTEXT") --from $(printf '%q' "$FROM") --no-offsite-copy"
  [[ "$FORGE_NS" == tockmox-forge ]] || line+=" --namespace $FORGE_NS"
  [[ "$ARGO_NS" == argocd ]] || line+=" --argocd-namespace $ARGO_NS"
  # What you accepted as it is still is: without its name the command would stop at it.
  if [[ -n "$ACCEPT" ]]; then while IFS= read -r a; do line+=" --accept-unsettled $(printf '%q' "$a")"; done < <(tr ',' '\n' <<<"$ACCEPT"); fi
  if [[ "${#SIGN_ARGS[@]}" -gt 0 ]]; then line+=" --"; for a in "${SIGN_ARGS[@]}"; do line+=" $(printf '%q' "$a")"; done; fi
  info "Look at Authentik first: tockmox-identity must be Synced and Healthy. Then run this. It connects the sign-in and"
  info "changes nothing else:"
  info "  $line"
}
# forge_forward: a port-forward to the forge, and its administrator's credential for git. Sets FORGE_GIT.
forge_forward() {
  local port="" u p
  u="$(kubectl "${K[@]}" -n "$FORGE_NS" get secret "${RELEASE}-admin" -o jsonpath='{.data.username}' | base64 -d)"
  p="$(kubectl "${K[@]}" -n "$FORGE_NS" get secret "${RELEASE}-admin" -o jsonpath='{.data.password}' | base64 -d)"
  FORGE_HDR="Authorization: Basic $(printf '%s:%s' "$u" "$p" | base64 | tr -d '\n')"
  : > "$TMPD/pf.log"  # made here, because the background command makes it too late for a fast first look
  kubectl "${K[@]}" -n "$FORGE_NS" port-forward "svc/${RELEASE}-http" 0:3000 > "$TMPD/pf.log" 2>&1 &
  PF_PID=$!
  for _ in $(seq 1 30); do
    port="$(sed -n 's/^Forwarding from 127\.0\.0\.1:\([0-9]*\) -> 3000$/\1/p' "$TMPD/pf.log" | head -1)"
    [[ -n "$port" ]] && break
    kill -0 "$PF_PID" 2>/dev/null || die "the port-forward to the forge exited: $(cat "$TMPD/pf.log")"
    sleep 1
  done
  [[ -n "$port" ]] || die "the port-forward to the forge did not start"
  FORGE_GIT="http://127.0.0.1:${port}/${ORG}/${REPO}.git"
}
fgit() { GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="$FORGE_HDR" GIT_TERMINAL_PROMPT=0 git "$@"; }

apps_check before > "$TMPD/before.txt"
grep -q '^NOROOT' "$TMPD/before.txt" && die "there is no Application ${ARGO_NS}/${ROOT_APP}: this command moves a Tockmox site whose root is ${ROOT_APP}"
read -r _ ROOT_SRC ROOT_REV < <(grep '^ROOT ' "$TMPD/before.txt")
if [[ "$ROOT_SRC" == "$IN_N" ]]; then
  # Settled means two reads in a row, SETTLE_S apart: one clean read can be a moment between
  # two syncs (an Application can read Synced and Healthy, then Progressing a breath later).
  # The same predicate as the move's own checks (settle_eval), so a re-run straight after a move says what that
  # move's last check said.
  cp "$TMPD/apps-before.json" "$TMPD/apps-now.json"
  settle_eval ""
  if grep -q '^OK$' <<<"$RESULT"; then
    sleep "$SETTLE_S"
    settle_read ""
    if grep -q '^OK$' <<<"$RESULT"; then
      if has_sign_in && ! signed_in; then
        ok "Argo CD already reads the built-in forge and every Application is Synced and Healthy"
        say "The forge's sign-in"
        if $DRY_RUN; then info "it is not connected. Without --dry-run, this command connects it."; exit 0; fi
        forge_forward
        fgit clone -q "$FORGE_GIT" "$TMPD/forge" || die "cannot read the site from the forge"
        kill "$PF_PID" 2>/dev/null || true; PF_PID=""
        connect_sign_in "$TMPD/forge" || { err "the forge's sign-in is still not connected (above), so nobody can sign in to it or save in the console."
          finish_sign_in; exit 2; }
        exit 0
      fi
      ok "Argo CD already reads the built-in forge and every Application is Synced and Healthy, read twice ${SETTLE_S}s apart. Nothing to do."
      exit 0
    fi
  fi
  die "Argo CD's root already reads the built-in forge, but not every Application is settled:
$(sed -n 's/^BAD /         /p' <<<"$RESULT")
       Nothing was touched. Fix those, or re-run once they settle."
fi
[[ "$ROOT_SRC" == "$FROM_N" ]] || die "Argo CD's root Application reads ${ROOT_SRC}, not --from (${FROM_N}).
       This moves the repository Argo CD reads. Nothing was touched."
ok "Argo CD's root reads $FROM"
[[ "$ROOT_REV" == "$SITE_HEAD" ]] || die "Argo CD is synced to ${ROOT_REV:0:12}, but $SITE is at ${SITE_HEAD:0:12}.
       Pull (or push) so your checkout is exactly what Argo CD reads. Nothing was touched."
ok "your checkout is the revision Argo CD is synced to"
if grep -q '^BAD ' "$TMPD/before.txt"; then
  die "not every Application is Synced and Healthy, so the check after the move could not tell what the move did:
$(sed -n 's/^BAD /         /p' "$TMPD/before.txt")
       Nothing was touched. Settle them first, or name each one you accept as it is with --accept-unsettled APP."
fi
ok "$(sed -n 's/^APPS \([0-9]*\) READ_FROM \([0-9]*\)$/\1 Applications Synced and Healthy, \2 of them read the site repository/p' "$TMPD/before.txt")"

# ---------------------------------------------------------------- the old repository
# Read now, with the credential and the CA the off-site copy will use, so a certificate this
# machine cannot verify stops the move here, before anything is written, not after the cutover.
if ! $NO_OFFSITE; then
  say "The old repository"
  FROM_HOST="${FROM#*://}"; FROM_HOST="${FROM_HOST%%/*}"
  FROM_HDR="Authorization: Basic $(printf '%s:%s' "$(sed -n 1p "$FROM_CREDS")" "$(sed -n 2p "$FROM_CREDS")" | base64 | tr -d '\n')"
  if ( [[ -z "$FROM_CA" ]] || export GIT_SSL_CAINFO="$FROM_CA"
       GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraHeader GIT_CONFIG_VALUE_0="$FROM_HDR" GIT_TERMINAL_PROMPT=0 \
         git ls-remote "$FROM" refs/heads/main ) > "$TMPD/from.refs" 2> "$TMPD/from.err"; then
    if [[ -n "$FROM_CA" ]]; then ok "$FROM answers to the credential you gave; its certificate verifies against $FROM_CA"
    else ok "$FROM answers to the credential you gave"; fi
  else
    WHY="$(grep -v '^[[:space:]]*$' "$TMPD/from.err" | tail -1)"
    if grep -qi 'certificate' "$TMPD/from.err"; then
      [[ -z "$FROM_CA" ]] || die "--from-ca $FROM_CA does not verify the certificate of ${FROM_HOST}:
         ${WHY}
       Give the CA that signed it (PEM). Nothing was touched."
      die "cannot verify the certificate of ${FROM_HOST}:
         ${WHY}
       If a private CA signed it, give that CA as --from-ca FILE (PEM): this command reads $FROM with it,
       and bootstrap-forge's --offsite-git-ca gets it, so the forge's push mirror trusts it too. Nothing was touched."
    fi
    die "cannot read $FROM with --from-credentials ${FROM_CREDS}:
         ${WHY}
       The token must be able to read and push it. Nothing was touched."
  fi
fi

# ---------------------------------------------------------------- an earlier forge
say "The built-in forge"
FORGE_MAIN=""
if kubectl "${K[@]}" -n "$FORGE_NS" get secret "${RELEASE}-admin" -o name >/dev/null 2>&1; then
  forge_forward
  FORGE_MAIN="$(fgit ls-remote "$FORGE_GIT" refs/heads/main 2>/dev/null | awk 'NR==1{print $1}' || true)"
  if [[ -n "$FORGE_MAIN" ]]; then ok "a built-in forge is installed; its site repository's main is ${FORGE_MAIN:0:12}"
  else ok "a built-in forge is installed; its site repository holds nothing yet"; fi
  kill "$PF_PID" 2>/dev/null || true; PF_PID=""
else
  ok "no built-in forge yet: this command installs it"
fi

# ---------------------------------------------------------------- the migration commit
say "The migration commit (in a scratch copy; your checkout is not changed)"
TREE="$TMPD/tree"
git clone -q --no-local "$SITE" "$TREE"
python3 - "$TREE" "$FROM_N" "$IN_CLUSTER" > "$TMPD/rewrite.txt" <<'PY'
import os, re, sys
root, from_n, new = sys.argv[1:4]
def norm(u):
    u = u.strip().strip('"').strip("'")
    m = re.match(r'^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$', u)
    return (m.group(1).lower() + "/" + m.group(2)) if m else u
line_re = re.compile(r'^(\s*(?:-\s+)?repoURL:\s*)(["\']?)([^\s"\'#]+)\2(\s*(?:#.*)?)$')
files = lines = 0; other = {}
for d, dirs, names in os.walk(root):
    dirs[:] = [x for x in dirs if x != ".git"]
    for n in names:
        if not n.endswith((".yaml", ".yml")): continue
        p = os.path.join(d, n)
        try: src = open(p, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError): continue
        out, hit = [], 0
        for l in src.split("\n"):
            m = line_re.match(l)
            if m and norm(m.group(3)) == from_n:
                l = m.group(1) + new + m.group(4); hit += 1
            elif m and "/" in m.group(3) and not m.group(3).startswith(("oci://",)):
                other[m.group(3)] = other.get(m.group(3), 0) + 1
            out.append(l)
        if hit:
            open(p, "w", encoding="utf-8").write("\n".join(out)); files += 1; lines += hit
print("REWROTE %d %d" % (files, lines))
for u, c in sorted(other.items()): print("KEPT %d %s" % (c, u))
PY
read -r _ NFILES NLINES < <(grep '^REWROTE ' "$TMPD/rewrite.txt")
[[ "$NLINES" -gt 0 ]] || die "no repoURL in $SITE names $FROM. Nothing was touched."
grep -q "$IN_CLUSTER" "$TREE/bootstrap/root.yaml" || die "bootstrap/root.yaml has no repoURL naming $FROM, so the root could not be cut over. Nothing was touched."
ok "$NLINES repoURL line(s) in $NFILES file(s) now name $IN_CLUSTER"
if grep -q '^KEPT ' "$TMPD/rewrite.txt"; then
  info "left as they are (other repositories):"
  sed -n 's/^KEPT \([0-9]*\) \(.*\)$/      \2 (\1)/p' "$TMPD/rewrite.txt"
fi

# bootstrap-forge connects sign-in, and with it installs the approvers watcher, unless the site has no identity
# layer or --no-sign-in is passed to it. Then it writes two switches into the site's values and commits them on top
# of the migration commit. They go into the migration commit instead, so the forge's main is that ONE commit on the
# site's history, as the page says.
WATCH_ON=""
if [[ -f "$TREE/bootstrap/applications/tockmox-identity.yaml" ]]; then
  WATCH_ON=watch
  for a in "${PASS[@]+"${PASS[@]}"}"; do [[ "$a" != --no-sign-in ]] || WATCH_ON=""; done
fi

# The built-in values. Line edits, each refusing an ambiguous file rather than guessing.
python3 - "$TREE" "$WATCH_ON" > "$TMPD/values.txt" <<'PY'
import os, re, sys
root = sys.argv[1]
watch = sys.argv[2] == "watch"
def watch_flag(ls, parent, end, ind, label):
    # bootstrap-forge's site_flag, line for line: a KEY already at that indent anywhere is the operator's; otherwise
    # it goes on the line after the first `enabled: true` inside the block the parent line opens
    if any(re.match(r'^%sapproverWatch:' % ind, l) for l in ls):
        print("KEEP %s.approverWatch (already set)" % label); return
    p = next((i for i, l in enumerate(ls) if re.match(parent, l)), None)
    if p is not None:
        for i in range(p + 1, len(ls)):
            if re.match(r'^%senabled: *true' % ind, ls[i]):
                ls.insert(i + 1, ind + "approverWatch: true")
                print("ADD %s.approverWatch: true (bootstrap-forge installs the approvers watcher)" % label); return
            if re.match(end, ls[i]):
                break
    print("SKIP %s.approverWatch (no block with enabled: true for it; bootstrap-forge warns)" % label)
def rd(p):
    p = os.path.join(root, p)
    return open(p, encoding="utf-8").read().split("\n") if os.path.exists(p) else None
def wr(p, ls):
    t = "\n".join(ls)
    open(os.path.join(root, p), "w", encoding="utf-8").write(t if t.endswith("\n") else t + "\n")
def block(ls, top):  # (start, end) of a top-level key's block
    s = next((i for i, l in enumerate(ls) if re.match(r'^%s:\s*(#.*)?$' % re.escape(top), l)), None)
    if s is None: return None
    e = next((i for i in range(s + 1, len(ls)) if re.match(r'^[^\s#]', ls[i])), len(ls))
    return s, e
g = rd("site/values/global.yaml")
if g is None:
    print("FAIL site/values/global.yaml is missing")
else:
    b = block(g, "global")
    if not b:
        print("FAIL site/values/global.yaml has no global: block")
    else:
        idx = [i for i in range(b[0] + 1, b[1]) if re.match(r'^  siteForge:', g[i])]
        if idx:
            g[idx[0]] = re.sub(r'^(  siteForge:\s*)\S+', r'\1built-in', g[idx[0]]); print("SET global.siteForge: built-in")
        else:
            g.insert(b[0] + 1, "  siteForge: built-in   # the site repository is in the built-in forge (move-in-forge)")
            print("ADD global.siteForge: built-in")
        wr("site/values/global.yaml", g)
if os.path.exists(os.path.join(root, "bootstrap/applications/tockmox-identity.yaml")):
    v = rd("site/values/identity.yaml") or []
    b = block(v, "sso")
    if not b:
        v += ["", "# The built-in site forge's sign-in (move-in-forge).", "sso:", "  apps:", "    forge:", "      enabled: true"]
        print("ADD sso.apps.forge.enabled: true")
    else:
        a = next((i for i in range(b[0] + 1, b[1]) if re.match(r'^  apps:\s*(#.*)?$', v[i])), None)
        if a is None:
            if any(re.match(r'^  apps:', v[i]) for i in range(b[0] + 1, b[1])):
                print("FAIL site/values/identity.yaml writes sso.apps on one line; add forge: {enabled: true} to it by hand")
                a = -1
            else:
                v[b[0] + 1:b[0] + 1] = ["  apps:", "    forge:", "      enabled: true"]; print("ADD sso.apps.forge.enabled: true")
        if a is not None and a >= 0:
            ae = next((i for i in range(a + 1, b[1]) if re.match(r'^ {0,3}\S', v[i])), b[1])
            f = next((i for i in range(a + 1, ae) if re.match(r'^    forge:', v[i])), None)
            if f is None:
                v[a + 1:a + 1] = ["    forge:", "      enabled: true"]; print("ADD sso.apps.forge.enabled: true")
            else:
                fe = next((i for i in range(f + 1, ae) if re.match(r'^ {0,5}\S', v[i])), ae)
                en = [i for i in range(f + 1, fe) if re.match(r'^      enabled:', v[i])]
                if en: v[en[0]] = "      enabled: true"
                else: v.insert(f + 1, "      enabled: true")
                print("SET sso.apps.forge.enabled: true")
    if watch:
        watch_flag(v, r'^    forge:', r'^([^ #]|  [^ ]|    [^ ])', '      ', "sso.apps.forge")
    wr("site/values/identity.yaml", v)
else:
    print("SKIP sso.apps.forge (no identity layer)")
if os.path.exists(os.path.join(root, "bootstrap/applications/tockmox-observability.yaml")):
    v = rd("site/values/observability.yaml") or []
    b = block(v, "siteForge")
    if not b:
        v += ["", "# site.forge is built-in: alert when its off-site copy falls behind (move-in-forge).", "siteForge:", "  enabled: true"]
        print("ADD siteForge.enabled: true")
    else:
        en = [i for i in range(b[0] + 1, b[1]) if re.match(r'^  enabled:', v[i])]
        if en: v[en[0]] = "  enabled: true"
        else: v.insert(b[0] + 1, "  enabled: true")
        print("SET siteForge.enabled: true")
    if watch:
        watch_flag(v, r'^siteForge:', r'^[^ #]', '  ', "siteForge")
    wr("site/values/observability.yaml", v)
else:
    print("SKIP siteForge (no observability layer)")
PY
grep -q '^FAIL ' "$TMPD/values.txt" && die "$(sed -n 's/^FAIL //p' "$TMPD/values.txt" | head -1). Nothing was touched."
sed -n 's/^\(ADD\|SET\) \(.*\)$/  ✓ \2/p; s/^SKIP \(.*\)$/    skipped: \1/p; s/^KEEP \(.*\)$/    left as it is: \1/p' "$TMPD/values.txt"

# One commit, deterministic: the parent's date, a fixed author, a fixed message.
PDATE="$(git -C "$TREE" log -1 --format=%cI)"
git -C "$TREE" add -A
GIT_AUTHOR_DATE="$PDATE" GIT_COMMITTER_DATE="$PDATE" git -C "$TREE" \
  -c user.name="Tockmox installer" -c user.email="installer@${RELEASE}.invalid" -c commit.gpgsign=false \
  commit -q -m "Move the site repository into the built-in forge

Every repoURL that named ${FROM} names the built-in forge's in-cluster
address instead, and the built-in forge's values are on. The history before
this commit is the site's history on ${FROM}, unchanged." \
  || die "could not make the migration commit"
MIG="$(git -C "$TREE" rev-parse HEAD)"
ok "migration commit ${MIG:0:12} on top of ${SITE_HEAD:0:12} ($(git -C "$TREE" diff --name-only HEAD~1 | grep -c .) files)"

# An earlier run's forge: carry on from what it holds, or refuse another site's history.
if [[ -n "$FORGE_MAIN" ]]; then
  forge_forward
  fgit -C "$TREE" fetch -q "$FORGE_GIT" "+refs/heads/main:refs/remotes/forge/main" || die "cannot read the forge's main"
  kill "$PF_PID" 2>/dev/null || true; PF_PID=""
  if [[ "$FORGE_MAIN" == "$MIG" ]] || git -C "$TREE" merge-base --is-ancestor "$MIG" "$FORGE_MAIN"; then
    git -C "$TREE" reset -q --hard "$FORGE_MAIN"
    ok "the forge already holds this move (main ${FORGE_MAIN:0:12}); carrying on from there"
  elif git -C "$TREE" merge-base --is-ancestor "$FORGE_MAIN" "$MIG"; then
    ok "the forge holds an earlier point of this site's history; bootstrap-forge moves it forward"
  else
    die "the built-in forge already holds other history (main ${FORGE_MAIN:0:12} is not this site's).
       Refusing to overwrite it. Nothing was touched."
  fi
fi

if $DRY_RUN; then
  say "Dry run: nothing was changed"
  info "would: keep a copy of Argo CD's credential for $FROM, install the forge with the migrated site in it,"
  info "       apply bootstrap/root.yaml from it, wait up to ${WAIT_S}s for every Application to read the forge, Synced"
  info "       and Healthy, with nothing pruned, and connect the forge's sign-in when your site has Authentik"
  $NO_OFFSITE || info "       then make $FROM the off-site copy: the forge pushes main there${FROM_CA:+, trusting $FROM_CA}"
  info "the migration commit's diff:"
  git -C "$TREE" diff --stat HEAD~1 | sed 's/^/      /'
  exit 0
fi

# ---------------------------------------------------------------- writes begin
say "Keeping Argo CD able to read $FROM during the cutover"
CRED_COPY=""
kubectl "${K[@]}" -n "$ARGO_NS" get secret -l argocd.argoproj.io/secret-type=repository -o json > "$TMPD/repo-secrets.json" 2>/dev/null \
  || die "cannot list Argo CD's repository Secrets in ${ARGO_NS}"
SRC_SECRET="$(python3 - "$TMPD/repo-secrets.json" "$FROM_N" <<'PY'
import base64, json, re, sys
def norm(u):
    m = re.match(r'^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$', u.strip())
    return (m.group(1).lower() + "/" + m.group(2)) if m else u
for s in json.load(open(sys.argv[1])).get("items", []):
    url = base64.b64decode(s.get("data", {}).get("url", "")).decode(errors="replace")
    if norm(url) == sys.argv[2]:
        print(s["metadata"]["name"]); break
PY
)"
if [[ -n "$SRC_SECRET" ]]; then
  CRED_COPY="tockmox-site-repo-before-move"
  kubectl "${K[@]}" -n "$ARGO_NS" get secret "$SRC_SECRET" -o json | python3 -c '
import json, sys
s = json.load(sys.stdin)
m = s["metadata"]
s["metadata"] = {"name": sys.argv[1], "namespace": m["namespace"],
                 "labels": {"argocd.argoproj.io/secret-type": "repository", "app.kubernetes.io/managed-by": "tockmox-install"}}
print(json.dumps(s))' "$CRED_COPY" | kubectl "${K[@]}" apply -f - >/dev/null || die "cannot write ${ARGO_NS}/${CRED_COPY}"
  ok "${ARGO_NS}/${CRED_COPY}: a copy of ${SRC_SECRET}, removed again once the move is checked"
else
  warn "no Argo CD repository Secret names $FROM (a public repository, or a credential template): nothing to keep"
fi

say "Installing the built-in forge and pushing the site to it"
BF=(--site "$TREE" --context "$CONTEXT" --yes-context "$CONTEXT" --yes-server "$SERVER" --no-prompt
    --namespace "$FORGE_NS" --argocd-namespace "$ARGO_NS" --replace-argocd-credential --inside-move "$SITE")
bash "$BOOTSTRAP" "${BF[@]}" "${PASS[@]+"${PASS[@]}"}" \
  || die "bootstrap-forge stopped (above). Argo CD still reads $FROM; nothing was cut over. Fix what it says and run this again."
FORGE_MAIN="$(git -C "$TREE" rev-parse HEAD)"   # bootstrap-forge checked the forge's main equals it
ok "the forge holds the site's whole history; main is ${FORGE_MAIN:0:12}"

say "The cutover"
# A root made with `kubectl create`, or by an Argo CD, lacks the record `kubectl apply` keeps of what it last applied,
# and apply warns about that. set-last-applied writes the record, and only that, first.
REC="$(kubectl "${K[@]}" -n "$ARGO_NS" get applications.argoproj.io "$ROOT_APP" -o go-template='{{with .metadata.annotations}}{{if index . "kubectl.kubernetes.io/last-applied-configuration"}}{{"yes"}}{{end}}{{end}}' 2>/dev/null)" \
  || die "cannot read the root Application. Argo CD still reads $FROM."
[[ -n "$REC" ]] || kubectl "${K[@]}" apply set-last-applied --create-annotation=true -f "$TREE/bootstrap/root.yaml" >/dev/null \
  || die "cannot prepare the root Application. Argo CD still reads $FROM."
kubectl "${K[@]}" apply -f "$TREE/bootstrap/root.yaml" >/dev/null || die "cannot apply the root Application. Argo CD still reads $FROM."
ok "root Application applied from the migrated tree"

# settle_wait: read every Application until two reads in a row, SETTLE_S apart, are clean, or WAIT_S
# passes. Sets RESULT (the last read's verdict) and CLEAN (2 when settled). The move runs it after the
# cutover and again as its very last step, after everything that can change an Application.
settle_wait() {
  local deadline
  deadline=$(( $(date +%s) + WAIT_S )); RESULT=""; CLEAN=0
  while :; do
    settle_read "$FORGE_MAIN"
    if grep -q '^OK$' <<<"$RESULT"; then CLEAN=$(( CLEAN + 1 )); else CLEAN=0; fi
    [[ "$CLEAN" -ge 2 ]] && break
    # A first clean read is always confirmed, even past the deadline; anything else stops there.
    [[ "$CLEAN" -eq 1 || "$(date +%s)" -lt "$deadline" ]] || break
    if [[ "$CLEAN" -eq 1 ]]; then sleep "$SETTLE_S"; else sleep "${TOCKMOX_TEST_POLL_S:-10}"; fi
  done
}

say "Checking every Application (up to ${WAIT_S}s; settled means two clean reads in a row, ${SETTLE_S}s apart)"
settle_wait
if [[ "$CLEAN" -lt 2 ]]; then
  err "the cutover did not settle within ${WAIT_S}s:"
  sed -n 's/^BAD /         /p' <<<"$RESULT" >&2
  info "nothing was undone. To point Argo CD back at $FROM (your checkout was never changed):"
  info "  kubectl --context $CONTEXT apply -f $SITE/bootstrap/root.yaml"
  [[ -z "$CRED_COPY" ]] || info "Argo CD can still read it: ${ARGO_NS}/${CRED_COPY} is kept until the move is checked."
  info "or wait and run this command again: it carries on from the forge's main and checks again."
  exit 1
fi
# Not the success line: the off-site pass below runs bootstrap-forge again (it upgrades the forge and
# connects its sign-in), which can set an Application syncing again, so the move is called done only
# after the last check, at the end.
ok "the cutover settled: every Application reads the forge, read twice ${SETTLE_S}s apart"
if [[ -n "$CRED_COPY" ]]; then
  if kubectl "${K[@]}" -n "$ARGO_NS" delete secret "$CRED_COPY" >/dev/null 2>&1; then ok "${ARGO_NS}/${CRED_COPY} removed"
  else warn "could not remove ${ARGO_NS}/${CRED_COPY}; delete it by hand"; fi
fi

# Before the off-site copy, so a copy that fails does not leave the forge without its sign-in; the source is in the
# forge's database, which the off-site pass keeps.
SIGN_IN=none
if [[ -n "$WATCH_ON" ]]; then   # the same rule as bootstrap-forge's own: an identity layer, and no --no-sign-in
  say "The forge's sign-in (it can take a few minutes: Authentik has to learn about the forge first)"
  if connect_sign_in "$TREE"; then SIGN_IN=yes
  else SIGN_IN=no; warn "not connected yet; the rest of the move goes on, and the end says how to finish it"; fi
fi

if ! $NO_OFFSITE; then
  say "Making $FROM the off-site copy (bootstrap-forge again)"
  # The recovery kit is the first run's; this run's kit goes to a scratch file that is removed on exit,
  # because bootstrap-forge refuses to overwrite a kit and the forge's secrets have not changed.
  PASS2=(); prev=""
  for a in "${PASS[@]+"${PASS[@]}"}"; do
    if [[ "$prev" == --kit-out ]]; then PASS2+=("$TMPD/second-run-kit"); else PASS2+=("$a"); fi
    prev="$a"
  done
  OS_CA=(); [[ -z "$FROM_CA" ]] || OS_CA=(--offsite-git-ca "$FROM_CA")
  if ! bash "$BOOTSTRAP" "${BF[@]}" --scratch-kit --offsite-git "$FROM" --offsite-git-credentials "$FROM_CREDS" "${OS_CA[@]+"${OS_CA[@]}"}" "${PASS2[@]+"${PASS2[@]}"}"; then
    err "the move is done and checked, but $FROM is not the off-site copy yet (above). Make it so with:"
    info "  $HERE/tockmox-install.sh bootstrap-forge --site <a clone of the forge's main> --context $CONTEXT \\"
    info "    --offsite-git $FROM --offsite-git-credentials $FROM_CREDS ${FROM_CA:+--offsite-git-ca $FROM_CA }--kit-out <a NEW file> <your other options>"
    [[ "$SIGN_IN" != no ]] || { err "and the forge's sign-in is not connected."; finish_sign_in; }
    exit 2
  fi
fi

# The last check: nothing that can change an Application runs after it, and the success line is
# printed only once it passes, so whatever reads Argo CD next reads it settled.
say "Checking every Application again, after the last change (up to ${WAIT_S}s; two clean reads in a row, ${SETTLE_S}s apart)"
settle_wait
if [[ "$CLEAN" -lt 2 ]]; then
  err "the cutover settled, but not every Application settled again within ${WAIT_S}s after the steps that followed it:"
  sed -n 's/^BAD /         /p' <<<"$RESULT" >&2
  info "nothing was undone. Argo CD reads the built-in forge; wait and run this command again:"
  info "it reads every Application twice and says Nothing to do once they settle."
  exit 1
fi
ok "every Application reads the built-in forge, Synced and Healthy, and nothing was pruned"

if [[ "$SIGN_IN" == no ]]; then
  err "the site is moved, but one step is missing: the forge's sign-in is not connected, so nobody can sign in to the"
  err "forge, and Save and Approve in the console do not work."
  finish_sign_in
  exit 2
fi

say "Done"
if $NO_OFFSITE; then
  info "$FROM is left as it is. Argo CD no longer reads it: a change merged there does not reach the cluster."
  if [[ " ${PASS[*]+"${PASS[*]}"} " != *" --offsite-"* ]]; then
    warn "there is no copy of the site off this cluster: losing the cluster loses the site's history, and the console says
       so (No off-site copy). docs/deployment/install.md, \"Optional: keep a copy of your site repository elsewhere\"."
  fi
else
  info "$FROM is now the off-site copy: the forge pushes main to it after every change."
  info "The token you gave must be allowed to push main there directly (a branch rule or ruleset bypass)."
  info "Block force-pushes and direct pushes to its main there for everyone but the token you gave,"
  info "so a rewrite is refused (site-forge.md, Moving a site in)."
fi
HOST="$(kubectl "${K[@]}" -n "$FORGE_NS" get ingress "$RELEASE" -o jsonpath='{.spec.rules[0].host}' 2>/dev/null || true)"
if [[ -n "$HOST" ]]; then
  TLS="$(kubectl "${K[@]}" -n "$FORGE_NS" get ingress "$RELEASE" -o jsonpath='{.spec.tls[0].secretName}' 2>/dev/null || true)"
  FORGE_WEB="http${TLS:+s}://${HOST}"
  info "Your checkout still points at $FROM. Work from the forge from now on: in the console,"
  info "Platform > Settings and Platform > Changes, or in a clone (site-forge.md, \"Changing your site\"):"
  info "  git clone ${FORGE_WEB}/${ORG}/${REPO}.git"
  info "Your browser and this workstation must be able to find ${HOST}."
else
  info "Your checkout still points at $FROM. This forge has no address outside the cluster, because it has no sign-in."
fi
info "Keep the recovery kit somewhere that is not this cluster."
info "The forge runs no CI; workflows on $FROM no longer gate a change. site-forge.md says what that means."
