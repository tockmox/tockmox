#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# EVERY IMAGE THE CHARTS NAME, IN ANY FIELD, IS ONE images.txt CARRIES.
#
# images.txt is what a site with no internet access mirrors. A reference the charts name and the list
# lacks is an image that site cannot pull, and nothing says so until a pod sits in ImagePullBackOff
# behind the air gap. An operator's own images are the easy ones to miss: the reference is an
# argument, an env value or a ConfigMap entry, never an `image:` key (the Barman Cloud plugin's
# sidecar and the Argo Workflows executor were missed that way).
#
# WHAT IT READS. Every layer rendered twice with global.airGapped true: with CI's values, and with the
# all-on overlay on top, so an opt-in capability is held to the same list. `helm test` pods are left
# out, as tools/gen-images.sh leaves them out: an install never starts them. From each render it takes
# every reference, by `image:` key and by name anywhere else (tools/lib/extract-images.sh).
#
# HOW IT DIFFERS FROM gen-images.sh --check. That one regenerates the list and compares the two files.
# This one does not trust the generator: it asks only whether each reference is in the committed list,
# over more renders than the generator makes.
#
# A Docker Hub short name is the same image as its long form (busybox:1 is docker.io/library/busybox:1),
# and a list entry that carries a digest also serves its tag.
#
#   tools/check-image-closure.sh              render the layers and check them
#   tools/check-image-closure.sh --selftest   red on a planted reference in each field, green on the revert
#
# Exit 0 every reference is in the list or excepted with a reason; 1 a miss, or a stale exception (it
# would hide the next miss); 2 skipped (no helm) or bad input. Bash 3.2 and BSD tools.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2
# shellcheck source=tools/lib/extract-images.sh
. tools/lib/extract-images.sh

LAYERS="crds platform policy identity observability exporters ai devops selfcheck"

# STAND_INS: names CI's own values use for an image the site builds. One row a line: repository|reason.
STAND_INS='
registry.example/tockmox/tockmox-ui|the all-on overlay names a site-built Tockmox UI image this way; a real site writes its own registry there
'

die2() { echo "check-image-closure: $*" >&2; exit 2; }

norm() {  # stdin -> stdout, one reference a line, in containerd's long form
  awk '{
    r = $0; i = index(r, "/"); f = (i ? substr(r, 1, i - 1) : "")
    if (i == 0) r = "docker.io/library/" r
    else if (f !~ /[.:]/ && f != "localhost") r = "docker.io/" r
    if (r ~ /^docker\.io\/[^\/]+$/) r = "docker.io/library/" substr(r, 11)
    print r
  }'
}

# check_render RENDER LIST EXCEPTIONS : every reference RENDER names against LIST.
check_render() {
  local render="$1" list="$2" exc="$3" w rc=0 ref key repo n=0 miss=0 excepted=0 row
  [ -s "$list" ] || die2 "cannot read $list"
  w="$(mktemp -d "${TMPDIR:-/tmp}/check-image-closure.XXXXXX")" || die2 "cannot make a temporary directory"
  { extract_images < "$render"; extract_named_images < "$render"; } | sort -u > "$w/refs"
  if [ ! -s "$w/refs" ]; then rm -rf "$w"; die2 "the render names no image at all; the render is broken, not the tree"; fi
  grep -v -e '^#' -e '^$' "$list" | norm > "$w/long"
  { cat "$w/long"; sed 's/@sha256:.*$//' "$w/long"; } | sort -u > "$w/have"
  printf '%s\n' "$exc" | sed '/^[[:space:]]*$/d' > "$w/exc"
  if ! awk -F'|' 'NF != 2 || $1 == "" || $2 ~ /^[[:space:]]*$/ { bad = 1 } END { exit bad }' "$w/exc"; then
    rm -rf "$w"; die2 "every exception needs a repository and a reason"
  fi
  : > "$w/used"
  while IFS= read -r ref; do
    n=$((n + 1))
    key="$(printf '%s\n' "$ref" | norm)"
    grep -qxF -- "$key" "$w/have" && continue
    repo="${ref%%@*}"; repo="${repo%:*}"
    if row="$(awk -F'|' -v r="$repo" '$1 == r { print; f = 1; exit } END { exit !f }' "$w/exc")"; then
      excepted=$((excepted + 1)); printf '%s\n' "$repo" >> "$w/used"
      echo "excepted  $ref: ${row#*|}"
      continue
    fi
    miss=$((miss + 1)); rc=1
    echo "MISSING   $ref"
    grep -F -- "$ref" "$render" | grep -v '^[[:space:]]*#' | head -2 | sed 's/^[[:space:]]*/            named by: /'
  done < "$w/refs"
  while IFS='|' read -r repo _; do
    grep -qxF -- "$repo" "$w/used" || { rc=1; echo "STALE     exception $repo: no render names it any more, or the list carries it; take the row out"; }
  done < "$w/exc"
  rm -rf "$w"
  echo "check-image-closure: $n references, $miss missing from $(basename "$list"), $excepted excepted"
  if [ "$rc" != 0 ]; then
    echo "check-image-closure: run tools/gen-images.sh and commit images.txt. For a reference no pod pulls, add a row with its reason to NAMED_NOT_PULLED in tools/lib/extract-images.sh" >&2
  fi
  return "$rc"
}

check() {
  local out l overlay rc
  command -v helm >/dev/null 2>&1 || { echo "SKIPPED: helm is not installed" >&2; exit 2; }
  out="$(mktemp "${TMPDIR:-/tmp}/check-image-closure-render.XXXXXX")" || die2 "cannot make a temporary file"
  for overlay in ci/values.yaml ci/values-all-on.yaml; do
    for l in $LAYERS; do
      if ! helm template t "charts/tockmox-$l" -f ci/values.yaml -f "$overlay" \
           --set global.airGapped=true --skip-tests >> "$out"; then
        rm -f "$out"; die2 "tockmox-$l does not render with $overlay (run tools/helm-deps.sh first)"
      fi
    done
  done
  check_render "$out" images.txt "${NAMED_NOT_PULLED}${STAND_INS}"; rc=$?
  rm -f "$out"
  return "$rc"
}

ST_FAILS=0; ST_CASES=0
st() {  # CODE LABEL RENDER LIST EXCEPTIONS [TEXT...]
  local want="$1" label="$2" render="$3" list="$4" exc="$5" got rc ok=1 t; shift 5
  ST_CASES=$((ST_CASES + 1))
  got="$(check_render "$render" "$list" "$exc" 2>&1)"; rc=$?
  [ "$rc" = "$want" ] || ok=0
  for t in "$@"; do case "$got" in *"$t"*) ;; *) ok=0 ;; esac; done
  if [ "$ok" = 1 ]; then echo "ok    $label (exit $rc)"
  else ST_FAILS=$((ST_FAILS + 1)); echo "FAIL  $label: wanted exit $want and every expected text, got exit $rc:"; printf '%s\n' "$got" | sed 's/^/        /'; fi
}
selftest() {
  local d exc='reg.example/not/pulled|a fixture reason'
  d="$(mktemp -d "${TMPDIR:-/tmp}/check-image-closure-selftest.XXXXXX")" || die2 "cannot make a temporary directory"
  printf '%s\n' '# a list' 'busybox:1.0' 'reg.example/app/web:v1@sha256:0a1b' 'reg.example/op/sidecar:v2' > "$d/list"
  printf '%s\n' '# reg.example/in/comment:v9' '      image: docker.io/library/busybox:1.0' \
    '      image: "reg.example/app/web:v1"' '  SIDECAR_IMAGE: "reg.example/op/sidecar:v2"' \
    '      - --default-image=reg.example/not/pulled:v3' > "$d/ok"
  st 0 "a closed render: a short name, a tag of a digest entry, a named image, an exception, a comment" "$d/ok" "$d/list" "$exc" "0 missing" "1 excepted"
  { cat "$d/ok"; echo '      image: reg.example/app/new:v1'; } > "$d/r"
  st 1 "a new image: key" "$d/r" "$d/list" "$exc" "MISSING   reg.example/app/new:v1"
  { cat "$d/ok"; echo '      - --worker-image=reg.example/op/worker:v1'; } > "$d/r"
  st 1 "a new image in an argument" "$d/r" "$d/list" "$exc" "MISSING   reg.example/op/worker:v1" "named by: - --worker-image="
  { cat "$d/ok"; echo '          value: "reg.example/op/env:v1"'; } > "$d/r"
  st 1 "a new image in an env value" "$d/r" "$d/list" "$exc" "MISSING   reg.example/op/env:v1"
  { cat "$d/ok"; echo '  OTHER_IMAGE: reg.example/op/cm:v1'; } > "$d/r"
  st 1 "a new image in a ConfigMap entry" "$d/r" "$d/list" "$exc" "MISSING   reg.example/op/cm:v1"
  sed 's/sidecar:v2/sidecar:v3/' "$d/ok" > "$d/r"
  st 1 "a version bump the list did not follow" "$d/r" "$d/list" "$exc" "MISSING   reg.example/op/sidecar:v3"
  st 0 "the same render reverted" "$d/ok" "$d/list" "$exc" "0 missing"
  grep -v 'not/pulled' "$d/ok" > "$d/r"
  st 1 "an exception nothing names any more" "$d/r" "$d/list" "$exc" "STALE     exception reg.example/not/pulled"
  # die2 leaves the shell, so these two run in one of their own (the command substitution in st).
  st 2 "an exception with no reason" "$d/ok" "$d/list" 'reg.example/not/pulled|' "needs a repository and a reason"
  echo 'kind: ConfigMap' > "$d/r"
  st 2 "a render that names no image" "$d/r" "$d/list" "$exc" "names no image at all"
  rm -rf "$d"
  echo "check-image-closure selftest: ${ST_CASES} cases, ${ST_FAILS} failed"
  [ "$ST_FAILS" = 0 ]
}

case "${1:-}" in
  "") check ;;
  --selftest) selftest ;;
  *) die2 "unknown argument: $1 (usage: check-image-closure.sh [--selftest])" ;;
esac
