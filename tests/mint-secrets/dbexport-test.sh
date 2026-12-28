#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# tools/mint-secrets.sh --only dbexport: three Secrets for the read-only role of the nightly
# databases export. Authentik's two must hold ONE password, in two namespaces, or the job is
# refused every night. Stand-in kubectl and kubeseal; no cluster.
set -euo pipefail
SCRIPT="$(cd "$(dirname "$0")/../.." && pwd)/tools/mint-secrets.sh"
command -v openssl >/dev/null 2>&1 || { echo "SKIPPED: openssl is not on PATH" >&2; exit 2; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/cap"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/kubectl"
cat > "$T/bin/kubeseal" <<EOF
#!/bin/sh
f="$T/cap/\$\$"
cat > "\$f"
mv "\$f" "$T/cap/\$(sed -n 's/^  namespace: //p' "\$f" | head -1).\$(sed -n 's/^  name: //p' "\$f" | head -1)"
printf 'kind: SealedSecret\n'
EOF
chmod +x "$T"/bin/*
printf 'throwaway\n' > "$T/cert.pem"
fail=0
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
key() { sed -n "s/^  $2: //p" "$T/cap/$1" 2>/dev/null | head -1; }
mint() { PATH="$T/bin:$PATH" bash "$SCRIPT" --cert "$T/cert.pem" --context stub --yes --no-prompt --out "$1" "${@:2}" > "$T/out" 2>&1; }

mint "$T/a" --only dbexport || { cat "$T/out"; echo "FAIL the group is not known"; exit 1; }
# shellcheck disable=SC2012 # three fixed names
check "exactly three files" "$(ls "$T/a" | tr '\n' ' ')" "authentik-db-export-ai.sealed.yaml authentik-db-export.sealed.yaml litellm-db-export.sealed.yaml "
one="$(key tockmox-authentik.tockmox-authentik-db-export password)"
check "Authentik's two hold one password" "$one" "$(key tockmox-ai.tockmox-authentik-db-export password)"
[ -n "$one" ] && [ "$one" != "$(key tockmox-ai.tockmox-litellm-db-export password)" ] && r=yes || r=no
check "the gateway's is another one" "$r" yes
for s in tockmox-authentik.tockmox-authentik-db-export tockmox-ai.tockmox-authentik-db-export tockmox-ai.tockmox-litellm-db-export; do
  check "$s names the role" "$(key "$s" username | openssl base64 -d -A)" tockmox_export
  check "$s has the type CloudNativePG reads" "$(grep -c '^type: kubernetes.io/basic-auth' "$T/cap/$s")" 1
done
grep -qF "$(printf '%s' "$one" | openssl base64 -d -A)" "$T/out" && r=yes || r=no
check "no password reaches the output" "$r" no
rm "$T/a/authentik-db-export-ai.sealed.yaml"
mint "$T/a" --only dbexport && r=0 || r=1
check "half a pair is refused" "$r" 1
mint "$T/b" --ntfy-password throwaway-pw || true
check "a stock run does not mint them" "$(find "$T/b" -name '*db-export*' 2>/dev/null | wc -l | tr -d ' ')" 0
exit $fail
