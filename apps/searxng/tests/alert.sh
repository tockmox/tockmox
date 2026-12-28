#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# name: the alert that says SearXNG is down. pods: the label selector of SearXNG's own pods.
set -euo pipefail
case "${1:-}" in
  name) echo "SearxngDown" ;;
  pods) echo "app.kubernetes.io/name=searxng" ;;
  *) echo "alert.sh name|pods" >&2; exit 2 ;;
esac
