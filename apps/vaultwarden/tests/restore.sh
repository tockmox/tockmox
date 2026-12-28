#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# into: README.md's rehearsal. find: does the marker's entry decrypt in the copy, with its attachment?
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
case "${1:-}" in
  into)
    [ $# -eq 2 ] || bad_call "restore.sh into NAMESPACE"
    rc=0
    bash "$APP_DIR/rehearse-restore.sh" start "$KUBE_CONTEXT" "$2" >&2 || rc=$?
    # So that the shared clean-up finds it.
    k -n "$PLATFORM" label networkpolicy "allow-s3-from-$2" "tockmox.io/app-test=$APPTEST_RUN" --overwrite >&2 || rc=1
    [ "$rc" -eq 0 ] || k -n argocd delete applications.argoproj.io "$2" --ignore-not-found >&2
    exit "$rc"
    ;;
  find)
    [ $# -eq 3 ] || bad_call "restore.sh find NAMESPACE MARKER"
    [ "$2" != "$APPTEST_NAMESPACE" ] || bad_call "that is the live app"
    # Signs in to the copy with the master password and decrypts the entry and its attachment.
    python3 "$APP_DIR/tests/vault.py" restored "$2" "$3"
    ;;
  *) bad_call "restore.sh into NAMESPACE | find NAMESPACE MARKER" ;;
esac
