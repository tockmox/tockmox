#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE DATABASES EXPORT, END TO END WITH REAL POSTGRESQL AND WITHOUT A CLUSTER.
#
# Two throwaway PostgreSQL servers are the two sites. The scripts are taken out of the
# RENDERED ConfigMap and run as the rendered containers run them: over TLS, as the read-only
# role with the rights the rendered Cluster gives it, to a stand-in S3 store on 127.0.0.1.
# Then install/restore-databases.py puts each dump into the second server, through a stand-in
# kubectl that runs what it is told to exec.
#
#   tests/databases-export/run.sh      (needs helm, curl, openssl, age, python3 with PyYAML,
#                                       and the PostgreSQL server programs, 16 or later)
#
# NOT PROVEN HERE: a cluster, CloudNativePG keeping the role, the images, a real object store,
# the NetworkPolicies, the two applications starting on a restored database.
set -euo pipefail
cd "$(dirname "$0")/../.."
for t in helm curl openssl age age-keygen; do command -v "$t" >/dev/null 2>&1 || { echo "SKIPPED: $t is not on PATH" >&2; exit 2; }; done
python3 -c 'import yaml' 2>/dev/null || { echo "SKIPPED: python3 has no PyYAML (tools/requirements-gates.txt)" >&2; exit 2; }
PG_BIN=""
for d in "$(dirname "$(command -v initdb 2>/dev/null || echo /none/x)")" /usr/lib/postgresql/*/bin /opt/homebrew/opt/postgresql@*/bin; do
  if [ -x "$d/initdb" ] && [ -x "$d/pg_dump" ] && [ "$("$d/initdb" --version | sed 's/[^0-9]*\([0-9]*\).*/\1/')" -ge 16 ]; then PG_BIN=$d; fi
done
[ -n "$PG_BIN" ] || { echo "SKIPPED: no PostgreSQL server programs of version 16 or later (initdb, pg_dump)" >&2; exit 2; }
export PG_BIN
exec python3 -B tests/databases-export/test_databases.py "$@"
