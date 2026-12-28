#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# ============================================================================
# Tockmox workstation preflight: one list of the tools the installer needs on
# the machine it runs on, reported in one run.
#
#   bash install/prereqs-report.sh
#
# READS ONLY. It looks each tool up on PATH and nothing else. It installs
# nothing, reads no kubeconfig and reaches no cluster, so it can run before a
# cluster exists. tockmox-install.sh does not call it yet.
#
# Exit 0 when every tool is found. Exit 1 when any is missing, after printing one
# `missing: <tool>` line for each, so a single run shows the whole list rather
# than one failure at a time.
# ============================================================================
set -euo pipefail

TOOLS=(git kubectl helm openssl kubeseal curl tar)

missing=0
for tool in "${TOOLS[@]}"; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "missing: $tool"
    missing=$((missing + 1))
  fi
done

if [ "$missing" -gt 0 ]; then
  exit 1
fi
echo "all workstation tools found: ${TOOLS[*]}"
