#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# name: the alert that says Actual is down. pods: the label selector of Actual's own pods.
set -euo pipefail
case "${1:-}" in
  name) echo "ActualDown" ;;
  pods) echo "app.kubernetes.io/name=actual" ;;
  *) echo "alert.sh name|pods" >&2; exit 2 ;;
esac
