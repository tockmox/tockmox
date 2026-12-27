# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Passes only when both backups are there and recent. The alert reads when this last passed.
#
#   MODE=first   after an install: wait for the first database backup, and start another when one failed
#                (the store's key can reach the namespace after the first attempt)
#   MODE=check   look once
set -eu
newest_db() { # epoch seconds of the newest completed backup of this database, or 0
  kubectl -n "$NAMESPACE" get backups.postgresql.cnpg.io -o json | jq -r --arg db "$DATABASE" '
    [.items[] | select(.spec.cluster.name == $db and .status.phase == "completed")
      | (.status.stoppedAt // empty) | fromdateiso8601] | max // 0'
}
if [ "$MODE" = first ]; then
  try=0
  while [ "$(newest_db)" -eq 0 ]; do
    try=$((try + 1))
    [ "$try" -le 110 ] || { echo "STOP: no database backup has completed. Look at: kubectl -n $NAMESPACE get backups.postgresql.cnpg.io"; exit 1; }
    if [ $((try % 20)) -eq 0 ]; then
      echo "no completed backup yet: starting another"
      printf '%s' "{\"apiVersion\":\"postgresql.cnpg.io/v1\",\"kind\":\"Backup\",\"metadata\":{\"name\":\"$DATABASE-first-$(date -u +%s)\"},\"spec\":{\"cluster\":{\"name\":\"$DATABASE\"},\"method\":\"plugin\",\"pluginConfiguration\":{\"name\":\"barman-cloud.cloudnative-pg.io\"}}}" \
        | kubectl -n "$NAMESPACE" create -f - || true
    fi
    sleep 30
  done
  echo "OK: the first database backup has completed"
  exit 0
fi
# shellcheck disable=SC1091
. /scripts/store.sh
now=$(date -u +%s); fail=0
db=$(newest_db)
if [ "$db" -eq 0 ]; then echo "STOP: there is no completed database backup"; fail=1
elif [ $((now - db)) -gt "$DB_MAX_AGE" ]; then echo "STOP: the newest database backup is $(((now - db) / 3600)) hours old"; fail=1
else echo "OK: database backup, $(((now - db) / 3600)) hours old"; fi
if get latest "$WORK/latest"; then
  at=$(cut -d' ' -f1 "$WORK/latest")
  if [ $((now - at)) -gt "$MEDIA_MAX_AGE" ]; then echo "STOP: the newest photo backup is $(((now - at) / 3600)) hours old"; fail=1
  else echo "OK: photo backup, $(((now - at) / 3600)) hours old, $(cut -d' ' -f3 "$WORK/latest") file(s)"; fi
else echo "STOP: there is no photo backup"; fail=1; fi
exit "$fail"
