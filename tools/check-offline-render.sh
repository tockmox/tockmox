#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# EVERY LAYER CHART RENDERS WITH NO NETWORK, FROM THE VENDORED SUBCHART ARCHIVES ALONE.
#
# A disconnected Argo CD renders a layer from the tree it is given: the chart plus the archives under
# charts/<layer>/charts/. When an archive is missing it fetches upstream, and with the network cut the
# layer cannot be compared. This gate renders each layer chart the way that Argo CD would, with every
# route out refused, so a missing archive is a build failure and not a surprise at sync time.
#
# WHAT IT CHECKS, for each charts/<layer> that is not a library chart:
#   (a) every dependency Chart.lock pins has charts/<layer>/charts/<name>-<version>.tgz, non-empty: a
#       missing one is named, and so is one left at an older version after a bump (stale against the lock);
#   (b) `helm template` renders the layer with the dependencies taken only from those archives: an empty
#       repository config and cache, an unroutable proxy, and no `helm dependency` command of any kind.
#
# A tree that declares subcharts but has no charts/*/charts/ directory at all fails, naming each chart (NOT
# VENDORED): a skip there hides the served-tree shape. With no helm on PATH this skips, exit 2 with a
# SKIPPED: line, as the other gates that need fetched dependencies do. check-all.sh runs
# tools/helm-deps.sh first. A tree that was vendored and lost an archive is a failure too.
#
#   tools/check-offline-render.sh [--tree DIR]   check the tree (default: this repository)
#
# The selftest is tools/selftest/offline-render.sh. Exit 0 every layer renders; 1 a missing, stale or never-vendored
# archive or a render that failed; 2 skipped (no helm) or bad input. Bash 3.2 and BSD tools: no associative arrays, no mapfile.
set -uo pipefail

die2() { echo "check-offline-render: $*" >&2; exit 2; }

# "name<TAB>version" per dependency Chart.lock pins.
lock_pins() {  # <Chart.lock>
  [ -f "$1" ] || return 0
  awk '
    /^dependencies:/ { d = 1; next }
    d && /^[^ -]/ { d = 0 }
    d && /^- name: / { n = $3; gsub(/"/, "", n); next }
    d && /^  version: / { v = $2; gsub(/"/, "", v); print n "\t" v }
  ' "$1"
}

check() {  # TREE
  local tree="$1" c layer chart vendored=0 rc=0 n v a w vals
  [ -d "$tree" ] || die2 "no such tree: $tree"
  tree="$(cd "$tree" && pwd)"
  ls "$tree"/charts/*/Chart.yaml >/dev/null 2>&1 || die2 "no charts/*/Chart.yaml under $tree"
  for c in "$tree"/charts/*/charts; do [ -d "$c" ] && vendored=1; done
  command -v helm >/dev/null 2>&1 || { echo "SKIPPED: helm is not installed" >&2; exit 2; }
  if [ "$vendored" = 0 ]; then
    # Subcharts declared and no charts/*/charts/ directory at all: the served-tree shape, red and not a skip.
    for c in "$tree"/charts/*/Chart.yaml; do
      grep -Eq '^type:[[:space:]]*"?library"?' "$c" && continue
      grep -Eq '^[[:space:]]*(-[[:space:]]+)?repository:' "$c" || continue
      layer="$(basename "$(dirname "$c")")"
      echo "NOT VENDORED charts/$layer declares subcharts in charts/$layer/Chart.yaml but has no charts/$layer/charts/ directory"; rc=1
    done
    if [ "$rc" = 1 ]; then
      echo "check-offline-render: no charts/*/charts/ directory under $tree (bash tools/helm-deps.sh; check-all.sh runs it first)" >&2
      return 1
    fi
  fi
  w="$(mktemp -d "${TMPDIR:-/tmp}/check-offline-render.XXXXXX")" || die2 "cannot make a temporary directory"
  # shellcheck disable=SC2064  # expand now: w is local
  trap "rm -rf '$w'" EXIT
  : > "$w/repositories.yaml"; mkdir -p "$w/cache"
  vals=()
  [ -f "$tree/ci/values.yaml" ] && vals=(-f "$tree/ci/values.yaml")
  for c in "$tree"/charts/*/Chart.yaml; do
    chart="$(dirname "$c")"; layer="$(basename "$chart")"
    grep -Eq '^type:[[:space:]]*"?library"?' "$c" && continue
    while IFS="$(printf '\t')" read -r n v; do
      [ -n "$n" ] || continue  # a chart with no Chart.lock (or no pins) feeds the loop one empty line
      a="$chart/charts/$n-$v.tgz"
      if [ ! -s "$a" ]; then
        echo "MISSING charts/$layer/charts/$n-$v.tgz (Chart.lock pins $n $v)"; rc=1
      fi
    done <<EOF
$(lock_pins "$chart/Chart.lock")
EOF
    if ! env HELM_REPOSITORY_CONFIG="$w/repositories.yaml" HELM_REPOSITORY_CACHE="$w/cache" \
         HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 \
         helm template t "$chart" ${vals[@]+"${vals[@]}"} > "$w/out" 2> "$w/err"; then
      echo "RENDER FAILED charts/$layer with no network:"; sed 's/^/        /' "$w/err"; rc=1
    else
      echo "check-offline-render: charts/$layer renders from its vendored archives"
    fi
  done
  if [ "$rc" = 0 ]; then
    echo "check-offline-render: ok, every layer renders with no network"
  else
    echo "check-offline-render: run tools/helm-deps.sh (HELM_DEPS_ONLINE=1 after a dependency bump), and check that the path that publishes the tree carries charts/*/charts/*.tgz" >&2
  fi
  return "$rc"
}

TREE_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --tree) [ $# -ge 2 ] || die2 "--tree needs a directory"; TREE_ARG="$2"; shift 2 ;;
    *) die2 "unknown argument: $1 (usage: check-offline-render.sh [--tree DIR]; the selftest is tools/selftest/offline-render.sh)" ;;
  esac
done
[ -n "$TREE_ARG" ] || TREE_ARG="$(cd "$(dirname "$0")/.." && pwd)"
check "$TREE_ARG"
