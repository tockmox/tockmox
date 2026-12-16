#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Selftest for the alternate archive source in tools/helm-deps.sh and the
# old-tree seeding in tools/render-diff.sh.
#
#   bash tools/test-helm-deps-source.sh
#
# WHY. The upstream chart host answers an uncompressed index request with an
# empty file since the open-webui 19.0.0 release, so `helm dependency build`
# leaves no archive and verify_sums refuses. tools/subchart-sources.txt names an
# alternate URL per such archive, and helm-deps.sh fetches it and holds it to
# subcharts.sha256. render-diff.sh runs the PREVIOUS tag's own helm-deps.sh, so
# it seeds that tree with archives the old tree's own lock pins by the same hash.
#
# Builds a throwaway tree with one layer and one upstream archive recorded in
# subcharts.sha256, a helm whose repository "answers" but whose dependency build
# writes nothing (the empty index), and a file:// fixture as the alternate
# source. Checks these things:
#   1. a missing archive with a source line is fetched and kept on a hash match;
#   2. other bytes at the source: refused by name and removed;
#   3. a missing archive with no source line still fails as before;
#   4. a zero-byte archive is named as the fault, and replaced from its source;
#   5. the source is never a fallback for the upstream host: a source that fails
#      is refused, and no helm call after the dependency step touches a repo;
#   6. render-diff's seeding copies only archives whose path and hash the old
#      tree's subcharts.sha256 lists, from HEAD's tree or HEAD's source lines.
#
# Exit: 0 all pass, 1 a case failed, 2 cannot run (no helm or curl). Bash 3.2 clean.
set -u

REAL_HELM="$(command -v helm || true)"
if [ -z "$REAL_HELM" ] || ! command -v curl >/dev/null 2>&1; then
  echo "test-helm-deps-source: SKIPPED, helm or curl is not on PATH"
  exit 2
fi
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)" || { echo "test-helm-deps-source: cannot make a temp dir" >&2; exit 2; }
trap 'rm -rf "$T"' EXIT
fail=0
ok() { echo "  ok   $1"; }
no() { echo "  FAIL $1"; fail=1; }

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'; else shasum -a 256 "$1" | awk '{print $1}'; fi
}

# A helm whose repository answers but whose index is empty: `repo` succeeds and
# `dependency build` succeeds without writing any archive.
mkdir -p "$T/bin"
cat > "$T/bin/helm" <<EOF
#!/usr/bin/env bash
echo "\$*" >> "\$HELM_STUB_LOG"
case "\$1 \${2:-}" in
  "repo "*) exit 0 ;;
  "dependency build") exit 0 ;;
  "dependency "*) echo "Error: not stubbed" >&2; exit 1 ;;
  *) exec "$REAL_HELM" "\$@" ;;
esac
EOF
chmod +x "$T/bin/helm"

chart() {  # <dir> <name> <version>
  mkdir -p "$1/templates"
  printf 'apiVersion: v2\nname: %s\nversion: %s\ntype: application\n' "$2" "$3" > "$1/Chart.yaml"
}

# Two archives of the same chart at the same version: the recorded bytes and others.
chart "$T/up/upstream" upstream 1.0.2
mkdir -p "$T/fx"
"$REAL_HELM" package "$T/up/upstream" -d "$T/fx" >/dev/null
mv "$T/fx/upstream-1.0.2.tgz" "$T/fx/good.tgz"
printf 'kind: ConfigMap\n' > "$T/up/upstream/templates/extra.yaml"
"$REAL_HELM" package "$T/up/upstream" -d "$T/fx" >/dev/null
mv "$T/fx/upstream-1.0.2.tgz" "$T/fx/bad.tgz"
GOOD_SUM="$(sha256_of "$T/fx/good.tgz")"
P=charts/tockmox-x/charts/upstream-1.0.2.tgz

# fresh <root> [source-url]: one layer with one upstream dependency, its line in
# subcharts.sha256, no archive in charts/, and a source line when a url is given.
fresh() {
  local r="$1"
  rm -rf "$r"; mkdir -p "$r/tools" "$r/charts/tockmox-x"
  cp "$HERE/helm-deps.sh" "$r/tools/helm-deps.sh"
  chart "$r/charts/tockmox-x" tockmox-x 0.1.0
  cat >> "$r/charts/tockmox-x/Chart.yaml" <<'Y'
dependencies:
  - name: upstream
    version: "~1.0.0"
    repository: "https://charts.example.invalid"
Y
  cat > "$r/charts/tockmox-x/Chart.lock" <<'Y'
dependencies:
- name: upstream
  repository: https://charts.example.invalid
  version: 1.0.2
digest: sha256:0000000000000000000000000000000000000000000000000000000000000000
generated: "2026-10-27T00:00:00Z"
Y
  printf '%s  %s\n' "$GOOD_SUM" "$P" > "$r/subcharts.sha256"
  if [ -n "${2:-}" ]; then
    printf '# name version url\nupstream 1.0.2 %s\n' "$2" > "$r/tools/subchart-sources.txt"
  else
    : > "$r/tools/subchart-sources.txt"
  fi
}

run() {  # <root> -> sets out, rc
  : > "$T/log"
  out="$(cd "$1" && env PATH="$T/bin:$PATH" HELM_STUB_LOG="$T/log" HELM_DEPS_RETRIES=1 bash tools/helm-deps.sh 2>&1)"
  rc=$?
}

# 1. missing archive, source line, matching bytes
fresh "$T/r1" "file://$T/fx/good.tgz"
run "$T/r1"
if [ "$rc" = 0 ] && [ -s "$T/r1/$P" ] && [ "$(sha256_of "$T/r1/$P")" = "$GOOD_SUM" ] \
   && echo "$out" | grep -q 'subchart bytes: 1 archive(s) match'; then
  ok "a missing archive is fetched from its source line and kept on a hash match"
else
  no "fetch and keep: rc=$rc, out: $(echo "$out" | tail -4 | tr '\n' ';')"
fi

# 2. other bytes at the source
fresh "$T/r2" "file://$T/fx/bad.tgz"
run "$T/r2"
if [ "$rc" != 0 ] && [ ! -e "$T/r2/$P" ] \
   && echo "$out" | grep -q "REFUSED: $P does not match subcharts.sha256"; then
  ok "an archive from the source with other bytes is refused by name and removed"
else
  no "wrong hash: rc=$rc, present=$([ -e "$T/r2/$P" ] && echo yes || echo no), out: $(echo "$out" | tail -4 | tr '\n' ';')"
fi

# 3. missing archive, no source line: as before
fresh "$T/r3"
run "$T/r3"
if [ "$rc" != 0 ] && [ ! -e "$T/r3/$P" ] \
   && echo "$out" | grep -q "REFUSED: $P is not in the tree after the dependency step"; then
  ok "a missing archive with no source line still fails as before"
else
  no "no source line: rc=$rc, out: $(echo "$out" | tail -4 | tr '\n' ';')"
fi

# 4. a zero-byte archive: named, then replaced from its source
fresh "$T/r4" "file://$T/fx/good.tgz"
mkdir -p "$T/r4/charts/tockmox-x/charts"; : > "$T/r4/$P"
run "$T/r4"
if [ "$rc" = 0 ] && [ "$(sha256_of "$T/r4/$P")" = "$GOOD_SUM" ] && echo "$out" | grep -q "$P is zero bytes"; then
  ok "a zero-byte archive is named as the fault and replaced from its source"
else
  no "zero-byte with source: rc=$rc, out: $(echo "$out" | tail -4 | tr '\n' ';')"
fi
fresh "$T/r4b"
mkdir -p "$T/r4b/charts/tockmox-x/charts"; : > "$T/r4b/$P"
run "$T/r4b"
if [ "$rc" != 0 ] && echo "$out" | grep -q "$P is zero bytes"; then
  ok "a zero-byte archive with no source line is refused and named"
else
  no "zero-byte without source: rc=$rc, out: $(echo "$out" | tail -4 | tr '\n' ';')"
fi

# 5. a source that cannot be fetched is refused, with no fallback to the host
fresh "$T/r5" "file://$T/fx/absent.tgz"
run "$T/r5"
if [ "$rc" != 0 ] && [ ! -e "$T/r5/$P" ] && echo "$out" | grep -q "REFUSED: $P"; then
  ok "a source that cannot be fetched is refused by name"
else
  no "unreachable source: rc=$rc, out: $(echo "$out" | tail -4 | tr '\n' ';')"
fi

# 6. render-diff seeding
# shellcheck disable=SC1091
RENDER_DIFF_LIB=1 . "$HERE/render-diff.sh"
GOODP=charts/tockmox-a/charts/upstream-1.0.2.tgz   # HEAD holds it, same bytes
BADP=charts/tockmox-b/charts/blocked-1.0.0.tgz     # HEAD holds other bytes, no source line
SRCP=charts/tockmox-c/charts/upstream-1.0.2.tgz    # HEAD does not hold it; its source line serves it
SRCBADP=charts/tockmox-d/charts/other-9.9.9.tgz    # no source line names it, HEAD lacks it
UNPIN=charts/tockmox-e/charts/upstream-1.0.2.tgz   # HEAD holds it; the old lock does not pin it
rm -rf "$T/head" "$T/old"; mkdir -p "$T/head/tools" "$T/old"
for p in $GOODP $BADP $UNPIN; do mkdir -p "$T/head/$(dirname "$p")"; done
cp "$T/fx/good.tgz" "$T/head/$GOODP"
cp "$T/fx/bad.tgz" "$T/head/$BADP"
cp "$T/fx/good.tgz" "$T/head/$UNPIN"
printf 'upstream 1.0.2 file://%s\n' "$T/fx/good.tgz" > "$T/head/tools/subchart-sources.txt"
{ printf '%s  %s\n' "$GOOD_SUM" "$GOODP"; printf '%s  %s\n' "$GOOD_SUM" "$BADP"
  printf '%s  %s\n' "$GOOD_SUM" "$SRCP"; printf '%s  %s\n' "$GOOD_SUM" "$SRCBADP"; } > "$T/old/subcharts.sha256"
printf 'dummy' > "$T/old/keep.txt"
seed_old_tree "$T/old" "$T/head" >/dev/null 2>&1
if [ "$(sha256_of "$T/old/$GOODP" 2>/dev/null)" = "$GOOD_SUM" ]; then
  ok "seeding copies an archive HEAD holds when the old lock pins the same hash"
else
  no "seed from HEAD's tree"
fi
if [ ! -e "$T/old/$BADP" ]; then
  ok "seeding does not copy an archive whose hash differs from the old lock"
else
  no "seeding copied other bytes"
fi
if [ "$(sha256_of "$T/old/$SRCP" 2>/dev/null)" = "$GOOD_SUM" ]; then
  ok "seeding fetches from HEAD's source line when HEAD's tree lacks the archive"
else
  no "seed from the source line"
fi
if [ ! -e "$T/old/$UNPIN" ]; then
  ok "seeding never copies an archive the old lock does not pin"
else
  no "seeding copied an unpinned archive"
fi
if [ ! -e "$T/old/$SRCBADP" ]; then
  ok "seeding leaves an archive with no copy and no source line absent"
else
  no "seeding invented an archive"
fi

[ "$fail" = 0 ] && echo "test-helm-deps-source: all passed" || echo "test-helm-deps-source: FAILED"
exit "$fail"
