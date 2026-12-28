#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# name: the alert that says Grocy is down. pods: the label selector of Grocy's own pods.
set -euo pipefail
case "${1:-}" in
  name) echo "GrocyDown" ;;
  pods) echo "app.kubernetes.io/name=grocy" ;;
  *) echo "alert.sh name|pods" >&2; exit 2 ;;
esac
