#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# tockmox:route=argocd-helm
#
# PATH P17 ... "If you are the only admin" (docs/administration/site-forge.md) on the built-in forge: a site with one
# administrator lands a hand-pushed change through the console's Approve and apply, Argo CD applies it, and the forge's
# own approval of the author's own pull request is refused. THE CLUSTER STEPS ARE NOT WRITTEN IN THIS CHANGE. The path
# records BLOCKED with that reason, and expected-outcomes.txt declares it, so a full run reads it as declared and not as
# coverage. The no-cluster proof of the page's text and of that declaration is one-admin-route-test.sh.
#
# WHEN IT RUNS. Once its steps are written it runs after P09 on the built-in route, from P09's state directory, as P15
# does, and it gets P09's route group, so a plain run.sh reaches it. Until then it reports BLOCKED on every run.

set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null  # read at run time, from beside this file
. "${HERE}/../lib/assert.sh"

path_begin "P17-one-admin-route" \
  "after P09 on the built-in route: a site with one administrator lands a hand-pushed change through Approve and apply, Argo CD applies it, and the forge's own self-approval is refused (cluster steps not written yet: BLOCKED)"

_emit "BLOCKED:  the cluster steps of the one-administrator route are not written yet"
_emit "          The path is declared in expected-outcomes.txt, so a full run reads it as declared, not as coverage."
path_outcome BLOCKED "the one-administrator route's cluster steps are not written yet, so the path examined nothing"
exit 0
