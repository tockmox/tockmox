#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Group PR1-PR5: install/prereqs-report.sh, the one list of the tools the installer
# needs on the workstation it runs on.
#
# HERMETIC. Each case runs the script with PATH set to a folder holding shims for exactly the tools that
# case names, so what the script finds is decided by the case and not by whatever this runner has
# installed. No cluster is consulted and no network is used.

PRS="$REPO_ROOT/install/prereqs-report.sh"
PR_BASH="$(command -v bash)"

# pr_run <case dir> <tool>...  -> runs the script with only those tools on PATH; output in <case dir>/out.txt,
# exit status in PR_STATUS. A tool that is not named is missing.
pr_run() {
  local dir="$1" tool
  shift
  mkdir -p "$dir/bin"
  for tool in "$@"; do
    printf '#!/bin/sh\nexit 0\n' > "$dir/bin/$tool"
    chmod +x "$dir/bin/$tool"
  done
  set +e
  env -i PATH="$dir/bin" "$PR_BASH" "$PRS" >"$dir/out.txt" 2>&1
  PR_STATUS=$?
  set -e
}

path_begin "PR1" "install/prereqs-report.sh, every tool present: exit 0 and no missing line"
pr_run "$WORK/prs-all" git kubectl helm openssl kubeseal curl tar

assert_artifact \
  "all seven tools present: the script exits 0" \
  "echo $PR_STATUS" \
  "0"

assert_artifact \
  "all seven tools present: no line names a missing tool" \
  "grep -c '^missing:' '$WORK/prs-all/out.txt' || true" \
  "0"

path_begin "PR2" "install/prereqs-report.sh, one tool missing: exit 1 and that tool is named"
pr_run "$WORK/prs-one" git kubectl helm openssl curl tar

assert_artifact \
  "one tool missing: the script exits 1" \
  "echo $PR_STATUS" \
  "1"

assert_artifact \
  "one tool missing: its name is on a missing line" \
  "grep -c '^missing: kubeseal$' '$WORK/prs-one/out.txt' || true" \
  "1"

assert_artifact \
  "one tool missing: exactly one missing line" \
  "grep -c '^missing:' '$WORK/prs-one/out.txt' || true" \
  "1"

path_begin "PR3" "install/prereqs-report.sh, two tools missing: both are named in one run"
pr_run "$WORK/prs-two" git kubectl kubeseal curl tar

assert_artifact \
  "two tools missing: the script exits 1" \
  "echo $PR_STATUS" \
  "1"

assert_artifact \
  "two tools missing: both are named, one line each, in list order" \
  "{ grep '^missing:' '$WORK/prs-two/out.txt' || true; } | tr '\n' '|'" \
  "missing: helm|missing: openssl|"

path_begin "PR4" "install/prereqs-report.sh, no tool present: all seven are named in one run"
pr_run "$WORK/prs-none"

assert_artifact \
  "no tool present: the script exits 1" \
  "echo $PR_STATUS" \
  "1"

assert_artifact \
  "no tool present: all seven are named, one line each" \
  "grep -c '^missing:' '$WORK/prs-none/out.txt' || true" \
  "7"

path_begin "PR5" "install/prereqs-report.sh, curl and tar missing: exit 1 and both are named"
pr_run "$WORK/prs-curl-tar" git kubectl helm openssl kubeseal

assert_artifact \
  "curl and tar missing: the script exits 1" \
  "echo $PR_STATUS" \
  "1"

assert_artifact \
  "curl and tar missing: both are named, one line each, in list order" \
  "{ grep '^missing:' '$WORK/prs-curl-tar/out.txt' || true; } | tr '\n' '|'" \
  "missing: curl|missing: tar|"
