# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Fills in the random key SearXNG signs its cookies with, if it is missing. A value that exists is never
# changed, so a Secret made by hand or sealed keeps working. Nothing here prints a value, and no value is
# ever in an argument: the patch goes to kubectl from a file that only this pod can read.
#
#   NAMESPACE, SECRET, KEY      the app's Secret and the one key it must hold
set -eu
umask 077
: "${NAMESPACE:?}" "${SECRET:?}" "${KEY:?}"
trap 'rm -f /tmp/patch' EXIT

# The chart declares the Secret with no data, so wait until Argo CD has made it.
i=0
until kubectl -n "$NAMESPACE" get secret "$SECRET" -o name > /dev/null 2>&1; do
  i=$((i + 1))
  [ "$i" -le 60 ] || { echo "STOP: the Secret $SECRET in $NAMESPACE does not exist after 300 s"; exit 1; }
  sleep 5
done

if [ -n "$(kubectl -n "$NAMESPACE" get secret "$SECRET" -o "jsonpath={.data.$KEY}")" ]; then
  echo "OK: $KEY is there already"
  exit 0
fi
value="$(head -c 48 /dev/urandom | sha256sum | cut -d' ' -f1 | tr -d '\n' | base64 | tr -d '\n')"
printf '{"data":{"%s":"%s"}}' "$KEY" "$value" > /tmp/patch
kubectl -n "$NAMESPACE" patch secret "$SECRET" --type merge --patch-file /tmp/patch > /dev/null
echo "OK: $KEY was made"
