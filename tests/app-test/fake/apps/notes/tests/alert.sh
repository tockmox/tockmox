#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

case "${1:-}" in
  name) echo NotesDown ;;
  pods) echo app=notes ;;
  *) exit 2 ;;
esac
