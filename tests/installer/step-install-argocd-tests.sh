#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. The install-argocd step against the fake cluster and the fake helm: what is
# installed, what is left alone, and what is refused.

# shellcheck source=lib/step-env.sh disable=SC1091
. "$HERE/lib/step-env.sh"

AI_IMG="quay.io/argoproj/argocd"
ai_run() { st_run install-argocd "${ST_YES[@]}" --json "$@"; }
ai_case() { st_case "$@"; }
ai_helm() { grep -c '^\["helm".*"upgrade"' "$D/calls" || true; }
ai_last_upgrade() { grep '^\["helm".*"upgrade"' "$D/calls" | tail -n 1; }
ai_msg() { python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["message"])' "$D/stdout"; }
ai_refuses() {  # what, words
  ai_run
  st_is "$1" 1 refused
  assert_artifact "$1: for that reason" "ai_msg | grep -c -- '$2'" "1"
  assert_artifact "$1: helm installs nothing" "ai_helm" "0"
}

path_begin "A1" "install-argocd: a fresh cluster"
ai_case fresh
ai_run
st_is "fresh cluster" 0 ok
assert_artifact "one upgrade --install" "ai_helm" "1"
assert_artifact "from the public chart repository, the newest" \
  "ai_last_upgrade | grep -c '\"--install\", \"argocd\", \"argo-cd\", \"--repo\", \"https://argoproj.github.io/argo-helm\"'" "1"
assert_artifact "no version is pinned" "ai_last_upgrade | grep -c -- '\"--version\"' || true" "0"
assert_artifact "into the named cluster" "ai_last_upgrade | grep -c '\"--kube-context\", \"lab-test\"'" "1"
# The six settings are the guide's, read from the guide so the two cannot drift.
AI_GUIDE="$(grep -oE -- '--set [a-zA-Z.]+metrics[a-zA-Z.]*=(true|false)' "$REPO_ROOT/docs/deployment/fresh-install.md" | awk '{print $2}' | sort -u)"
assert_artifact "the guide has six settings" "grep -c . <<<\"\$AI_GUIDE\"" "6"
assert_artifact "the command passes exactly those" \
  "ai_last_upgrade | python3 -I -c 'import json,sys; a=json.loads(sys.stdin.read()); print(\"\\n\".join(sorted(a[i+1] for i,x in enumerate(a) if x==\"--set\")))'" "$AI_GUIDE"
assert_artifact "waits for the server" "st_calls 'condition=available'" "1"
ai_case version; ai_run --chart-version 9.9.9
assert_artifact "--chart-version pins it" "ai_last_upgrade | grep -c '\"--version\", \"9.9.9\"'" "1"
ai_case offline; : > "$D/argo-cd.tgz"; ai_run --chart "$D/argo-cd.tgz"
st_is "a chart file" 0 ok
assert_artifact "installs the file and names no repository" \
  "ai_last_upgrade | grep -c 'argo-cd.tgz' ; ai_last_upgrade | grep -c -- '\"--repo\"' || true" $'1\n0'

path_begin "A2" "install-argocd: one that is there is left alone or refused"
ai_case there "{\"release\": \"deployed\", \"servers\": [[\"argocd\", \"$AI_IMG:v3.1.0\", 1]]}"
ai_run
st_is "a working 3.x" 0 skipped
assert_artifact "a working 3.x: left alone" "ai_helm" "0"
ai_case byhand "{\"servers\": [[\"argocd\", \"$AI_IMG:v2.6.0@sha256:0123\", 2]]}"
ai_run
st_is "a working 2.6 with no release" 0 skipped
ai_case old "{\"servers\": [[\"argocd\", \"$AI_IMG:v2.5.9\", 1]]}"; ai_refuses "older than 2.6" "older than 2.6"
ai_case nover "{\"servers\": [[\"argocd\", \"$AI_IMG:latest\", 1]]}"; ai_refuses "a version that cannot be read" "cannot tell which version"
ai_case elsewhere "{\"servers\": [[\"gitops\", \"$AI_IMG:v3.1.0\", 1]]}"; ai_refuses "Argo CD in another namespace" "namespace gitops"

path_begin "A3" "install-argocd: half done"
ai_case failed "{\"release\": \"failed\", \"revision\": 1}"; ai_run
st_is "a failed release is retried" 0 ok
assert_artifact "a failed release: upgraded" "ai_helm" "1"
# A release that failed an UPGRADE may be someone's working Argo CD: never upgraded over.
ai_case failed-upgrade "{\"release\": \"failed\", \"revision\": 4, \"servers\": [[\"argocd\", \"$AI_IMG:v2.13.1\", 2]]}"
ai_refuses "a failed upgrade of a working Argo CD" "last helm change failed"
ai_case failed-upgrade-down "{\"release\": \"failed\", \"revision\": 4}"
ai_refuses "a failed upgrade with no server" "last helm change failed"
ai_case failed-running "{\"release\": \"failed\", \"revision\": 1, \"servers\": [[\"argocd\", \"$AI_IMG:v3.1.0\", 1]]}"
ai_refuses "a failed first install whose server runs" "last helm change failed"
ai_case pending "{\"release\": \"pending-install\"}"; ai_refuses "a release stuck pending" "pending-install"
ai_case slow "{\"release\": \"deployed\", \"wait_fails\": true, \"servers\": [[\"argocd\", \"$AI_IMG:v3.1.0\", \"\"]]}"
ai_run --wait-seconds 1
st_is "deployed, server not up yet" 75 waiting
assert_artifact "it only waits" "ai_helm" "0"
ai_case broken "{\"servers\": [[\"argocd\", \"$AI_IMG:v3.1.0\", \"\"]]}"; ai_refuses "a broken server nothing here installed" "not working"
ai_case noserver "{\"release\": \"deployed\"}"; ai_refuses "a release with no server" "no Argo CD server"
ai_case foreign "{\"crd_owner\": \"other|tools\"}"; ai_refuses "another install's leftovers" "left from"
ai_case unowned "{\"crd_owner\": \"|\"}"; ai_refuses "leftovers nobody owns" "left from"
ai_case ours "{\"crd_owner\": \"argocd|argocd\"}"; ai_run
st_is "our own definitions left after an uninstall" 0 ok

path_begin "A4" "install-argocd: nothing before the confirmation"
ai_case unconfirmed
st_run install-argocd --context lab-test --no-prompt --json
st_is "not confirmed" 1 refused
assert_artifact "not confirmed: helm installs nothing" "ai_helm" "0"
ai_case dry; ai_run --dry-run
st_is "--dry-run" 0 ok
assert_artifact "--dry-run installs nothing" "ai_helm" "0"
ai_case helmfails '{"helm_fails": true}'; ai_run
st_is "helm fails" 1 failed
ai_case statusfails '{"status_fails": true}'; ai_run
st_is "the release cannot be read" 1 failed
assert_artifact "the release cannot be read: nothing installed" "ai_helm" "0"
ai_case down '{"unreachable": true}'; ai_run
st_is "no answer" 1 failed
assert_artifact "no answer: nothing installed" "ai_helm" "0"
ai_case nochart; st_run install-argocd "${ST_YES[@]}" --json --chart "$D/none.tgz"
st_is "a chart file that is not there" 1 refused
