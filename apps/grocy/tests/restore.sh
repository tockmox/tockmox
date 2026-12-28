#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# into: README.md's rehearsal. find: the marker's task in the restored database, and its upload beside it.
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
    plain "$3"
    k -n "$2" exec deployment/grocy -c grocy -- env DATA=/data MARKER="$3" php -r "$HAS"
    ;;
  *) bad_call "restore.sh into NAMESPACE | find NAMESPACE MARKER" ;;
esac
