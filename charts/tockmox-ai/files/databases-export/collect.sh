#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# The databases export, step 1 of 3: dump each database, and leave one archive for each in
# $WORK/in for the seal step. It runs in the PostgreSQL image and connects as a role that may
# read and not write.
#
# A dump and its row counts come from ONE snapshot, so a restore can be compared table by
# table with what was here. manifest.json is the last member: an archive cut short has none.
#
# DATABASES names what to copy: gateway, signin or both. For each, <NAME>_HOST, _DATABASE,
# _OWNER, _USER and _PASSWORD say where it is and how to read it.
set -eu
: "${DATABASES:?}" "${LIMIT_BYTES:?}" "${WORK:?}" "${SCRIPTS:?}"
umask 077

if [ $# = 0 ]; then
  mkdir -p "$WORK/in"
  GOOD=0
  for KIND in $DATABASES; do
    if sh "$0" "$KIND"; then GOOD=1; else
      # One database must not cost the other its copy. An archive with no manifest is refused
      # by the seal step, which goes on with the rest and fails the job at the end.
      rm -rf "$WORK/collect-$KIND"; : > "$WORK/none"
      tar --format=ustar -cf "$WORK/in/$KIND.tar" -C "$WORK" none
      rm "$WORK/none"
    fi
  done
  [ "$GOOD" = 1 ] || { echo "databases export: no database was copied. Nothing was stored." >&2; exit 1; }
  exit 0
fi

KIND=$1
stop() { echo "databases export: $KIND: $1" >&2; exit 1; }
size() { wc -c < "$1" | tr -d ' '; }
sum() { sha256sum < "$1" | cut -d' ' -f1; }
ask() { psql -X -q -A -t -v ON_ERROR_STOP=1 "$@"; }
# Belt to the role's braces: every session of this step is read-only.
export PGOPTIONS="-c default_transaction_read_only=on" PGCONNECT_TIMEOUT=15 PGAPPNAME=tockmox-databases-export
P=$(printf '%s' "$KIND" | tr '[:lower:]' '[:upper:]')
eval "export PGHOST=\"\$${P}_HOST\" PGDATABASE=\"\$${P}_DATABASE\" PGUSER=\"\$${P}_USER\" PGPASSWORD=\"\$${P}_PASSWORD\"; OWNER=\"\$${P}_OWNER\""
export D="$WORK/collect-$KIND" LIMIT_BYTES
export DUMP="$D/$KIND.dump"
rm -rf "$D"; mkdir -p "$D"

# The network rules reach a new pod a few seconds after it starts, so wait up to a minute for the server.
# pg_isready needs no password: it says whether something answers there, and nothing about the role.
TRY=1
until pg_isready -q -t 5; do
  [ "$TRY" -lt "${REACH_TRIES:-12}" ] || stop "the database server $PGHOST does not answer."
  TRY=$((TRY + 1)); sleep 5
done

# After a restore an application is on a database with another name. A copy of the one it left
# would look fine every night, so look at where its own role is connected.
ELSEWHERE=$(ask -v owner="$OWNER" <<'SQL'
SELECT coalesce(string_agg(DISTINCT datname, ', '), '') FROM pg_stat_activity
WHERE usename = :'owner' AND datname <> current_database()
  AND NOT EXISTS (SELECT 1 FROM pg_stat_activity WHERE usename = :'owner' AND datname = current_database());
SQL
) || stop "cannot read the database $PGDATABASE as $PGUSER. Is the read-only role there, with the password in this job's Secret?"
[ -z "$ELSEWHERE" ] || stop "the application uses the database $ELSEWHERE, and this job is set to copy $PGDATABASE. Name the one in use."

# The dump runs inside the transaction whose snapshot it uses. One byte over the limit is
# enough to see that it was reached, and no more is written.
ask > "$D/facts" <<SQL || stop "the copy failed. The lines above say why."
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT pg_export_snapshot() AS snap \gset
\setenv SNAP :snap
\! { pg_dump -Fc --no-owner --no-acl --lock-wait-timeout=60s --snapshot="\$SNAP" || : > "\$D/failed"; } | head -c "\$((LIMIT_BYTES + 1))" > "\$DUMP"
\o $D/counts.json
\i $SCRIPTS/counts.sql
\o
SELECT current_setting('server_version_num'), pg_database_size(current_database());
COMMIT;
SQL
[ $(($(size "$DUMP") + $(size "$D/counts.json"))) -le "$LIMIT_BYTES" ] || stop "the dump is over $((LIMIT_BYTES / 1048576)) MiB, the most one bundle may hold."
[ ! -e "$D/failed" ] || stop "pg_dump failed. The lines above say why."
pg_restore --list "$DUMP" > "$D/list" || stop "the dump cannot be read back."
TABLES=$(grep -c ' TABLE DATA ' "$D/list" || true)
[ "$TABLES" -gt 0 ] || stop "the database $PGDATABASE has no tables."
cat > "$D/manifest.json" <<JSON || stop "cannot write to the work volume."
{"format": "tockmox-bundle v1", "kind": "$KIND", "created": "$(date -u +%Y%m%dT%H%M%SZ)",
 "contents": {"database": "$PGDATABASE", "serverVersion": $(cut -d'|' -f1 "$D/facts"), "databaseBytes": $(cut -d'|' -f2 "$D/facts"), "tables": $TABLES},
 "files": {"$KIND.dump": {"sha256": "$(sum "$DUMP")", "bytes": $(size "$DUMP")},
           "counts.json": {"sha256": "$(sum "$D/counts.json")", "bytes": $(size "$D/counts.json")}}}
JSON
tar --format=ustar --owner=0 --group=0 -cf "$WORK/in/$KIND.tar" -C "$D" "$KIND.dump" counts.json manifest.json || stop "cannot write to the work volume."
rm -rf "$D"
echo "databases export: $KIND: copied the database $PGDATABASE, $TABLES tables."
