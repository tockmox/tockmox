#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
case "${1:-}" in
  name) echo VaultwardenDown ;;
  pods) echo app.kubernetes.io/name=vaultwarden ;;
  *) echo "bad call: alert.sh name|pods" >&2; exit 2 ;;
esac
