#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Does not apply. SearXNG keeps no data: its settings come from the chart and its cache can be lost.
# recipe.yaml says so under stores_no_data, and the app test checks that it is true.
set -euo pipefail
case "${1:-}" in
  take | holds) echo "SearXNG stores nothing, so there is nothing to back up" >&2; exit 5 ;;
  *) echo "bad call: backup.sh take | holds NAME MARKER" >&2; exit 2 ;;
esac
