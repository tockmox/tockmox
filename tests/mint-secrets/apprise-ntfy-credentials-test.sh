#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The Apprise config that `tools/mint-secrets.sh --with-apprise` writes must reach
# the shipped ntfy, which refuses an anonymous publish. Either the ntfy URL in the
# minted config carries credentials, or the NOT MINTED summary says plainly that
# the operator must add them.
#
# HERMETIC. kubectl, kubeseal and the container runtimes are stubs in a temporary
# directory; every value is a throwaway made here. kubeseal's stub keeps the
# manifest it was handed so the test can read the Apprise key back, and no value
# is ever printed.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../../tools/mint-secrets.sh"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/cap"

# No local runtime answers, so the ntfy image runs through the kubectl stub.
for r in docker podman nerdctl; do
  printf '#!/bin/sh\nexit 1\n' > "$T/bin/$r"
done

TOKEN="tk_$(printf 'x%.0s' 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30)"
# shellcheck disable=SC2016 # the bcrypt prefix is literal text, not an expansion
HASH='$2a$10$abcdefghijklmnopqrstuuABCDEFGHIJKLMNOPQRSTUVWXYZ01234'
cat > "$T/bin/kubectl" <<EOF
#!/bin/sh
case " \$* " in
  *" run "*" user "*) cat >/dev/null; printf '%s\n' '$HASH' ;;
  *" logs "*)         printf '%s\n' '$TOKEN' ;;
esac
exit 0
EOF

# Records each manifest on stdin under the Secret's name, then emits a
# SealedSecret-shaped file so the script's own artifact check passes.
cat > "$T/bin/kubeseal" <<EOF
#!/bin/sh
f="$T/cap/\$\$"
cat > "\$f"
n=\$(sed -n 's/^  name: //p' "\$f" | head -1)
mv "\$f" "$T/cap/\$n"
printf 'kind: SealedSecret\n'
EOF
chmod +x "$T"/bin/*
printf 'throwaway\n' > "$T/cert.pem"

fail=0
check() { # description, status
  if [ "$2" = ok ]; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi
}

# The decoded value of one key of one captured Secret, or nothing.
value_of() { # secret key
  local f="$T/cap/$1" line
  [ -e "$f" ] || return 0
  line=$(sed -n "s/^  $2: //p" "$f" | head -1)
  [ -n "$line" ] || return 0
  printf '%s' "$line" | openssl base64 -d -A
}

run() { # outdir [args...]
  local out="$1"; shift
  rm -f "$T"/cap/tockmox-*
  PATH="$T/bin:$PATH" bash "$SCRIPT" --cert "$T/cert.pem" --context stub --yes \
    --out "$out" "$@" >"$T/stdout" 2>"$T/stderr" || { echo "mint-secrets exited non-zero"; cat "$T/stderr" >&2; exit 1; }
}

# Case 1: a stock run mints ntfy and the Apprise config together.
run "$T/out1" --with-apprise --ntfy-password throwaway-pw
url=$(value_of tockmox-apprise-config tockmox)
case "$url" in
  tockmox=ntfy://*@tockmox-ntfy.*) check "the minted ntfy URL carries credentials" ok ;;
  *) if grep -qi 'apprise.*credentials' "$T/stdout"; then
       check "the summary says the operator must add credentials" ok
     else
       check "the ntfy URL carries credentials, or the summary says to add them" bad
     fi ;;
esac
case "$url" in
  tockmox=ntfy://*"$TOKEN"@*) check "the credential is the bridge token minted in the same run" ok ;;
  *) check "the credential is the bridge token minted in the same run" bad ;;
esac
case "$(cat "$T/stdout" "$T/stderr")" in
  *"$TOKEN"*) check "the token never reaches the output" bad ;;
  *) check "the token never reaches the output" ok ;;
esac

# Case 2: ntfy is not minted (no password), so no token exists to carry. The
# config must not pretend: the summary has to say credentials are the operator's.
run "$T/out2" --with-apprise --no-prompt
if grep -qi 'apprise.*credentials' "$T/stdout"; then
  check "without a token the summary says the operator must add credentials" ok
else
  check "without a token the summary says the operator must add credentials" bad
fi

# Case 3: the closing advice. It must name the command that writes an encrypted key
# backup, and never one that writes the sealing key in the clear.
if grep -q 'bootstrap-secrets --mode reuse' "$T/stdout"; then
  check "the closing advice names the encrypted key backup" ok
else
  check "the closing advice names the encrypted key backup" bad
fi
if grep -Eq 'get secret|-o yaml' "$T/stdout"; then
  check "the closing advice offers no command that writes the key unencrypted" bad
else
  check "the closing advice offers no command that writes the key unencrypted" ok
fi

exit "$fail"
