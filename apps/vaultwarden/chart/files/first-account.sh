# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Invites the first person, and only while there is no account and no invitation at all.
#
# It starts Vaultwarden for a moment, reachable only from inside this container, with an admin password made
# here that nobody sees and that ends with it. The invitation is made by Vaultwarden's own code.
set -eu
umask 077
[ -n "${FIRST_ACCOUNT:-}" ] || { echo "OK: no first account is set"; exit 0; }
case "$FIRST_ACCOUNT" in
  *[!A-Za-z0-9@._+-]* | *@*@* | @* | *@) echo "STOP: firstAccount is not an e-mail address"; exit 1 ;;
  *@*) ;;
  *) echo "STOP: firstAccount is not an e-mail address"; exit 1 ;;
esac
at=http://127.0.0.1:8081
head -c 48 /dev/urandom | sha256sum | cut -d' ' -f1 | tr -d '\n' > /tmp/pass

start() {
  ADMIN_TOKEN="$(cat /tmp/pass)" ROCKET_ADDRESS=127.0.0.1 ROCKET_PORT=8081 DOMAIN="$at" SSO_ENABLED=false \
    LOG_LEVEL=error /vaultwarden > /tmp/server.log 2>&1 &
  server=$!
}
trap 'kill "$server" 2>/dev/null || true; rm -f /tmp/pass /tmp/cookie /tmp/head' EXIT
start
tries=0
until curl -sf -o /dev/null --max-time 5 "$at/alive"; do
  tries=$((tries + 1))
  [ "$tries" -lt 100 ] || { echo "STOP: Vaultwarden did not start. Is the database up?"; tail -n 5 /tmp/server.log; exit 1; }
  # It gives up when the database is not there yet.
  kill -0 "$server" 2>/dev/null || start
  sleep 3
done

curl -sf -o /dev/null -D /tmp/head --max-time 20 --data-urlencode token@/tmp/pass "$at/admin"
sed -n 's/^[Ss]et-[Cc]ookie: \(VW_ADMIN=[^;]*\).*/Cookie: \1/p' /tmp/head > /tmp/cookie
[ -s /tmp/cookie ] || { echo "STOP: could not ask Vaultwarden who has an account"; exit 1; }
people="$(curl -sf --max-time 20 -H @/tmp/cookie "$at/admin/users")"
if [ "$people" != "[]" ]; then echo "OK: there are accounts already, so nobody was invited"; exit 0; fi
printf '{"email":"%s"}' "$FIRST_ACCOUNT" \
  | curl -sf -o /dev/null --max-time 20 -H @/tmp/cookie -H 'Content-Type: application/json' --data-binary @- "$at/admin/invite"
echo "OK: the first account is invited"
