#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. install/step-apply.sh: the install page's phase 3, apply the root Application
# and watch it arrive, as a command that can be run twice.

# shellcheck source=lib/step-env.sh disable=SC1091
. "$HERE/lib/step-env.sh"

# The names the generated site declares, read from the site so a new layer cannot slip past.
AP_NAMES="tockmox-root $(cat "$ST_SITE"/bootstrap/applications/*.yaml | awk '/^metadata:/ {m=1} m && $1=="name:" {print $2; m=0}' | tr '\n' ' ')"
ap_frame() {  # [name=Sync/Health ...]  every declared app Synced and Healthy, except those named
  python3 -I -c 'import json,sys
names=sys.argv[1].split(); over=dict(a.split("=",1) for a in sys.argv[2:])
over.setdefault("site-apps","OutOfSync/Missing")
print(json.dumps([[n]+over.get(n,"Synced/Healthy").split("/") for n in names if over.get(n)!="absent/"]))' "$AP_NAMES" "$@"
}
CLEAN="$(ap_frame)"
# A site ready to be applied: an address for the root, a sealed secret, and the node list.
ap_case() {  # name world
  st_case "$1" "$2"
  grep -rl PLACEHOLDER_SITE_REPO_URL "$D/site" | while IFS= read -r f; do
    sed "s|PLACEHOLDER_SITE_REPO_URL|https://git.example.test/site.git|g" "$f" > "$f.new" && mv "$f.new" "$f"; done
  : > "$D/site/secrets/example.sealed.yaml"
  printf 'platformNetpol:\n  nodeOriginSources:\n    - 10.42.0.0/31\n' >> "$D/site/site/values/policy.yaml"
}
ap_run() {  # until wait-seconds [more args]
  local until="$1" wait="$2"; shift 2
  TOCKMOX_STEP_POLL_SECONDS=1 TOCKMOX_STEP_STABLE_SECONDS="${AP_STABLE:-2}" \
    st_run apply --site "$D/site" --until "$until" --wait-seconds "$wait" "${ST_YES[@]}" --json "$@"
}
ap_applies() { st_calls '"create", "--save-config", "-f"'; }
ap_last_message() { python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["message"])' "$D/stdout"; }

path_begin "P1" "apply: applies the root once and waits for the platform part"
ap_case platform "{\"frames\": [$(ap_frame tockmox-platform=OutOfSync/Progressing), $(ap_frame tockmox-devops=Synced/Degraded)]}"
ap_run platform 60
st_is "until platform" 0 ok
assert_artifact "applied once" "ap_applies" "1"
assert_artifact "the file applied is the site's root" "grep '\"create\"' '$D/calls' | grep -c '$D/site/bootstrap/root.yaml'" "1"
assert_artifact "another part still not ready does not hold it" "st_calls '\"applications\"'" "2"
ap_case platform-later-waves "{\"frames\": [$(ap_frame tockmox-platform=OutOfSync/Healthy tockmox-devops=Synced/Degraded), $(ap_frame tockmox-devops=Synced/Degraded)]}"
ap_run platform 60
st_is "platform Healthy before its last parts exist, then Synced" 0 ok
assert_artifact "Healthy alone did not count" "st_calls '\"applications\"'" "2"
ap_case platform-not-synced "{\"frames\": [$(ap_frame tockmox-platform=OutOfSync/Healthy)]}"
ap_run platform 0
st_is "platform Healthy and never Synced" 75 waiting
assert_artifact "names the platform" "ap_last_message | grep -c 'Waiting on: tockmox-platform'" "1"
assert_artifact "progress is reported" "grep -c '\"step\":\"wait\",\"state\":\"running\"' '$D/stdout' | sed 's/^[1-9][0-9]*$/some/'" "some"
ap_case no-secrets-yet "{\"frames\": [$(ap_frame site-secrets=Unknown/Healthy)]}"
ap_run platform 0
st_is "platform up, sealed secrets not landed" 75 waiting
assert_artifact "points at the repository" "st_next | grep -c 'cannot read your site repository'" "1"

path_begin "P2" "apply --until ready: clean has to last"
ap_case ready "{\"frames\": [$CLEAN, $(ap_frame tockmox-ai=Synced/Progressing), $CLEAN]}"
ap_run ready 60
st_is "ready" 0 ok
# Clean, dirty, clean and at least one more: 4 looks. A dirty look that did not count would end it at 3.
# Not 5: the wait is in whole seconds, so on a slow machine it is over one look earlier.
assert_artifact "a clean look followed by a dirty one did not count" "test \$(st_calls '\"applications\"') -ge 4 && echo waited" "waited"
assert_artifact "the wait starts at a clean look, and again after the dirty one" "grep -c 'checking that it stays so' '$D/stdout' || true" "2"
assert_artifact "the user's own apps are left out" "grep -c 'site-apps' '$D/stdout' || true" "0"
ap_case short-wait "{\"frames\": [$CLEAN]}"
ap_run ready 0
st_is "a clean cluster finishes the bar even with no wait left" 0 ok
ap_case stuck "{\"frames\": [$(ap_frame tockmox-ai=Synced/Degraded tockmox-devops=OutOfSync/Healthy)]}"
ap_run ready 0
st_is "not ready in time" 75 waiting
assert_artifact "names what is not ready" "ap_last_message | grep -cE 'tockmox-ai.*tockmox-devops|tockmox-devops.*tockmox-ai'" "1"
ap_case missing "{\"frames\": [$(ap_frame tockmox-identity=absent/)]}"
ap_run ready 0
st_is "a part that has not appeared yet is not ready" 75 waiting
ap_case only-root '{"frames": [[["tockmox-root","Synced","Healthy"]]]}'
ap_run ready 0
st_is "only the root is not ready" 75 waiting
# Applications of your own in the same namespace are not Tockmox's to wait for.
ap_case own-apps "{\"frames\": [$(python3 -I -c 'import json,sys; print(json.dumps(json.loads(sys.argv[1])+[["my-app","Synced","Progressing"],["my-other","OutOfSync","Missing"]]))' "$CLEAN")]}"
ap_run ready 0
st_is "an unhealthy application of your own does not hold ready" 0 ok
assert_artifact "they are named once, in one line" \
  "grep -c 'not part of Tockmox, not waited for: my-app, my-other\"' '$D/stdout'" "1"
assert_artifact "and are not counted" "grep -cE 'my-app.*ready|of 13 ' '$D/stdout' || true" "0"
ap_case own-and-ours "{\"frames\": [$(python3 -I -c 'import json,sys; print(json.dumps(json.loads(sys.argv[1])+[["my-app","Synced","Healthy"]]))' "$(ap_frame tockmox-ai=Synced/Degraded)")]}"
ap_run ready 0
st_is "one of Tockmox's own still holds it" 75 waiting
assert_artifact "and only Tockmox's own is waited for" "ap_last_message | grep -c 'tockmox-ai'; ap_last_message | grep -c 'my-app' || true" $'1\n0'

path_begin "P3" "apply: run again, and after a stop"
ap_case again "{\"root_source\": \"https://git.example.test/site.git\", \"frames\": [$CLEAN]}"
rm "$D/site/secrets/example.sealed.yaml"
ap_run ready 0
st_is "already applied" 0 ok
assert_artifact "nothing is applied again" "ap_applies" "0"
assert_artifact "and it says so" "grep -c '\"step\":\"apply\",\"state\":\"skipped\"' '$D/stdout'" "1"
ap_case blip "{\"frames\": [null, $CLEAN]}"
ap_run platform 60
st_is "one failed look is not the end" 0 ok
ap_case gone '{"frames": [null]}'
ap_run platform 0
st_is "a cluster that never answers after the apply" 1 failed

path_begin "P4" "apply: states it refuses, before anything is applied"
ap_refuses() {  # what, words the refusal must say
  ap_run platform 0
  st_is "$1" 1 refused
  assert_artifact "$1: for that reason" "ap_last_message | grep -c -- '$2'" "1"
  assert_artifact "$1: nothing is applied" "ap_applies" "0"
}
ap_case other-root '{"root_source": "https://git.example.test/OTHER.git"}'; ap_refuses "another root Application is there" "OTHER"
ap_case no-argo '{"no_argo": true}'; ap_refuses "no Argo CD" "Argo CD is not installed"
ap_case no-sealed '{}'; rm "$D/site/secrets/example.sealed.yaml"; ap_refuses "no sealed secrets" "no sealed secrets"
ap_case no-nodes '{}'; grep -Ev 'nodeOriginSources|10.42.0.0/31|^platformNetpol' "$D/site/site/values/policy.yaml" > "$D/p"; cp "$D/p" "$D/site/site/values/policy.yaml"; ap_refuses "no node list" "node address list"
assert_artifact "names the command that writes it" "st_next | grep -c 'write-node-sources'" "1"
ap_case netpol-off '{}'; printf 'apps:\n  platform_netpol:\n    enabled: false\n' > "$D/site/site/values/policy.yaml"; ap_run platform 0
assert_artifact "with that rule turned off, no list is asked for" "ap_applies" "1"
st_case placeholder '{}'; : > "$D/site/secrets/example.sealed.yaml"; ap_refuses "the repository placeholder is still there" "placeholder"
ap_case built-in-unpublished '{}'; sed 's/^\( *siteForge:\).*/\1 built-in/' "$D/site/site/values/global.yaml" > "$D/g"; cp "$D/g" "$D/site/site/values/global.yaml"; ap_refuses "built-in forge not set up" "built-in Git server"
assert_artifact "names bootstrap-forge" "st_next | grep -c 'bootstrap-forge'" "1"
ap_case noroot-file '{}'; rm "$D/site/bootstrap/root.yaml"; ap_refuses "no root.yaml" "root.yaml"
ap_case unconfirmed '{}'
st_run apply --site "$D/site" --context lab-test --no-prompt --wait-seconds 0 --json
st_is "not confirmed" 1 refused
assert_artifact "not confirmed: nothing is applied" "ap_applies" "0"
# kubectl create, not apply: a root that appears while the person is typing is never changed.
ap_case appeared '{"root_appears": true}'
ap_run platform 0
st_is "a root that appeared after the check" 1 refused
assert_artifact "for that reason" "ap_last_message | grep -c 'appeared'" "1"
assert_artifact "never kubectl apply" "st_calls '\"apply\"'" "0"
ap_case other-ns '{}'
ap_run platform 0 --argocd-namespace gitops
st_is "a namespace that is not the one root.yaml writes to" 1 refused
assert_artifact "nothing is created" "ap_applies" "0"
assert_artifact "for that reason" "ap_last_message | grep -c 'root.yaml puts it in argocd'" "1"
ap_case apply-fails '{"apply_fails": true}'
ap_run platform 0
st_is "the apply is rejected" 1 failed
ap_case dry '{}'
ap_run platform 0 --dry-run
st_is "dry run" 0 ok
assert_artifact "dry run applies nothing" "ap_applies" "0"
ap_case bad-until '{}'
ap_run sometime 0
st_is "an unknown --until" 1 refused
