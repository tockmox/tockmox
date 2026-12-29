#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# A stand-in for the installer in tests/installer/ui. It touches no cluster.
exec python3 "$(dirname "$0")/fake.py" "$@"
