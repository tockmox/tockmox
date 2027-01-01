#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The installer's own test tier. Hermetic: no cluster, no network, no shared
# state. Per-commit cadence, per testing-standard.md rule 6.
#
# WHY A NEW TIER RATHER THAN A PATH SCRIPT. tests/executed-docs asks "do the
# instructions work" by extracting commands from a page and running them against
# a live cluster. This asks a different question: "does the installer, as a
# program, behave?" It needs no cluster, so folding it into a nightly
# cluster-backed job would make a one-second check wait on a twenty-minute one
# and inherit its substrate blockers.
#
# The two defects this tier was written after, both found 2026-09-10 and both
# invisible to all 31 static gates:
#
#   1. The interactive path died on `DEF_SC: unbound variable` after nine
#      answered questions. README.md's quickstart lists interactive FIRST, so
#      the first command the project advertises could not complete. It survived
#      because every proof run this project has made used --config.
#   2. --no-cluster did not skip the cluster preflight when a cluster happened
#      to be reachable, so preparing a site repo ahead of a cluster failed on a
#      workstation whose kubeconfig pointed anywhere at all.
#
# Both are behaviours, not artefacts in the tree, which is why static analysis
# could not reach them. Assertions below are the executed-docs vocabulary ...
# artefact, read, expected, actual ... because one assertion vocabulary across
# the project is worth more than a second one tuned to this tier.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"
INSTALLER="$REPO_ROOT/install/tockmox-install.sh"
ANSWERS="$HERE/fixtures/interactive-answers.txt"
PARITY_CFG="$HERE/fixtures/parity.yaml"
DRIVE="$HERE/lib/pty-drive.py"

# shellcheck source=../executed-docs/lib/assert.sh
. "$HERE/../executed-docs/lib/assert.sh"

command -v python3 >/dev/null 2>&1 || {
  echo "run.sh: python3 is required to drive a pty. Refusing rather than skipping:" >&2
  echo "  a tier that reports success having examined nothing is the failure" >&2
  echo "  testing-standard.md rule 1 is about." >&2
  exit 2
}

WORK="$(mktemp -d "${TMPDIR:-/tmp}/tockmox-installer-test.XXXXXX")"
cleanup() { [ "${TOCKMOX_KEEP_WORK:-0}" = "1" ] || rm -rf "$WORK"; }
trap cleanup EXIT
[ "${TOCKMOX_KEEP_WORK:-0}" = "1" ] && echo "work dir kept: $WORK"

# ---------------------------------------------------------------- hermeticity
# STUBS, so this tier makes no network call and reaches no cluster.
#
# `git` always fails. The installer resolves tockmox.revision against the remote
# and WARNS when it cannot reach it ... a documented degradation for air-gapped
# operators. Stubbing git exercises that branch and makes the run offline and
# deterministic in the same move. Without this, the result depends on whether
# the runner can reach GitHub and on whether the tag under test exists yet,
# which is two sources of flake, and "a flaky gate is worse than a missing one".
#
# `kubectl` is stubbed per-test rather than globally, because two of the tests
# below are ABOUT what happens when a cluster is or is not reachable.
STUB="$WORK/stub"; mkdir -p "$STUB"
printf '#!/bin/sh\nexit 1\n' > "$STUB/git"; chmod +x "$STUB/git"

stub_kubectl_reachable_without_argocd() {
  cat > "$STUB/kubectl" <<'EOF'
#!/bin/sh
# A cluster that answers, and is not the one you are about to build: no argocd
# namespace. This is the shape of a workstation with a merged kubeconfig.
case "$*" in
  *"version -o json"*)        echo '{"clientVersion":{"gitVersion":"v1.30.0"}}'; exit 0 ;;
  *"config current-context"*) echo "somebody-elses-cluster"; exit 0 ;;
  *)                          exit 1 ;;
esac
EOF
  chmod +x "$STUB/kubectl"
}
stub_kubectl_unreachable() {
  printf '#!/bin/sh\nexit 1\n' > "$STUB/kubectl"; chmod +x "$STUB/kubectl"
}
unstub_kubectl() { rm -f "$STUB/kubectl"; }

# PATH with the stubs in front. Note what is NOT inherited: a real KUBECONFIG
# cannot matter, because the stub answers before any config is read.
export PATH="$STUB:$PATH"
export NO_COLOR=1

# drive_interactive <cwd> <extra installer args...>  -> transcript on stdout,
# exit status in DRIVE_STATUS. Never `set -e`-aborts on a non-zero child: a
# refusal is a result this tier asserts on, not an accident.
DRIVE_STATUS=0
drive_interactive() {
  local cwd="$1"; shift
  mkdir -p "$cwd"
  set +e
  ( cd "$cwd" && python3 "$DRIVE" --answers "$ANSWERS" --timeout 60 -- \
      bash "$INSTALLER" "$@" ) >"$WORK/transcript.txt" 2>"$WORK/transcript.err"
  DRIVE_STATUS=$?
  set -e
  cat "$WORK/transcript.txt"
}

run_config() {
  local cwd="$1"; shift
  mkdir -p "$cwd"
  set +e
  ( cd "$cwd" && bash "$INSTALLER" "$@" ) >"$WORK/cfg-out.txt" 2>&1
  CONFIG_STATUS=$?
  set -e
}

path_begin "I1" "install/tockmox-install.sh, interactive, driven under a pty"
parity_caveat \
  "Runs on the CI runner's bash and python3, not on macOS bash 3.2 + zsh." \
  "The installer is bash and declares its own floor; this tier does not prove the floor." \
  "No cluster is involved, so nothing here is evidence that a generated site SYNCS."
does_not_prove \
  "that the generated site repository is CORRECT against the charts (the charts job renders it)" \
  "that the prompts ASK THE RIGHT QUESTIONS ... only that answering them produces a site" \
  "anything about the four steps after the installer, which are install.md's territory" \
  "that a reader understands any prompt; a fixture is not an operator"

# ---------------------------------------------------------------------- I1
# The regression that matters: a default interactive run finishes and writes a
# site. Asserted on the ARTEFACT the run is supposed to produce, not on the exit
# code, because the crash this replaces happened AFTER nine prompts succeeded.
SITE_I="$WORK/interactive"
drive_interactive "$SITE_I" --no-cluster >/dev/null

assert_artifact \
  "interactive run's generated global.yaml names the domain that was typed" \
  "awk -F': ' '/internalDomain:/ {print \$2}' '$SITE_I/tockmox-site/site/values/global.yaml' 2>/dev/null" \
  "int.example.test"

assert_artifact \
  "interactive run derives the storage class from the layers it installs" \
  "awk -F': ' '/^  storageClass:/ {print \$2}' '$SITE_I/tockmox-site/site/values/global.yaml' 2>/dev/null" \
  "longhorn"

assert_artifact \
  "interactive run writes one Application per layer plus site-apps and site-secrets" \
  "ls '$SITE_I/tockmox-site/bootstrap/applications' 2>/dev/null | wc -l | tr -d ' '" \
  "11"

# THE PLACEHOLDER COUNT IS A PUBLISHED NUMBER AND IT HAS DRIFTED TWICE.
# `install.md` prints it, tells the reader to note it, and asks them to check it
# again two sections later ... so a reader comparing their own correct output
# against a stale table concludes their site is wrong. It moved when `site-apps`
# was added and again when `site-secrets` was, and on the second occasion the
# page stated the old value in two different sentences for a day.
# It cannot be pinned in tools/doc-claims.txt: it is a property of a GENERATED
# site (one per enabled layer, plus root, site-apps, site-secrets, the README
# and one switch file per application) rather than a constant of the tree, and no cheap shell test over this
# repository measures it. Here there IS a generated site, so here is where it
# belongs. Bump both numbers together when a layer or an Application is added.
assert_artifact \
  "every file carrying the placeholder is counted, bootstrap/, the README and the switch files alike" \
  "grep -rl PLACEHOLDER_SITE_REPO_URL '$SITE_I/tockmox-site' 2>/dev/null | wc -l | tr -d ' '" \
  "18"

assert_artifact \
  "twelve of those are under bootstrap/, so a bootstrap-scoped sed leaves one behind" \
  "grep -rl PLACEHOLDER_SITE_REPO_URL '$SITE_I/tockmox-site/bootstrap' 2>/dev/null | wc -l | tr -d ' '" \
  "12"

assert_artifact \
  "interactive run leaves no unbound-variable message in its transcript" \
  "grep -c 'unbound variable' '$WORK/transcript.txt' || true" \
  "0"

assert_artifact \
  "interactive run exits clean" \
  "echo $DRIVE_STATUS" \
  "0"

# The fixture's answer count must match the installer's prompt count, or every
# later answer is off by one and the failure reads as a validation bug.
assert_artifact \
  "fixture answers == prompts the installer asks" \
  "grep -c '^  ask ' '$INSTALLER'" \
  "$(grep -vc '^#' "$ANSWERS")"

# ---------------------------------------------------------------------- I1d
# The default is built-in since 0.9.0 (install.md leads with that route). The two
# fixtures answer `external` so the placeholder counts above stay measurable; here
# the same answers run with the site.forge answer left to its default, on BOTH
# routes, and the site must name the built-in forge with no placeholder anywhere.
path_begin "I1d" "a site.forge left to its default produces a built-in-forge site"
FORGE_IN_CLUSTER="http://tockmox-forge-http.tockmox-forge.svc.cluster.local:3000/tockmox/site.git"
ANSWERS_DEFAULT="$WORK/answers-default.txt"
# Blank the third answer (prompt 3, Site repository): Enter, which takes the default.
awk '/^#/ {print; next} {n++; if (n == 3) print ""; else print}' "$ANSWERS" > "$ANSWERS_DEFAULT"
SITE_ID="$WORK/interactive-default"
ANSWERS_SAVED="$ANSWERS"; ANSWERS="$ANSWERS_DEFAULT"
drive_interactive "$SITE_ID" --no-cluster >/dev/null
ANSWERS="$ANSWERS_SAVED"
assert_artifact \
  "I1d interactive, Enter at the site repository prompt: no file carries the placeholder" \
  "{ grep -rl PLACEHOLDER_SITE_REPO_URL '$SITE_ID/tockmox-site' 2>/dev/null || true; } | wc -l | tr -d ' '" \
  "0"
assert_artifact \
  "I1d interactive default: the root Application names the built-in forge's in-cluster address" \
  "grep -c '$FORGE_IN_CLUSTER' '$SITE_ID/tockmox-site/bootstrap/root.yaml' 2>/dev/null || true" \
  "1"
SITE_CD="$WORK/config-default"; mkdir -p "$SITE_CD"
grep -v '^  forge: external$' "$PARITY_CFG" > "$SITE_CD/tockmox.yaml"
assert_artifact \
  "I1d the config with site.forge removed differs from the fixture by that one line" \
  "diff '$PARITY_CFG' '$SITE_CD/tockmox.yaml' | grep -c '^< '" \
  "1"
run_config "$SITE_CD" --config tockmox.yaml --no-cluster
assert_artifact \
  "I1d --config with no site.forge: the installer says the site is built-in" \
  "grep -c 'site.forge is built-in' '$WORK/cfg-out.txt' || true" \
  "1"
assert_artifact \
  "I1d --config with no site.forge: no file carries the placeholder" \
  "{ grep -rl PLACEHOLDER_SITE_REPO_URL '$SITE_CD/tockmox-site' 2>/dev/null || true; } | wc -l | tr -d ' '" \
  "0"
assert_artifact \
  "I1d both default routes write the same site (interactive and --config agree on the default too)" \
  "diff -r '$SITE_ID/tockmox-site' '$SITE_CD/tockmox-site' >/dev/null 2>&1 && echo identical || diff -rq '$SITE_ID/tockmox-site' '$SITE_CD/tockmox-site' 2>&1 | head -5" \
  "identical"

# ---------------------------------------------------------------------- I2
path_begin "I2" "interactive and --config are equal routes, so they must agree"
SITE_C="$WORK/config"
mkdir -p "$SITE_C"
cp "$PARITY_CFG" "$SITE_C/tockmox.yaml"
run_config "$SITE_C" --config tockmox.yaml --no-cluster

assert_artifact \
  "--config route exits clean" \
  "echo $CONFIG_STATUS" \
  "0"

assert_artifact \
  "the two routes produce a byte-identical site repository" \
  "diff -r '$SITE_I/tockmox-site' '$SITE_C/tockmox-site' >/dev/null 2>&1 && echo identical || diff -rq '$SITE_I/tockmox-site' '$SITE_C/tockmox-site' 2>&1 | head -5" \
  "identical"

# ---------------------------------------------------------------------- I2b
# A NEW site keeps two people with one email address apart in the chat console:
# the installer writes sso.mergeAccountsByEmail: false. The chart's default stays
# true, so an existing site changes only when its owner says so. The value is
# read as YAML: the key must sit once, at the top level, or a later block wins.
path_begin "I2b" "a new site turns merging by email off; an existing site is left alone"
merge_value() { # ai.yaml
  printf '%s' "python3 -c \"
import re, sys, yaml
t = open('$1').read()
print(yaml.safe_load(t).get('sso', 'no sso block'), len(re.findall(r'(?m)^sso:', t)))\""
}
assert_artifact \
  "I2b a new site's ai.yaml sets sso.mergeAccountsByEmail to false, in one sso block" \
  "$(merge_value "$SITE_C/tockmox-site/site/values/ai.yaml")" \
  "{'mergeAccountsByEmail': False} 1"
assert_artifact \
  "I2b the new site passes the installer's own lint" \
  "bash '$INSTALLER' --lint '$SITE_C/tockmox-site' >/dev/null 2>&1 && echo clean || echo REFUSED" \
  "clean"
SITE_NI="$WORK/no-identity"
mkdir -p "$SITE_NI"; { cat "$PARITY_CFG"; printf 'layers:\n  identity: false\n'; } > "$SITE_NI/tockmox.yaml"
run_config "$SITE_NI" --config tockmox.yaml --no-cluster
assert_artifact \
  "I2b a site without the identity layer gets no sso block" \
  "$(merge_value "$SITE_NI/tockmox-site/site/values/ai.yaml")" \
  "no sso block 0"
SITE_OWN="$WORK/own-value"
mkdir -p "$SITE_OWN"; cp "$PARITY_CFG" "$SITE_OWN/tockmox.yaml"; cp -R "$SITE_C/tockmox-site" "$SITE_OWN/tockmox-site"
printf 'sso:\n  mergeAccountsByEmail: true\n' > "$SITE_OWN/tockmox-site/site/values/ai.yaml"
run_config "$SITE_OWN" --config tockmox.yaml --no-cluster
assert_artifact \
  "I2b running the installer again leaves an existing site's own value as it is" \
  "echo $CONFIG_STATUS; cat '$SITE_OWN/tockmox-site/site/values/ai.yaml'" \
  "$(printf '1\nsso:\n  mergeAccountsByEmail: true')"

# ---------------------------------------------------------------------- I3
path_begin "I3" "--no-cluster means do not check the cluster, even when one answers"
stub_kubectl_reachable_without_argocd
SITE_N="$WORK/nocluster"
mkdir -p "$SITE_N"; cp "$PARITY_CFG" "$SITE_N/tockmox.yaml"
run_config "$SITE_N" --config tockmox.yaml --no-cluster

assert_artifact \
  "--no-cluster writes a site repo despite a reachable cluster with no argocd namespace" \
  "test -f '$SITE_N/tockmox-site/bootstrap/root.yaml' && echo written || echo 'NOT WRITTEN'" \
  "written"

assert_artifact \
  "--no-cluster does not consult the cluster's context at all" \
  "grep -c 'somebody-elses-cluster' '$WORK/cfg-out.txt' || true" \
  "0"

# ---------------------------------------------------------------------- I4
path_begin "I4" "refusals name the setting, and the escape hatch is discoverable"
stub_kubectl_unreachable
SITE_U="$WORK/unreachable"
mkdir -p "$SITE_U"; cp "$PARITY_CFG" "$SITE_U/tockmox.yaml"
run_config "$SITE_U" --config tockmox.yaml

assert_artifact \
  "an unreachable cluster with no flag refuses, and the message names --no-cluster" \
  "grep -c -- '--no-cluster' '$WORK/cfg-out.txt' || true" \
  "1"

unstub_kubectl

# A malformed CIDR must be rejected by name. Asserting the MESSAGE, not the exit
# code: an early draft of the executed-docs selftest had four cases passing for
# the wrong reason because it read exit status, and the lesson transfers.
SITE_B="$WORK/badcidr"
mkdir -p "$SITE_B"
sed 's|lanCIDR: 192.168.77.0/24|lanCIDR: 192.168.77.0|' "$PARITY_CFG" > "$SITE_B/tockmox.yaml"
run_config "$SITE_B" --config tockmox.yaml --no-cluster

assert_artifact \
  "a malformed CIDR is refused by value" \
  "grep -o \"not a CIDR: '192.168.77.0'\" '$WORK/cfg-out.txt' | head -1" \
  "not a CIDR: '192.168.77.0'"

assert_artifact \
  "a refused config writes no partial site repository" \
  "test -e '$SITE_B/tockmox-site' && echo 'PARTIAL SITE WRITTEN' || echo none" \
  "none"

SITE_S="$WORK/badname"
mkdir -p "$SITE_S"
sed 's|name: ci-interactive|name: Not_A_Valid_Name|' "$PARITY_CFG" > "$SITE_S/tockmox.yaml"
run_config "$SITE_S" --config tockmox.yaml --no-cluster

assert_artifact \
  "an invalid site name is refused and the rule is stated" \
  "grep -c 'site.name must be lowercase alphanumeric and hyphens' '$WORK/cfg-out.txt' || true" \
  "1"

# Every value written into generated YAML is held to its shape. Each case changes
# one line of the parity config and must be refused with the setting named and no
# site written. `bad_value <label> <text to replace> <replacement> <message
# fragment>`; the replacement is done in bash, because BSD sed reads `\n` differently.
bad_value() {
  local label="$1" from="$2" to="$3" frag="$4" dir="$WORK/bad-$1" cfg
  mkdir -p "$dir"
  cfg="$(cat "$PARITY_CFG")"
  printf '%s\n' "${cfg/"$from"/$to}" > "$dir/tockmox.yaml"
  run_config "$dir" --config tockmox.yaml --no-cluster
  assert_artifact \
    "$label is refused and the message names the setting" \
    "grep -c -- '$frag' '$WORK/cfg-out.txt' || true" \
    "1"
  assert_artifact \
    "and the refused $label config wrote no site" \
    "test -e '$dir/tockmox-site' && echo 'SITE WRITTEN' || echo none" \
    "none"
}
PN=192.168.77   # the parity fixture's network, without a host part
bad_value pool        "range: $PN.200-$PN.210" "range: $PN.200" 'addressPool.range entries must be'
bad_value namespace   'namespace: argocd' 'namespace: true'          'argocd.namespace reads as a YAML'
bad_value timezone    'timezone: UTC' 'timezone: Mars Base/Alpha'    'global.timezone must be'
bad_value registry    'timezone: UTC' $'timezone: UTC\n  imageRegistry: [::1]:5000' 'global.imageRegistry must be'
bad_value storageclass 'storageClass: longhorn' 'storageClass: Long_Horn' 'global.storageClass must be'
bad_value autosync    'namespace: argocd' $'namespace: argocd\n  autoSync: True' 'argocd.autoSync must be exactly true or false'

# A flow list of pool entries is read per entry, and a stock site is unchanged.
SITE_L="$WORK/poollist"
mkdir -p "$SITE_L"
sed 's|range: .*|range: [192.0.2.50/32, 192.0.2.200-192.0.2.210]|' "$PARITY_CFG" > "$SITE_L/tockmox.yaml"
run_config "$SITE_L" --config tockmox.yaml --no-cluster
assert_artifact \
  "a flow list of a CIDR and a range is accepted and written as given" \
  "grep -c 'range: \[192.0.2.50/32, 192.0.2.200-192.0.2.210\]' '$SITE_L/tockmox-site/site/values/platform.yaml' || true" \
  "1"

SITE_Q="$WORK/quoted"
mkdir -p "$SITE_Q"
sed 's|storageClass: longhorn|storageClass: "yes"|' "$PARITY_CFG" > "$SITE_Q/tockmox.yaml"
run_config "$SITE_Q" --config tockmox.yaml --no-cluster
assert_artifact \
  "a class name YAML would read as a bool is written quoted" \
  "grep -c '^  storageClass: \"yes\"\$' '$SITE_Q/tockmox-site/site/values/global.yaml' || true" \
  "1"
assert_artifact \
  "a bare class name stays bare" \
  "grep -c '^  localStorageClass: local-path\$' '$SITE_Q/tockmox-site/site/values/global.yaml' || true" \
  "1"

# ---------------------------------------------------------------------- I5
path_begin "I5" "a second run over an existing site refuses; --force regenerates it byte-identically"
# DoD asserts that a second run "rotates nothing": the generated tree
# is a pure function of the config. That stays true under --force. WITHOUT it a
# second run now refuses (L1, 0.8.0 lab pass: a second --config, run for a grep,
# silently overwrote the policy.yaml the operator had edited by hand in install.md
# 1f, and tockmox-policy went to ComparisonError).
cp -R "$SITE_C/tockmox-site" "$WORK/config-first-run"
printf '# hand edit after the first run\n' >> "$SITE_C/tockmox-site/site/values/policy.yaml"
cp "$SITE_C/tockmox-site/site/values/policy.yaml" "$WORK/policy-edited.yaml"
run_config "$SITE_C" --config tockmox.yaml --no-cluster

assert_artifact \
  "a second run over an existing site exits non-zero" \
  "test $CONFIG_STATUS -ne 0 && echo refused || echo 'RAN ANYWAY'" \
  "refused"

assert_artifact \
  "the refusal names --force and the directory" \
  "grep -c -- 'already has files in it.*--force' '$WORK/cfg-out.txt' || true" \
  "1"

assert_artifact \
  "the refusal leaves a hand-edited values file untouched" \
  "cmp -s '$WORK/policy-edited.yaml' '$SITE_C/tockmox-site/site/values/policy.yaml' && echo untouched || echo OVERWRITTEN" \
  "untouched"

run_config "$SITE_C" --config tockmox.yaml --no-cluster --force

assert_artifact \
  "--force regenerates, and says it overwrites hand edits" \
  "grep -c -- '--force: regenerating' '$WORK/cfg-out.txt' || true" \
  "1"

assert_artifact \
  "a --force run produces a byte-identical site repository" \
  "diff -r '$WORK/config-first-run' '$SITE_C/tockmox-site' >/dev/null 2>&1 && echo identical || diff -rq '$WORK/config-first-run' '$SITE_C/tockmox-site' 2>&1 | head -5" \
  "identical"

# ---------------------------------------------------------------------- I5b
path_begin "I5b" "--dry-run counts the files that carry the placeholder as a real run does"
# L1 F-L1-1: the dry-run said 11, the real run wrote 13 (README.md and
# site-secrets.yaml were not counted). Compare the two, against a FRESH
# directory so neither refuses, and against the files on disk.
SITE_D="$WORK/dryrun"; mkdir -p "$SITE_D"; cp "$PARITY_CFG" "$SITE_D/tockmox.yaml"
run_config "$SITE_D" --config tockmox.yaml --no-cluster --dry-run
DRY_N="$(sed -n 's/.*carries PLACEHOLDER_SITE_REPO_URL in \([0-9]*\) files.*/\1/p' "$WORK/cfg-out.txt")"
SITE_R="$WORK/realrun"; mkdir -p "$SITE_R"; cp "$PARITY_CFG" "$SITE_R/tockmox.yaml"
run_config "$SITE_R" --config tockmox.yaml --no-cluster
REAL_N="$(sed -n 's/.*carries PLACEHOLDER_SITE_REPO_URL in \([0-9]*\) files.*/\1/p' "$WORK/cfg-out.txt")"
DISK_N="$(grep -rl PLACEHOLDER_SITE_REPO_URL "$SITE_R/tockmox-site" | wc -l | tr -d ' ')"

assert_artifact \
  "the dry run and the real run print the same placeholder count" \
  "test -n '$DRY_N' && test '$DRY_N' = '$REAL_N' && echo same || echo 'dry=$DRY_N real=$REAL_N'" \
  "same"

assert_artifact \
  "and that count is the number of files on disk that carry the placeholder" \
  "test '$REAL_N' = '$DISK_N' && echo '$DISK_N' || echo 'printed=$REAL_N disk=$DISK_N'" \
  "$DISK_N"

assert_artifact \
  "a dry run over an existing site writes nothing and only warns" \
  "(cd '$SITE_R' && bash '$INSTALLER' --config tockmox.yaml --no-cluster --dry-run 2>&1 | grep -c 'a real run would refuse without --force' || true)" \
  "1"

# ---------------------------------------------------------------------- I6
path_begin "I6" "the installer's publish-docs step never fails an install over documentation"
# The docs are published from the operator's checkout by tools/publish-docs.sh.
# Without the pinned generator that script exits 2 and changes nothing, and the
# installer's subcommand must turn that into a warning and exit 0. PYTHON points
# at a binary that does not exist, which is how build-docs.sh sees "no
# generator" without depending on what this runner has installed. kubectl is
# stubbed unreachable: a skipped publish must not need a cluster.
stub_kubectl_unreachable
set +e
PYTHON=/nonexistent/python3 bash "$INSTALLER" publish-docs --context ci-ctx >"$WORK/pd-out.txt" 2>&1
PD_STATUS=$?
set -e

assert_artifact   "publish-docs without the generator exits 0, a warning and not a failed install"   "echo $PD_STATUS"   "0"
assert_artifact   "the skip is said aloud, with the generator named as the cause"   "grep -c 'docs not published: the pinned documentation generator is absent' '$WORK/pd-out.txt' || true"   "1"
assert_artifact   "and the two commands that would publish are printed"   "grep -c 'tools/publish-docs.sh --context ci-ctx' '$WORK/pd-out.txt' || true"   "2"
assert_artifact   "the next-steps list of a generated site ends with the publish-docs step"   "grep -c 'publish-docs --context YOUR_KUBECONTEXT' '$WORK/cfg-out.txt' || true"   "1"

# ---------------------------------------------------------------------- I7
path_begin "I7" "--lint names a credentials namespace the policy layer does not admit to S3"
# The two keys live in different layers' files, so no chart can see both; this is
# the 0.8.0-rc1 greenfield's news/miniflux-db, which archived nothing once
# nodeOriginSources was set and read healthy throughout.
lint_site() { # dir platform-yaml policy-yaml
  mkdir -p "$1/site/values"
  printf '%s\n' "$2" > "$1/site/values/platform.yaml"
  printf '%s\n' "$3" > "$1/site/values/policy.yaml"
  set +e; bash "$INSTALLER" --lint "$1" >"$1/lint-out.txt" 2>&1; echo $? > "$1/lint-rc"; set -e
}
lint_site "$WORK/lint-miss" $'garage:\n  credentialsNamespaces:\n    - tockmox-ai\n    - tockmox-authentik\n    - news   # miniflux' \
  $'platformNetpol:\n  nodeOriginSources: [10.42.0.0/31]'
lint_site "$WORK/lint-ok" $'garage:\n  credentialsNamespaces: [tockmox-ai, "tockmox-authentik", news]' \
  $'platformNetpol:\n  nodeOriginSources: [10.42.0.0/31]\n  extraS3ClientNamespaces:\n    - news'
lint_site "$WORK/lint-off" $'garage:\n  credentialsNamespaces: [tockmox-ai, news]' \
  $'apps:\n  platform_netpol:\n    enabled: false'

assert_artifact "a credentials namespace missing from extraS3ClientNamespaces fails the lint" "cat '$WORK/lint-miss/lint-rc'" "1"
assert_artifact "and the message names the namespace and the key to add it to" \
  "grep -c 'garage.credentialsNamespaces names news, which policy.yaml does not admit.*platformNetpol.extraS3ClientNamespaces' '$WORK/lint-miss/lint-out.txt' || true" "1"
assert_artifact "listed in extraS3ClientNamespaces (flow and block lists, quoted names) it passes" "cat '$WORK/lint-ok/lint-rc'" "0"
assert_artifact "with the platform rules off there is no S3 rule to miss, and it passes" "cat '$WORK/lint-off/lint-rc'" "0"

# ---------------------------------------------------------------------- I8
path_begin "I8" "tockmox.repoURL and tockmox.revision cannot become git options or break the generated YAML"
# 0.8.6. Both values reach `git ls-remote` and every generated Application. A
# repoURL beginning with `-` is a git OPTION, and --upload-pack runs a command.
# The proof uses a git stub that RECORDS its arguments and then plays the part
# of git when it reads an option there: a stub that only failed would make a
# missing `--` and a present one look the same.
SITE_G="$WORK/gitinject"; mkdir -p "$SITE_G"
cat > "$STUB/git" <<EOF
#!/bin/sh
printf '%s\\n' "\$*" >> "$WORK/git-args.txt"
for a in "\$@"; do
  case "\$a" in --) break ;; --upload-pack=*) touch "$WORK/INJECTED" ;; esac
done
exit 1
EOF
chmod +x "$STUB/git"
awk '/^global:/ {print "tockmox:\n  repoURL: \"--upload-pack=touch PWNED\"\n"} {print}' "$PARITY_CFG" > "$SITE_G/tockmox.yaml"
run_config "$SITE_G" --config tockmox.yaml --no-cluster
assert_artifact \
  "a repoURL that is a git option is refused by name" \
  "grep -c 'tockmox.repoURL must be an https://' '$WORK/cfg-out.txt' || true" \
  "1"
assert_artifact \
  "and git never ran with it, so nothing was executed" \
  "test -e '$WORK/INJECTED' && echo EXECUTED || echo none" \
  "none"
assert_artifact \
  "and no partial site was written" \
  "test -e '$SITE_G/tockmox-site' && echo 'PARTIAL SITE WRITTEN' || echo none" \
  "none"
SITE_R="$WORK/badrev"; mkdir -p "$SITE_R"
awk '/^global:/ {print "tockmox:\n  revision: \"-v1.0\"\n"} {print}' "$PARITY_CFG" > "$SITE_R/tockmox.yaml"
run_config "$SITE_R" --config tockmox.yaml --no-cluster
assert_artifact \
  "a revision beginning with - is refused by name" \
  "grep -c 'tockmox.revision must be a tag, branch or commit' '$WORK/cfg-out.txt' || true" \
  "1"
# A good URL still reaches git, and git sees `--` before it.
SITE_OK="$WORK/goodurl"; mkdir -p "$SITE_OK"; rm -f "$WORK/git-args.txt"
cp "$PARITY_CFG" "$SITE_OK/tockmox.yaml"
run_config "$SITE_OK" --config tockmox.yaml --no-cluster
assert_artifact \
  "the default upstream URL is accepted and reaches git after --" \
  "grep -c -- 'ls-remote --exit-code -- https://github.com/tockmox/tockmox.git' '$WORK/git-args.txt' || true" \
  "1"
printf '#!/bin/sh\nexit 1\n' > "$STUB/git"; chmod +x "$STUB/git"

# ----------------------------------------------------------------
# install/bootstrap-secrets.sh. Its own file: it is long, and its shims are not
# the per-test kubectl stubs above.
# shellcheck source=bootstrap-secrets-tests.sh
. "$HERE/bootstrap-secrets-tests.sh"
assert_artifact "the ntfy credentials are minted through a local container runtime" "bash '$REPO_ROOT/tests/mint-secrets/ntfy-local-runtime-test.sh' >'$WORK/mint-ntfy.txt' 2>&1 && echo passed || tail -n 20 '$WORK/mint-ntfy.txt'" "passed"

# ----------------------------------------------------------------
# install/bootstrap-forge.sh: its refusals, hermetically, on the same shims.
# shellcheck source=bootstrap-forge-tests.sh
. "$HERE/bootstrap-forge-tests.sh"
# shellcheck source=bootstrap-forge-stale-tests.sh disable=SC1091
. "$HERE/bootstrap-forge-stale-tests.sh"
# shellcheck source=port-forward-log-tests.sh disable=SC1091
. "$HERE/port-forward-log-tests.sh"
# shellcheck source=forge-restore-tests.sh
. "$HERE/forge-restore-tests.sh"
# shellcheck source=forge-restore-curl-tests.sh disable=SC1091
. "$HERE/forge-restore-curl-tests.sh"
# shellcheck source=forge-dump-tests.sh
. "$HERE/forge-dump-tests.sh"
# shellcheck source=forge-history-tests.sh
. "$HERE/forge-history-tests.sh"
# shellcheck source=forge-approver-watch-tests.sh
. "$HERE/forge-approver-watch-tests.sh"
# shellcheck source=forge-drill-tests.sh
. "$HERE/forge-drill-tests.sh"
# shellcheck source=forge-upgrade-tests.sh
. "$HERE/forge-upgrade-tests.sh"
# shellcheck source=forge-move-tests.sh
. "$HERE/forge-move-tests.sh"
# shellcheck source=forge-move-in-tests.sh
. "$HERE/forge-move-in-tests.sh"

# ----------------------------------------------------------------
# install/step-*.sh: the install page's later steps, one command each, against a fake cluster.
# shellcheck source=step-test-dns-tests.sh disable=SC1091
. "$HERE/step-test-dns-tests.sh"
# shellcheck source=step-write-node-sources-tests.sh disable=SC1091
. "$HERE/step-write-node-sources-tests.sh"
# shellcheck source=step-apply-tests.sh disable=SC1091
. "$HERE/step-apply-tests.sh"
# shellcheck source=step-install-argocd-tests.sh disable=SC1091
. "$HERE/step-install-argocd-tests.sh"
# shellcheck source=step-add-model-tests.sh disable=SC1091
. "$HERE/step-add-model-tests.sh"
# shellcheck source=step-share-models-tests.sh disable=SC1091
. "$HERE/step-share-models-tests.sh"
# shellcheck source=step-test-alert-tests.sh disable=SC1091
. "$HERE/step-test-alert-tests.sh"

# ----------------------------------------------------------------
# install/kit: the launcher's runtime request and the entrypoint's hand-off.
# shellcheck source=kit-tests.sh
. "$HERE/kit-tests.sh"
# shellcheck disable=SC1091
. "$HERE/recovery-kit-passphrase-tests.sh"

# ----------------------------------------------------------------
# install/tockmox-install.sh show-recovery: the administrator's login from a recovery kit.
# shellcheck disable=SC1091
. "$HERE/show-recovery-tests.sh"

# ----------------------------------------------------------------
# install/prereqs-report.sh: the one list of the workstation's tools.
# shellcheck disable=SC1091
. "$HERE/prereqs-report-tests.sh"
# shellcheck disable=SC1091
. "$HERE/assistant-report-tests.sh"
# shellcheck disable=SC1091
. "$HERE/app-files-tests.sh"
# shellcheck disable=SC1091
. "$HERE/global-apps-kept-tests.sh"

# ----------------------------------------------------------------
# install/ui: the installer page, against a fake installer and a fake kubectl. Python's own test runner.
path_begin "U1" "the installer page: its safety rules, its steps and its look"
assert_artifact "every installer page test passes" \
  "cd '$REPO_ROOT' && python3 -B -m unittest discover -s tests/installer/ui -p 'test_*.py' >'$WORK/ui-tests.txt' 2>&1 && echo passed || tail -n 40 '$WORK/ui-tests.txt'" "passed"

assert_summary
