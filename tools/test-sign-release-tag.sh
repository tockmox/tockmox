#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Selftest for tools/sign-release-tag.sh.
#
#   bash tools/test-sign-release-tag.sh
#
# Puts a stand-in git first on PATH. Its clone copies a fixture template into
# place, or fails when the template or the branch is missing. Its tag call is
# only logged, so nothing is signed and nothing leaves this machine. The checks:
#   1. a final tag the template pins: signed, and the template was read on main
#      before the tag call;
#   2. the template pins the previous release: refused, no tag call;
#   3. the template cannot be cloned: refused, no tag call;
#   4. the template has no bootstrap/applications directory: refused, no tag call;
#   5. the rc's pin branch is missing: refused, no tag call;
#   6. an rc the template pins on its own branch: signed;
#   7. the template still pins the earlier rc: refused, no tag call;
#   8. a name that is not a release tag: refused before any clone;
#   9. no tag name at all: usage, nothing else runs.
#
# Exit: 0 all pass, 1 a case failed.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/sign-release-tag.sh"
T="$(mktemp -d)" || { echo "test-sign-release-tag: cannot make a temp dir" >&2; exit 1; }
trap 'rm -rf "$T"' EXIT
fail=0
ok() { echo "  ok   $1"; }
no() { echo "  FAIL $1"; fail=1; }

# The stand-in git. Every call is logged. clone copies $GIT_STUB_TEMPLATE into
# the directory named last, and fails when the template is missing or when the
# branch is $GIT_STUB_MISSING_BRANCH. tag is logged and exits 0 without signing.
mkdir -p "$T/bin"
cat > "$T/bin/git" <<'EOF'
#!/usr/bin/env bash
echo "$*" >> "$GIT_STUB_LOG"
case "$1" in
  clone)
    dest=""; branch=""; prev=""
    for a in "$@"; do
      [ "$prev" = --branch ] && branch="$a"
      prev="$a"; dest="$a"
    done
    if [ -n "${GIT_STUB_MISSING_BRANCH:-}" ] && [ "$branch" = "$GIT_STUB_MISSING_BRANCH" ]; then
      echo "fatal: Remote branch $branch not found (stub)" >&2; exit 128
    fi
    [ -d "$GIT_STUB_TEMPLATE" ] || { echo "fatal: cannot read the template (stub)" >&2; exit 128; }
    cp -R "$GIT_STUB_TEMPLATE/." "$dest"
    ;;
  tag) exit 0 ;;
  *) echo "unexpected git call: $*" >&2; exit 99 ;;
esac
EOF
chmod +x "$T/bin/git"

# mk DIR PIN README_PIN: a template whose every targetRevision is PIN and whose README says README_PIN
mk() {
  mkdir -p "$1/bootstrap/applications"
  printf 'spec:\n  sources:\n  - targetRevision: %s\n  - targetRevision: main\n' "$2" > "$1/bootstrap/applications/layer-a.yaml"
  printf 'spec:\n  sources:\n  - targetRevision: %s\n' "$2" > "$1/bootstrap/applications/layer-b.yaml"
  printf '# Site\n\nPinned to **%s**.\n' "$3" > "$1/README.md"
}
mk "$T/tpl-final" v1.2.3 v1.2.3
mk "$T/tpl-stale" v1.2.2 v1.2.2
mk "$T/tpl-rc1" v1.2.3-rc1 v1.2.3-rc1
mk "$T/tpl-rc2" v1.2.3-rc2 v1.2.3-rc2
mkdir -p "$T/tpl-empty"

# run TAG TEMPLATE [MISSING_BRANCH]: sets out and rc; the stand-in's calls go to $T/log
run() {
  : > "$T/log"
  out="$(cd "$T" && env PATH="$T/bin:$PATH" GIT_STUB_LOG="$T/log" GIT_STUB_TEMPLATE="$2" GIT_STUB_MISSING_BRANCH="${3:-}" bash "$SRC" "$1" 2>&1)"; rc=$?
}
cloned() { grep -q -- "--branch $1 " "$T/log"; }          # the template was read on branch $1
tagged() { grep -qx "tag -s $1 -m Tockmox ${1#v}" "$T/log"; } # the exact tag call was made
no_tag() { ! grep -q '^tag ' "$T/log"; }
first_call() { sed -n 1p "$T/log" | cut -d' ' -f1; }

# 1. a final tag the template pins
run v1.2.3 "$T/tpl-final"
if [ "$rc" = 0 ] && cloned main && tagged v1.2.3 && [ "$(first_call)" = clone ]; then
  ok "a final tag the template pins is signed, after the template was read on main"
else
  no "final tag pinned: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

# 2. the template pins the previous release
run v1.2.3 "$T/tpl-stale"
if [ "$rc" != 0 ] && no_tag && echo "$out" | grep -q 'not pinned to v1.2.3'; then
  ok "a template on the previous release refuses the tag, and nothing is signed"
else
  no "stale template: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

# 3. the template cannot be cloned
run v1.2.3 "$T/no-such-template"
if [ "$rc" != 0 ] && no_tag && echo "$out" | grep -q 'could not clone'; then
  ok "an unreadable template refuses the tag, and nothing is signed"
else
  no "unreadable template: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

# 4. the template clones, but holds no applications directory
run v1.2.3 "$T/tpl-empty"
if [ "$rc" != 0 ] && no_tag && echo "$out" | grep -q 'bootstrap/applications directory'; then
  ok "a template with no applications directory refuses the tag, and nothing is signed"
else
  no "empty template: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

# 5. the rc's pin branch is missing
run v1.2.3-rc2 "$T/tpl-rc2" pin-v1.2.3-rc2
if [ "$rc" != 0 ] && no_tag && echo "$out" | grep -q 'could not clone'; then
  ok "a missing rc pin branch refuses the tag, and nothing is signed"
else
  no "missing rc branch: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

# 6. an rc the template pins on its own branch
run v1.2.3-rc2 "$T/tpl-rc2"
if [ "$rc" = 0 ] && cloned pin-v1.2.3-rc2 && tagged v1.2.3-rc2 && [ "$(first_call)" = clone ]; then
  ok "an rc the template pins on pin-vX.Y.Z-rcN is signed, after that branch was read"
else
  no "rc pinned: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

# 7. the template still pins the earlier rc
run v1.2.3-rc2 "$T/tpl-rc1"
if [ "$rc" != 0 ] && no_tag && echo "$out" | grep -q 'not pinned to v1.2.3-rc2'; then
  ok "a template still on the earlier rc refuses the next rc, and nothing is signed"
else
  no "stale rc: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

# 8. names that are not release tags: refused before any clone
for name in 1.2.3 v1.2 main v1.2.3-beta; do
  run "$name" "$T/tpl-final"
  if [ "$rc" != 0 ] && [ ! -s "$T/log" ] && echo "$out" | grep -q 'is not a release tag'; then
    ok "$name is refused before the template is read, and nothing is signed"
  else
    no "$name: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
  fi
done

# 9. no tag name at all
run "" "$T/tpl-final"
if [ "$rc" != 0 ] && [ ! -s "$T/log" ] && echo "$out" | grep -q 'usage: tools/sign-release-tag.sh'; then
  ok "no tag name prints the usage, and nothing else runs"
else
  no "no tag name: rc=$rc, calls: $(tr '\n' ';' < "$T/log"), out: $(echo "$out" | tail -3 | tr '\n' ';')"
fi

[ "$fail" = 0 ] && echo "test-sign-release-tag: all passed" || echo "test-sign-release-tag: FAILED"
exit "$fail"
