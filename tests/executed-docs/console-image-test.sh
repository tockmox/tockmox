#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The console's image in the p09 lane, on a release candidate.
#
# The AI chart runs the published Tockmox UI at the chart's version. That image is published with the final release, so
# an install of vX.Y.Z-rcN with the default could never pull it, and P09's readiness bar could only fail. This holds:
#   1. p09-lane.sh hands P09 the candidate's own image on an rc tag, nothing on any other ref, a caller's image as
#      written, and refuses a malformed one before it creates a VM;
#   2. P09 writes it as tockmoxUi.image in the site's ai.yaml, once, and its row goes red when the file does not say so;
#   3. the repository it uses is the one this tree's chart names, so the two cannot drift.
#
# Hermetic: the lane runs unmodified beside stubs, and P09's functions are read out of P09 itself (env-rows-test.sh).
#
#   ./tests/executed-docs/console-image-test.sh
#
# shellcheck disable=SC2016  # stubs and needles are literal text
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "${HERE}/../.." && pwd)"
P09="${HERE}/paths/P09-install-md-end-to-end.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
ok()  { pass=$((pass+1)); printf 'ok   %s\n' "$1"; }
bad() { fail=$((fail+1)); printf 'FAIL %s\n     %s\n' "$1" "${2:-}"; }

# ------------------------------------------------------------ 1. the lane
L="$TMP/tree/tests/executed-docs"
mkdir -p "$L/provision" "$TMP/bin" "$TMP/tree/charts/tockmox-ai"
cp "${HERE}/p09-lane.sh" "$L/p09-lane.sh"
printf 'other:\n  imageRepositoryish: no\ntockmoxUi:\n  enabled: true\n  image: ""\n  imageRepository: registry.example/console   # a comment\n' \
  > "$TMP/tree/charts/tockmox-ai/values.yaml"
cat > "$L/provision/throwaway-cluster.sh" <<'STUB'
#!/usr/bin/env bash
echo "$1" >> "$LANE_LOG"
[ "$1" = create ] && { echo apiVersion: v1 > "$LANE_TMP/guest.kubeconfig"; echo "$LANE_TMP/guest.kubeconfig"; }
exit 0
STUB
printf '#!/usr/bin/env bash\n[ "$1" = url ] && echo http://site-repo.stub/tockmox.git\nexit 0\n' > "$L/provision/site-repo-server.sh"
cat > "$L/run.sh" <<'STUB'
#!/usr/bin/env bash
echo "run.sh $1 image=[${TOCKMOX_P09_CONSOLE_IMAGE-unset}]" >> "$LANE_LOG"
exit 0
STUB
for t in helm kubeseal openssl zsh curl age age-keygen git; do printf '#!/bin/sh\nexit 0\n' > "$TMP/bin/$t"; done
cat > "$TMP/bin/kubectl" <<'STUB'
#!/bin/sh
case "$*" in *"config current-context"*) echo stub-guest ;; *"get nodes"*) echo node.stub.invalid ;; esac
STUB
chmod +x "$TMP/bin"/*
N=0
# lane REF [VAR=value...] ... run the lane on REF; the calls it made are in $LOG, what it printed in $OUT, its status in $RC
lane() {
  local ref="$1"; shift
  N=$((N+1)); local h="$TMP/run-$N"; mkdir -p "$h/work" "$h/home"; LOG="$h/log"; OUT="$h/out"; : > "$LOG"
  env -u TOCKMOX_P09_UI_IMAGE -u TOCKMOX_P09_CONSOLE_IMAGE -u TOCKMOX_KEEP_CLUSTER -u TOCKMOX_P09_OFFSITE "$@" \
    HOME="$h/home" TOCKMOX_WORKDIR="$h/work" LANE_LOG="$LOG" LANE_TMP="$h" PATH="$TMP/bin:$PATH" \
    KUBECONFIG="$h/substrate.kubeconfig" TOCKMOX_P09_ROUTE=built-in TOCKMOX_DOCS_REF="$ref" \
    TOCKMOX_SUBSTRATE_CONTEXT=stub-substrate TOCKMOX_TEST_VM=ed-lane bash "$L/p09-lane.sh" > "$OUT" 2>&1
  RC=$?
}
# image: what P09 was handed
image() { sed -n 's/^run.sh P09 image=\[\(.*\)\]$/\1/p' "$LOG"; }
# want NAME EXPECTED ... P09 ran, and was handed exactly EXPECTED
want() {
  if grep '^run.sh P09 ' "$LOG" >/dev/null && [ "$(image)" = "$2" ]; then ok "$1"
  else bad "$1" "handed [$(image)], want [$2]; $(tail -2 "$OUT" | tr '\n' ';')"; fi
}
lane v9.8.7-rc3
want "lane: a candidate tag hands P09 the candidate's own image" "registry.example/console:9.8.7-rc3"
lane refs/tags/v9.8.7-rc12
want "lane: the same for the tag's full ref name" "registry.example/console:9.8.7-rc12"
lane v9.8.7
want "lane: a final tag leaves the chart's default" ""
lane main
want "lane: a branch leaves the chart's default" ""
lane 0123456789abcdef0123456789abcdef01234567
want "lane: a commit leaves the chart's default" ""
lane v9.8.7-rc3 TOCKMOX_P09_UI_IMAGE=none
want "lane: none leaves the chart's default on a candidate too" ""
lane main TOCKMOX_P09_UI_IMAGE=registry.example:5000/mine/console:dev-1
want "lane: a caller's image is used as written, on any ref" "registry.example:5000/mine/console:dev-1"
lane main TOCKMOX_P09_CONSOLE_IMAGE=left/over:1
want "lane: a value left in the caller's environment is not taken for the lane's own" ""
for v in "registry.example/console" "a b:1" "x:1
y: z" "-x:1"; do
  lane main TOCKMOX_P09_UI_IMAGE="$v"
  if [ "$RC" = 2 ] && [ ! -s "$LOG" ] && grep 'TOCKMOX_P09_UI_IMAGE must be' "$OUT" >/dev/null; then
    ok "lane: refused before a VM exists: $(printf '%s' "$v" | tr '\n' '~')"
  else bad "lane: malformed image" "rc=${RC}, calls: $(tr '\n' ';' < "$LOG")"; fi
done
mv "$TMP/tree/charts/tockmox-ai/values.yaml" "$TMP/values.keep"
printf 'tockmoxUi:\n  enabled: false\n  image: ""\n' > "$TMP/tree/charts/tockmox-ai/values.yaml"
lane v9.8.7-rc3
want "lane: a tree whose chart names no published image gets none" ""
mv "$TMP/values.keep" "$TMP/tree/charts/tockmox-ai/values.yaml"
sed 's/^export TOCKMOX_P09_CONSOLE_IMAGE=.*/export TOCKMOX_P09_CONSOLE_IMAGE=""/' "${HERE}/p09-lane.sh" > "$L/p09-lane.sh"
lane v9.8.7-rc3
if [ -z "$(image)" ] && grep '^run.sh P09 ' "$LOG" >/dev/null; then ok "mutation: a lane that does not hand the image over is what the first case catches"
else bad "mutation: the lane" "handed [$(image)]"; fi

# ------------------------------------------------------------ 2. P09
fn_of() { awk -v n="$1" '$0 ~ "^"n"\\(\\) \\{" {on=1} on {print} on && /^}/ {exit}' "$P09"; }
FNS="${TMP}/p09-fns.sh"; : > "$FNS"
for f in record set_console_image record_console_image; do
  body="$(fn_of "$f")"
  if [ -z "$body" ]; then bad "P09 defines ${f}()" "not found in ${P09}"; else printf '%s\n' "$body" >> "$FNS"; fi
done
IMG=registry.example/console:9.8.7-rc3
# row FILE ... the row P09 writes about FILE, as "PASS" or "FAIL expected / actual"
row() {
  (
    STATE="$(mktemp -d "${TMP}/st.XXXX")"
    # shellcheck disable=SC2329
    _emit() { :; }
    # shellcheck source=/dev/null  # P09's own functions, read out of the path above
    . "$FNS"
    record_console_image S "$1" "$IMG"
    awk -F'\t' '{ print ($3 == $4 ? "PASS" : "FAIL " $3 " / " $4) }' "${STATE}/verdicts.tsv"
  )
}
# shellcheck source=/dev/null  # as above
setimg() { ( . "$FNS"; set_console_image "$1" "$IMG" ); }
yaml_image() { python3 -c 'import sys,yaml; d=yaml.safe_load(open(sys.argv[1])); print(d["tockmoxUi"]["image"], sorted(d["tockmoxUi"]), sorted(d))' "$1" 2>&1; }
printf '# tockmoxUi: in a comment\napps: {}\n\n# a comment\ntockmoxUi:\n  config:\n    oidc:\n      clientId: tockmox-ui\n' > "$TMP/ai.yaml"
cp "$TMP/ai.yaml" "$TMP/untouched.yaml"
setimg "$TMP/ai.yaml"
if [ "$(yaml_image "$TMP/ai.yaml")" = "$IMG ['config', 'image'] ['apps', 'tockmoxUi']" ]; then
  ok "P09: the image goes under the tockmoxUi block the installer wrote, and its sign-in stays"
else bad "P09: existing block" "$(yaml_image "$TMP/ai.yaml")"; fi
if [ "$(row "$TMP/ai.yaml")" = PASS ]; then ok "P09: its row passes on that file"; else bad "P09: row" "$(row "$TMP/ai.yaml")"; fi
printf 'apps: {}\n' > "$TMP/bare.yaml"; setimg "$TMP/bare.yaml"
if [ "$(yaml_image "$TMP/bare.yaml")" = "$IMG ['image'] ['apps', 'tockmoxUi']" ] && [ "$(row "$TMP/bare.yaml")" = PASS ]; then
  ok "P09: a file with no such block gets one"
else bad "P09: no block" "$(yaml_image "$TMP/bare.yaml")"; fi
case "$(row "$TMP/untouched.yaml")" in FAIL*) ok "P09: the row is red when the file was not changed" ;; *) bad "P09: row on an unchanged file" "passed" ;; esac
case "$(row "$TMP/absent.yaml")" in FAIL*) ok "P09: the row is red when there is no ai.yaml" ;; *) bad "P09: row with no file" "passed" ;; esac
printf 'tockmoxUi:\n  image: other/console:1\n' > "$TMP/other.yaml"
case "$(row "$TMP/other.yaml")" in FAIL*) ok "P09: the row is red when the file names another image" ;; *) bad "P09: row on another image" "passed" ;; esac
s08="$(awk '/^S=S08-generate-success/ {on=1} on {print} on && /^fi$/ {exit}' "$P09")"
if printf '%s\n' "$s08" | grep 'set_console_image "$av" "$CONSOLE_IMAGE"' >/dev/null && printf '%s\n' "$s08" | grep 'record_console_image "$S"' >/dev/null; then
  ok "P09: S08 calls both, before the site is published"
else bad "P09: S08" "it does not call set_console_image and record_console_image"; fi

# ------------------------------------------------------------ 3. the chart this tree ships
V="${REPO}/charts/tockmox-ai/values.yaml"
want_repo="$(python3 -c 'import sys,yaml; print((yaml.safe_load(open(sys.argv[1])).get("tockmoxUi") or {}).get("imageRepository") or "")' "$V")"
cp "${HERE}/p09-lane.sh" "$L/p09-lane.sh"; cp "$V" "$TMP/tree/charts/tockmox-ai/values.yaml"
lane v9.8.7-rc3
if [ -n "$want_repo" ]; then want "chart: on this tree a candidate runs ${want_repo} at the candidate's version" "${want_repo}:9.8.7-rc3"
else want "chart: this tree's chart names no published image, so a candidate sets none" ""; fi

echo
echo "console-image-test: ${pass} passed, ${fail} failed"
[ "$fail" -eq 0 ]
