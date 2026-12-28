#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Does not apply. SearXNG keeps no data, so there is no backup to restore. See backup.sh.
set -euo pipefail
case "${1:-}" in
  into | find) echo "SearXNG stores nothing, so there is nothing to restore" >&2; exit 5 ;;
  *) echo "bad call: restore.sh into NAMESPACE | find NAMESPACE MARKER" >&2; exit 2 ;;
esac
