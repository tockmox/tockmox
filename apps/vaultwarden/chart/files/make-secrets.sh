# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Fills in the random values Vaultwarden needs, and only the ones that are missing. A value that exists is never
# changed, so a Secret made by hand or sealed keeps working. Nothing here prints a value, and no value is
# ever in an argument: a patch goes to kubectl from a file that only this pod can read.
#
#   NAMESPACE, SECRET           the app's Secret, which holds the keys in APP_KEYS (may be empty) and CLIENT_KEY
#   IDENTITY_NAMESPACE, SSO_SECRET, SSO_KEY
#                               where the identity layer reads the client secret
set -eu
umask 077
: "${NAMESPACE:?}" "${SECRET:?}" "${CLIENT_KEY:?}" "${IDENTITY_NAMESPACE:?}" "${SSO_SECRET:?}" "${SSO_KEY:?}"
trap 'rm -f /tmp/patch' EXIT

# The chart declares both Secrets with no data, so wait until Argo CD has made them.
wait_for() {
  i=0
  until kubectl -n "$1" get secret "$2" -o name > /dev/null 2>&1; do
    i=$((i + 1))
    [ "$i" -le 60 ] || { echo "STOP: the Secret $2 in $1 does not exist after 300 s"; exit 1; }
    sleep 5
  done
}

# The value of one key, still encoded. Empty when the key is not there.
value() { kubectl -n "$1" get secret "$2" -o "jsonpath={.data.$3}"; }

# put NAMESPACE SECRET KEY ENCODED-VALUE: adds one key, and touches no other.
put() {
  printf '{"data":{"%s":"%s"}}' "$3" "$4" > /tmp/patch
  kubectl -n "$1" patch secret "$2" --type merge --patch-file /tmp/patch > /dev/null
  rm -f /tmp/patch
}

make() { head -c 48 /dev/urandom | sha256sum | cut -d' ' -f1 | tr -d '\n' | base64 | tr -d '\n'; }

wait_for "$NAMESPACE" "$SECRET"
wait_for "$IDENTITY_NAMESPACE" "$SSO_SECRET"

for key in ${APP_KEYS:-}; do
  if [ -n "$(value "$NAMESPACE" "$SECRET" "$key")" ]; then
    echo "OK: $key is there already"
  else
    put "$NAMESPACE" "$SECRET" "$key" "$(make)"
    echo "OK: $key was made"
  fi
done

# The client secret lives in two places. Whichever one has it is the master, and the other is filled from it.
mine="$(value "$NAMESPACE" "$SECRET" "$CLIENT_KEY")"
shared="$(value "$IDENTITY_NAMESPACE" "$SSO_SECRET" "$SSO_KEY")"
if [ -n "$mine" ] && [ -n "$shared" ] && [ "$mine" != "$shared" ]; then
  echo "WARNING: the client secret in $NAMESPACE and the one in $IDENTITY_NAMESPACE differ. Neither was changed."
  exit 0
fi
if [ -z "$mine" ]; then
  mine="${shared:-$(make)}"
  put "$NAMESPACE" "$SECRET" "$CLIENT_KEY" "$mine"
  echo "OK: $CLIENT_KEY was made"
else
  echo "OK: $CLIENT_KEY is there already"
fi
if [ -z "$shared" ]; then
  put "$IDENTITY_NAMESPACE" "$SSO_SECRET" "$SSO_KEY" "$mine"
  echo "OK: $SSO_KEY was written for the identity layer"
else
  echo "OK: $SSO_KEY is there already"
fi
