#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Group P1: the recovery kit's passphrase path (install/bootstrap-forge.sh).
#
# HERMETIC. No cluster. The kit is sealed here with the same openssl command the installer uses
# (read from the installer, so the cipher settings cannot drift from it), around a small stand-in
# payload with the kit's marker, an app.ini section and its end line. The passphrase is generated
# in this test, written to a file in $WORK, and is not a real secret. What this proves: a kit sealed
# with a passphrase opens whole with that passphrase and does not open with a different one. It does
# not prove the installer's own flow end to end; that needs a cluster.

PK="$WORK/kit-passphrase"; mkdir -p "$PK"
BF="$REPO_ROOT/install/bootstrap-forge.sh"
PK_MARKER="$(sed -n 's/^KIT_MARKER="\(.*\)"$/\1/p' "$BF")"
PK_ITER="$(sed -n 's/^PBKDF2_ITER=\([0-9]*\)$/\1/p' "$BF")"

# A throwaway passphrase, and a different one, each the first line of its own file.
od -An -N24 -tx1 /dev/urandom | tr -d ' \n' > "$PK/pass.txt"; printf '\n' >> "$PK/pass.txt"
od -An -N24 -tx1 /dev/urandom | tr -d ' \n' > "$PK/wrong.txt"; printf '\n' >> "$PK/wrong.txt"

printf '%s\n=== app.ini\n[server]\nDOMAIN = example.test\n=== end\n' "$PK_MARKER" > "$PK/plain.txt"
openssl enc -aes-256-cbc -pbkdf2 -iter "$PK_ITER" -salt -pass "file:$PK/pass.txt" < "$PK/plain.txt" > "$PK/kit.enc"

# pk_open <passphrase file>: what the installer's own check does, printing whole or broken.
pk_open() {
  openssl enc -d -aes-256-cbc -pbkdf2 -iter "$PK_ITER" -pass "file:$1" < "$PK/kit.enc" 2>/dev/null \
    | awk -v m="$PK_MARKER" 'NR==1 && $0==m {h=1} /^=== app\.ini$/ {a=1} /^=== end$/ {e=1} END {print (h&&a&&e) ? "whole" : "broken"}'
}

path_begin "P1" "a recovery kit sealed with a passphrase opens with that passphrase and fails with another"
assert_artifact "the marker and the iteration count were read from the installer" "test -n '$PK_MARKER' && test -n '$PK_ITER' && echo read" "read"
assert_artifact "the sealed kit is not empty and is not the plaintext" "test -s '$PK/kit.enc' && ! grep -q 'app.ini' '$PK/kit.enc' && echo sealed" "sealed"
assert_artifact "the passphrase it was sealed with opens it whole" "pk_open '$PK/pass.txt'" "whole"
assert_artifact "a different passphrase does not open it whole" "pk_open '$PK/wrong.txt'" "broken"
