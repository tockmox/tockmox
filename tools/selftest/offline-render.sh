#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# SELFTEST OF tools/check-offline-render.sh. It builds its own fixture tree (a layer chart with a vendored
# dependency, packaged by `helm package`, which is local), so it runs on a clone with no vendored archives
# and needs no network. The gate must pass the fixture, and fail when the archive is removed, emptied
# (corrupt) or left at a version Chart.lock no longer pins. With no helm it skips, exit 2.
#
#   tools/selftest/offline-render.sh [--real]   --real also runs the gate on this repository's own tree
set -uo pipefail

ME="$(cd "$(dirname "$0")" && pwd)"
GATE="$ME/../check-offline-render.sh"
REPO="$(cd "$ME/../.." && pwd)"
command -v helm >/dev/null 2>&1 || { echo "SKIPPED: helm is not installed" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/offline-render-selftest.XXXXXX")" || { echo "cannot make a temporary directory" >&2; exit 2; }
# shellcheck disable=SC2064
trap "rm -rf '$W'" EXIT
T="$W/t"; FAILS=0; CASES=0
# Helm keeps its config, cache and data under the caller's HOME and XDG paths. A CI runner may have none
# writable, or a repository config from an earlier step, so the fixture runs with its own, empty and local.
mkdir -p "$W/helm/config" "$W/helm/cache" "$W/helm/data"
export HOME="$W/helm" HELM_CONFIG_HOME="$W/helm/config" HELM_CACHE_HOME="$W/helm/cache" HELM_DATA_HOME="$W/helm/data"
unset HELM_REPOSITORY_CONFIG HELM_REPOSITORY_CACHE HELM_PLUGINS HELM_REGISTRY_CONFIG

build() {
  rm -rf "$T"; mkdir -p "$T/charts/sub/templates" "$T/charts/layer/templates" "$T/charts/layer/charts"
  printf '%s\n' 'apiVersion: v2' 'name: sub' 'version: 0.1.0' > "$T/charts/sub/Chart.yaml"
  printf '%s\n' 'apiVersion: v1' 'kind: ConfigMap' 'metadata:' '  name: from-sub' > "$T/charts/sub/templates/cm.yaml"
  printf '%s\n' 'apiVersion: v2' 'name: layer' 'version: 0.1.0' 'dependencies:' \
    '  - name: sub' '    version: 0.1.0' '    repository: "file://../sub"' > "$T/charts/layer/Chart.yaml"
  printf '%s\n' 'apiVersion: v1' 'kind: ConfigMap' 'metadata:' '  name: from-layer' > "$T/charts/layer/templates/cm.yaml"
  printf '%s\n' 'dependencies:' '- name: sub' '  repository: file://../sub' '  version: 0.1.0' 'digest: sha256:0' > "$T/charts/layer/Chart.lock"
  helm package "$T/charts/sub" -d "$T/charts/layer/charts" >/dev/null 2>&1 || { echo "cannot package the fixture subchart" >&2; exit 2; }
}
expect() {  # CODE LABEL [TEXT...]
  local want="$1" label="$2" out rc p ok=1; shift 2
  CASES=$((CASES + 1))
  out="$(bash "$GATE" --tree "$T" 2>&1)"; rc=$?
  [ "$rc" = "$want" ] || ok=0
  for p in "$@"; do case "$out" in *"$p"*) ;; *) ok=0 ;; esac; done
  if [ "$ok" = 1 ]; then echo "ok    $label (exit $rc)"
  else FAILS=$((FAILS + 1)); echo "FAIL  $label: wanted exit $want and every expected text, got exit $rc:"; printf '%s\n' "$out" | sed 's/^/        /'; fi
}

build; expect 0 "the fixture renders from its vendored archive" "ok, every layer renders with no network"
rm "$T/charts/layer/charts/sub-0.1.0.tgz"
expect 1 "a missing archive" "MISSING charts/layer/charts/sub-0.1.0.tgz" "RENDER FAILED"
build; : > "$T/charts/layer/charts/sub-0.1.0.tgz"
expect 1 "an emptied archive" "MISSING charts/layer/charts/sub-0.1.0.tgz"
build; printf 'not a gzip archive' > "$T/charts/layer/charts/sub-0.1.0.tgz"
expect 1 "a corrupt archive" "RENDER FAILED"
build; mv "$T/charts/layer/charts/sub-0.1.0.tgz" "$T/charts/layer/charts/sub-0.0.9.tgz"
expect 1 "an archive stale against Chart.lock" "MISSING charts/layer/charts/sub-0.1.0.tgz"
build; rm -rf "$T/charts/layer/charts"
expect 2 "a tree never vendored skips, and says so" "SKIPPED: chart dependencies are not fetched"
build; expect 0 "the archive put back"  "ok, every layer renders with no network"

if [ "${1:-}" = "--real" ]; then
  CASES=$((CASES + 1))
  if (cd "$REPO" && bash "$GATE" >/dev/null 2>&1); then echo "ok    the real tree renders with no network"
  else rc=$?; if [ "$rc" = 2 ]; then echo "skip  the real tree has no vendored archives here"; else FAILS=$((FAILS + 1)); echo "FAIL  the real tree does not render with no network"; fi; fi
fi

echo "offline-render selftest: ${CASES} cases, ${FAILS} failed"
[ "$FAILS" = 0 ]
