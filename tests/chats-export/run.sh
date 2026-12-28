#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE NIGHTLY BACKUP OF THE CHATS AND ITS WEEKLY CHECK, END TO END WITHOUT A CLUSTER.
#
# The scripts are taken out of the RENDERED ConfigMap and run as the rendered containers run
# them: a real SQLite database in WAL mode as the console's volume, a stand-in kubectl that
# runs what it is told to exec, and a stand-in S3 store on 127.0.0.1 that curl signs for.
# Then the bundle is opened, placed on a second, empty console, and restored by the
# console_db.py the bundle carries.
#
#   tests/chats-export/run.sh      (needs helm, curl, age, python3 with PyYAML)
#
# NOT PROVEN HERE: a cluster, the two images, a real object store, the NetworkPolicy.
set -euo pipefail
cd "$(dirname "$0")/../.."
for t in helm curl age age-keygen; do command -v "$t" >/dev/null 2>&1 || { echo "SKIPPED: $t is not on PATH" >&2; exit 2; }; done
python3 -c 'import yaml' 2>/dev/null || { echo "SKIPPED: python3 has no PyYAML (tools/requirements-gates.txt)" >&2; exit 2; }
exec python3 -B tests/chats-export/test_export.py "$@"
