#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# tools/mint-secrets.sh, the local container runtime route for the ntfy credentials.
#
# podman does not guess a registry for a short image name when it cannot ask, and
# the script feeds it through a pipe. The stub runtime does the same: it runs only
# an image named with its registry. A runtime that runs nothing must end the
# script with a message, not without a word.
#
# HERMETIC: the runtimes, kubectl and kubeseal are stubs. No value is printed.
#
# Usage: tests/mint-secrets/ntfy-local-runtime-test.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="$HERE/../../tools/mint-secrets.sh"
W="$(mktemp -d "${TMPDIR:-/tmp}/ntfy-local.XXXXXX")"
trap 'rm -rf "$W"' EXIT
FAILS=0
ok()   { echo "  ok   $1"; }
fail() { echo "  FAIL $1" >&2; FAILS=$((FAILS + 1)); }

BIN="$W/bin"; mkdir -p "$BIN"
printf '#!/bin/sh\nexit 1\n' > "$BIN/docker"; cp "$BIN/docker" "$BIN/nerdctl"
cat > "$BIN/podman" <<'EOS'
#!/bin/bash
[ "$1" != info ] || exit 0
[ -z "${STUB_BROKEN:-}" ] || { echo "Error: the stand-in cannot run images" >&2; exit 125; }
case " $* " in
  *" docker.io/binwiederhier/ntfy:"*) ;;
  *) echo "Error: short-name resolution enforced but cannot prompt without a TTY" >&2; exit 125 ;;
esac
case " $* " in
  *" user hash "*) cat >/dev/null; printf '$2a$10$%s\n' "$(printf 'a%.0s' $(seq 53))" ;;
  *) printf 'tk_%s\n' standin0000000000000000000000 ;;
esac
EOS
printf '#!/bin/sh\ncat >/dev/null\nprintf "kind: SealedSecret\\nspec:\\n  encryptedData: {}\\n"\n' > "$BIN/kubeseal"
printf '#!/bin/sh\necho stub-context\n' > "$BIN/kubectl"
chmod +x "$BIN"/*
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$W/key.pem" -out "$W/cert.pem" -days 1 -subj /CN=stub >/dev/null 2>&1
printf 'standin-%s' "$RANDOM$RANDOM" > "$W/pw"

mint() { # output folder
  PATH="$BIN:$PATH" "$SCRIPT" --cert "$W/cert.pem" --out "$1" --only ntfy --no-next --ntfy-password-file "$W/pw"
}

if mint "$W/out" > "$W/log" 2>&1 && [ -s "$W/out/ntfy-auth.sealed.yaml" ]; then
  ok "podman gets the image with its registry, and the Secret is sealed"
else
  fail "the ntfy Secret was not made: $(tail -n 2 "$W/log")"
fi
if STUB_BROKEN=1 mint "$W/out2" > "$W/log2" 2>&1; then
  fail "a runtime that runs nothing did not fail the script"
elif grep -q 'returned no bcrypt hash' "$W/log2"; then
  ok "a runtime that runs nothing ends the script with a message"
else
  fail "the script ended without saying why"
fi
[ "$FAILS" -eq 0 ] || exit 1
echo "PASS"
