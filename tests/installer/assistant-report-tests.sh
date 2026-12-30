#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Group AR: install/assistant-report.py, the file with the state of the platform
# that a person gives to an assistant, and the `assistant` subcommand that reaches it.
#
# HERMETIC. The program's own cases are Python's unittest (tests/installer/assistant), with a stand-in
# kubectl that writes down each call. Here: those cases run as one assertion, and the subcommand is
# proven to reach the program, on a stand-in kubectl that answers with nothing.

AR_DIR="$WORK/assistant-report"
mkdir -p "$AR_DIR/bin" "$AR_DIR/cwd"
cat > "$AR_DIR/bin/kubectl" <<'EOF'
#!/bin/sh
echo "$*" >> "$AR_CALLS"
echo '{"items": []}'
EOF
chmod +x "$AR_DIR/bin/kubectl"

path_begin "AR" "install/assistant-report.py: a report with no free text from the cluster, and the subcommand that writes it"

assert_artifact "every assistant report test passes" \
  "cd '$REPO_ROOT' && python3 -B -m unittest discover -s tests/installer/assistant -p 'test_*.py' >'$WORK/ar-tests.txt' 2>&1 && echo passed || tail -n 40 '$WORK/ar-tests.txt'" "passed"

assert_artifact "the installer's usage lists the assistant subcommand" \
  "bash '$INSTALLER' --help 2>&1 | grep -c 'assistant report' || true" "1"

assert_artifact "assistant alone prints the help" \
  "bash '$INSTALLER' assistant 2>&1 | grep -c '^Usage: tockmox-install.sh assistant report' || true" "1"

assert_artifact "assistant --help prints the help" \
  "bash '$INSTALLER' assistant --help 2>&1 | grep -c '^Usage: tockmox-install.sh assistant report' || true" "1"

assert_artifact "an unknown word prints the help and exits 2" \
  "bash '$INSTALLER' assistant bogus >'$AR_DIR/unknown.txt' 2>&1; echo \$?; grep -c '^Usage:' '$AR_DIR/unknown.txt'" \
  "$(printf '2\n1')"

assert_artifact "the subcommand reaches the program: the file starts with its marker" \
  "(cd '$AR_DIR/cwd' && AR_CALLS='$AR_DIR/kubectl-calls.txt' PATH='$AR_DIR/bin':\"\$PATH\" bash '$INSTALLER' assistant report >/dev/null 2>&1; echo \$?; head -n 1 tockmox-report.md)" \
  "$(printf '0\n# Tockmox report for an assistant')"

assert_artifact "a silent source is not healthy, and the file says so" \
  "grep -c '^Short answer: not healthy' '$AR_DIR/cwd/tockmox-report.md' || true" \
  "1"

assert_artifact "the subcommand ran kubectl twice and nothing else" \
  "grep -c . '$AR_DIR/kubectl-calls.txt'; grep -cE -- '^--request-timeout=[0-9a-z]+ get (applications.argoproj.io -A|nodes) -o json\$' '$AR_DIR/kubectl-calls.txt' || true" \
  "$(printf '2\n2')"

assert_artifact "the file is private to its owner" \
  "stat -c %a '$AR_DIR/cwd/tockmox-report.md' 2>/dev/null || stat -f %Lp '$AR_DIR/cwd/tockmox-report.md'" \
  "600"
