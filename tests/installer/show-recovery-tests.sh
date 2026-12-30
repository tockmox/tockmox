#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Group SR1: `tockmox-install.sh show-recovery --which admin` (install/tockmox-install.sh).
#
# HERMETIC. No cluster. Each kit is sealed here around made-up values, and each of them is written out as a
# test value. The kit writer's openssl settings are read from bootstrap-forge.sh, so they cannot drift from it.
# The age kit is sealed with the fake age shim, so it proves the invocation shape and not age's own crypto:
# real age is not run here. What this proves: the subcommand prints the administrator's two lines only with the
# right passphrase or identity, refuses everything else with a plain message and prints nothing, and writes no file.

SR="$WORK/show-recovery"; mkdir -p "$SR/cwd" "$SR/tmp" "$SR/state"
SR_SHIMS="$HERE/lib/shims"
SR_BF="$REPO_ROOT/install/bootstrap-forge.sh"
SR_MARKER="$(sed -n 's/^KIT_MARKER="\(.*\)"$/\1/p' "$SR_BF")"
SR_ITER="$(sed -n 's/^PBKDF2_ITER=\([0-9]*\)$/\1/p' "$SR_BF")"
SR_REAL_OPENSSL="$(command -v openssl)"

# Made-up values, each one a test value. Neither is a credential.
SR_USER="test-admin-user"
SR_ADMIN_PW="TEST-ONLY-admin-password-4f1a"
{ od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; printf '\n'; } > "$SR/pass.txt"
{ od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; printf '\n'; } > "$SR/wrong.txt"
SR_PASS="$(head -n 1 "$SR/pass.txt")"
SR_WRONG="$(head -n 1 "$SR/wrong.txt")"
printf 'test-identity-not-a-key\n' > "$SR/identity.txt"

# The plaintext of each kit, in the kit writer's order: marker, header, app.ini, forge-admin, end.
printf '%s\ncreated: 2026-12-29T00:00:00Z\nsite: test-site\n=== app.ini\n[server]\nDOMAIN = example.test\n=== forge-admin\n%s\n%s\n=== end\n' \
  "$SR_MARKER" "$SR_USER" "$SR_ADMIN_PW" > "$SR/kit-plain.txt"
printf '%s\n=== app.ini\n[server]\nDOMAIN = example.test\n=== end\n' "$SR_MARKER" > "$SR/no-admin-plain.txt"
printf '%s\n=== app.ini\n[server]\nDOMAIN = example.test\n=== forge-admin\n%s\n%s\n' \
  "$SR_MARKER" "$SR_USER" "$SR_ADMIN_PW" > "$SR/cut-plain.txt"
printf 'hello, this is a test file and not a kit\n' > "$SR/not-kit-plain.txt"

# sr_seal <plaintext> <kit>: the kit writer's openssl command, with the passphrase in a file.
sr_seal() { openssl enc -aes-256-cbc -pbkdf2 -iter "$SR_ITER" -salt -pass "file:$SR/pass.txt" < "$1" > "$2"; }
sr_seal "$SR/kit-plain.txt" "$SR/kit.enc"
sr_seal "$SR/no-admin-plain.txt" "$SR/no-admin.enc"
sr_seal "$SR/cut-plain.txt" "$SR/cut.enc"
sr_seal "$SR/not-kit-plain.txt" "$SR/not-kit.enc"

# The age kit, sealed by the fake age shim with the same `age -r` shape bootstrap-forge.sh uses.
env FAKE_STATE="$SR/state" REAL_OPENSSL="$SR_REAL_OPENSSL" bash "$SR_SHIMS/age" -r test-recipient \
  < "$SR/kit-plain.txt" > "$SR/kit.age"

# sr_run <PATH> <args...>: the subcommand, from its own directory and TMPDIR, with stdout, stderr and the
# exit code kept apart in $SR/out, $SR/err and $SR/rc.
sr_run() {
  local path="$1" rc=0; shift
  ( cd "$SR/cwd" && env PATH="$path" FAKE_STATE="$SR/state" REAL_OPENSSL="$SR_REAL_OPENSSL" TMPDIR="$SR/tmp" NO_COLOR=1 \
      bash "$INSTALLER" show-recovery "$@" ) > "$SR/out" 2> "$SR/err" < /dev/null || rc=$?
  printf '%s\n' "$rc" > "$SR/rc"
}

# sr_refused <args...>: prints "refused" only when nothing reached stdout, the exit code was not zero, the
# message says nothing was printed, and no passphrase or password is in either stream. Anything else is named.
sr_refused() {
  sr_run "$PATH" "$@"
  local s verdict=refused
  [ -s "$SR/out" ] && verdict=printed
  [ "$(cat "$SR/rc")" -ne 0 ] || verdict=exit-zero
  grep -qF "Nothing was printed" "$SR/err" || verdict="$verdict no-plain-message"
  for s in "$SR_PASS" "$SR_WRONG" "$SR_ADMIN_PW"; do
    grep -qF -- "$s" "$SR/err" "$SR/out" && verdict="$verdict leaked"
  done
  echo "$verdict"
}

path_begin "SR1" "show-recovery prints the administrator's lines with the passphrase, and nothing without it"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "with the passphrase, the administrator's user and password lines are printed and the exit code is 0" \
  'sr_run "$PATH" --which admin --kit "$SR/kit.enc" --passphrase-file "$SR/pass.txt"; cat "$SR/out" "$SR/rc"' \
  "$(printf '%s\n%s\n0' "$SR_USER" "$SR_ADMIN_PW")"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "with the age identity, an age kit prints the same two lines and the exit code is 0" \
  'sr_run "$SR_SHIMS:$PATH" --which admin --kit "$SR/kit.age" --age-identity "$SR/identity.txt"; cat "$SR/out" "$SR/rc"' \
  "$(printf '%s\n%s\n0' "$SR_USER" "$SR_ADMIN_PW")"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "without the passphrase, nothing is printed, the exit code is not zero, and the message says so" \
  'sr_refused --which admin --kit "$SR/kit.enc"' "refused"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "a wrong passphrase prints nothing, exits non-zero, and echoes neither passphrase" \
  'sr_refused --which admin --kit "$SR/kit.enc" --passphrase-file "$SR/wrong.txt"' "refused"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "a file that is not a recovery kit is refused with nothing printed" \
  'sr_refused --which admin --kit "$SR/not-kit.enc" --passphrase-file "$SR/pass.txt"' "refused"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "a kit without the administrator section is refused with nothing printed" \
  'sr_refused --which admin --kit "$SR/no-admin.enc" --passphrase-file "$SR/pass.txt"' "refused"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "a kit cut short, with no end line, is refused with nothing printed" \
  'sr_refused --which admin --kit "$SR/cut.enc" --passphrase-file "$SR/pass.txt"' "refused"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "a missing --which is refused with nothing printed" \
  'sr_refused --kit "$SR/kit.enc" --passphrase-file "$SR/pass.txt"' "refused"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "a --which other than admin is refused with nothing printed" \
  'sr_refused --which alert --kit "$SR/kit.enc" --passphrase-file "$SR/pass.txt"' "refused"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "the refusal for another --which names what it knows" \
  'sr_run "$PATH" --which alert --kit "$SR/kit.enc" --passphrase-file "$SR/pass.txt"; grep -q "It knows: admin" "$SR/err" && echo names-admin' \
  "names-admin"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "a successful run writes no file: the working directory and TMPDIR stay empty" \
  'sr_run "$PATH" --which admin --kit "$SR/kit.enc" --passphrase-file "$SR/pass.txt"; find "$SR/cwd" "$SR/tmp" -type f | wc -l | tr -d " "' \
  "0"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "the passphrase is read from a file with -pass file:, never given as a -pass pass: argument" \
  'grep -qF -- "-pass \"file:\$SR_PASS\"" "$INSTALLER" && ! grep -qF -- "-pass pass:" "$INSTALLER" && echo file-only' \
  "file-only"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "the kit marker and the iteration count are the installer's, the same as bootstrap-forge.sh" \
  'grep -qF "SR_MARKER=\"$SR_MARKER\"" "$INSTALLER" && grep -qF "SR_ITER=$SR_ITER" "$INSTALLER" && echo same' \
  "same"
# shellcheck disable=SC2016  # assert_artifact runs this text later, so its $ names expand there, not here
assert_artifact "the usage names the subcommand on one line" \
  'bash "$INSTALLER" --help | grep -c "^  show-recovery "' \
  "1"
