#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE TEMPLATE DIFF FLAGS A RECORDED GITIGNORE PATTERN THE INSTALLER NO LONGER WRITES.
#
#   ./tools/test-site-template-diff.sh
#
# WHY. tools/site-template-diff.sh flags a recorded only-template or only-generated
# file that stopped being a difference, so the record is kept true. A recorded
# gitignore pattern must be held to the same rule, or a pattern the installer
# stopped writing sits in the record for good.
#
# HOW. A stand-in installer writes a .gitignore with two patterns, the template
# carries one of them, and the record is given to the script in place of the real
# one.
#
# WHAT IT ASSERTS:
#   1. a record that names the one pattern the template lacks passes (exit 0).
#   2. the same record plus a pattern the installer does not write fails (exit 1)
#      and the failure names that pattern.
#   3. an empty record fails (exit 1) and names the pattern the template lacks.
#
# WHAT IT DOES NOT PROVE: that the real installer and the real template agree.
# That is what running tools/site-template-diff.sh against a checkout does.

set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

python3 -c 'import yaml' 2>/dev/null || { echo "test-site-template-diff: SKIP, python3 PyYAML missing"; exit 0; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fail=0

mkdir -p "$TMP/tpl/site/values"
printf 'global: {}\n' > "$TMP/tpl/site/values/global.yaml"
printf 'addressPool: {}\n' > "$TMP/tpl/site/values/platform.yaml"
printf 'keep-me\n' > "$TMP/tpl/.gitignore"

cat > "$TMP/installer.sh" <<'EOF'
#!/usr/bin/env bash
cfg="$2"
dest=$(sed -n 's/^  path: //p' "$cfg")
mkdir -p "$dest"
printf 'keep-me\nonly-installer\n' > "$dest/.gitignore"
EOF

base='only-template site/values/global.yaml
only-template site/values/platform.yaml'

run() { # run <record text>: prints the script's output, returns its exit code
  printf '%s\n' "$1" > "$TMP/record.txt"
  SITE_TEMPLATE_INSTALLER="$TMP/installer.sh" SITE_TEMPLATE_RECORD="$TMP/record.txt" \
    bash tools/site-template-diff.sh "$TMP/tpl" 2>&1
}

out=$(run "$base
gitignore only-installer"); rc=$?
if [ "$rc" -eq 0 ]; then echo "ok   a true gitignore record passes"
else echo "FAIL a true gitignore record should pass (exit $rc)"; echo "$out"; fail=1; fi

out=$(run "$base
gitignore only-installer
gitignore long-gone"); rc=$?
if [ "$rc" -eq 1 ] && grep -q 'long-gone' <<<"$out"; then echo "ok   a stale gitignore record is flagged and named"
else echo "FAIL a stale gitignore record should exit 1 and name long-gone (exit $rc)"; echo "$out"; fail=1; fi

out=$(run "$base"); rc=$?
if [ "$rc" -eq 1 ] && grep -q 'only-installer' <<<"$out"; then echo "ok   an unrecorded gitignore pattern is still flagged"
else echo "FAIL an unrecorded pattern should exit 1 and name only-installer (exit $rc)"; echo "$out"; fail=1; fi

exit "$fail"
