#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# into: README.md's rehearsal. find: the marker's budget in the restored copy's own database.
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
    mkdir -p "$APPTEST_TMP/restored"
    k -n "$2" exec deployment/actual -c actual -- node -e \
      'process.stdout.write(require("fs").readFileSync("/data/server-files/account.sqlite"))' > "$APPTEST_TMP/restored/account.sqlite" \
      || { echo "the restored database cannot be read" >&2; exit 4; }
    MARKER="$3" python3 -c "$HAS" "$APPTEST_TMP/restored"
    ;;
  *) bad_call "restore.sh into NAMESPACE | find NAMESPACE MARKER" ;;
esac
