#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# into: README.md's rehearsal. find: the marker's recipe in the restored database, and its photo on the restored volume.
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
    sql="$(photo_of "$3")"
    cnpg_has "$2" "$DB" tandoor "$sql" || exit 1
    k -n "$2" exec deployment/tandoor -c tandoor -- test -s "/opt/recipes/mediafiles/$(_sql "$2" "$DB" tandoor "$sql" | head -n 1)" || exit 1
    ;;
  *) bad_call "restore.sh into NAMESPACE | find NAMESPACE MARKER" ;;
esac
