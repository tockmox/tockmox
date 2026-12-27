#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# A stand-in for the install kit's entrypoint.
exec python3 "$(dirname "$0")/../fake.py" "$@"
