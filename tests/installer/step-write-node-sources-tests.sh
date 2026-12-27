#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. install/step-write-node-sources.sh: the install page's step 1f as a command
# that can be run twice.

# shellcheck source=lib/step-env.sh disable=SC1091
. "$HERE/lib/step-env.sh"

TWO='[{"name":"node-a","cidr":"10.42.0.0/24","ip":"192.0.2.11"},{"name":"node-b","cidr":"10.42.1.0/24","ip":"192.0.2.12"}]'
THREE='[{"name":"node-a","cidr":"10.42.0.0/24","ip":"192.0.2.11"},{"name":"node-b","cidr":"10.42.1.0/24","ip":"192.0.2.12"},{"name":"node-c","cidr":"10.42.2.0/24","ip":"192.0.2.13"}]'
NS_POLICY() { printf '%s' "$D/site/site/values/policy.yaml"; }
ns_case() {  # name world
  st_case "$1" "$2"; cp "$(NS_POLICY)" "$D/policy.before"
}
# The fixture's site is on its own Git server; most cases here are about the built-in one.
ns_forge() {  # built-in|external
  sed "s/^\( *siteForge:\).*/\1 $1/" "$D/site/site/values/global.yaml" > "$D/g" && cp "$D/g" "$D/site/site/values/global.yaml"
}
ns_run() { st_run write-node-sources --site "$D/site" "${ST_YES[@]}" --json; }
ns_unchanged() { assert_artifact "$1: policy.yaml is untouched" "cmp -s '$D/policy.before' '$(NS_POLICY)' && echo same" "same"; }
ns_yaml() {  # python expression over the parsed file, p
  python3 -I -c 'import sys,yaml; p=yaml.safe_load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$(NS_POLICY)" "$1"
}
ns_blocks() { grep -c '^platformNetpol:' "$(NS_POLICY)" || true; }

path_begin "N1" "write-node-sources: writes one /31 and one /32 per node"
ns_case fresh "{\"nodes\": $TWO}"
ns_run
st_is "first run" 0 ok
assert_artifact "gateway list" "ns_yaml 'p[\"platformNetpol\"][\"nodeOriginSources\"]'" "['10.42.0.0/31', '10.42.1.0/31']"
assert_artifact "node addresses" "ns_yaml 'p[\"platformNetpol\"][\"nodeAddresses\"]'" "['192.0.2.11/32', '192.0.2.12/32']"
assert_artifact "what was there before is still there, first" \
  "head -n \$(wc -l < '$D/policy.before') '$(NS_POLICY)' | cmp -s - '$D/policy.before' && echo same" "same"
assert_artifact "it equals the page's own command's list" \
  "PATH=\"$HERE/lib/step-shims:\$PATH\" FAKE='$D' bash '$INSTALLER' --print-netpol-node-sources --context lab-test | grep -Ev '^# (Generated|One)' | grep -cxFf - '$(NS_POLICY)'" "7"
assert_artifact "the site still passes the installer's lint" "bash '$INSTALLER' --lint '$D/site' >/dev/null && echo clean" "clean"
assert_artifact "no temporary file is left" "find '$D/site' -name '*.tmp*' | wc -l | tr -d ' '" "0"

path_begin "N2" "write-node-sources: run again, and after the cluster changed"
cp "$(NS_POLICY)" "$D/policy.before"
ns_run
st_is "second run" 0 skipped
ns_unchanged "second run"
printf '{"nodes": %s}\n' "$THREE" > "$D/world.json"
printf '  extraS3ClientNamespaces: [news]\n' >> "$(NS_POLICY)"
ns_run
st_is "after a node was added" 0 ok
assert_artifact "three entries" "ns_yaml 'len(p[\"platformNetpol\"][\"nodeOriginSources\"])'" "3"
assert_artifact "still one platformNetpol" "ns_blocks" "1"
assert_artifact "a setting added under the block is kept" "ns_yaml 'p[\"platformNetpol\"][\"extraS3ClientNamespaces\"]'" "['news']"

path_begin "N3" "write-node-sources: what a person wrote by hand"
ns_case byhand "{\"nodes\": $TWO}"
PATH="$HERE/lib/step-shims:$PATH" FAKE="$D" bash "$INSTALLER" --print-netpol-node-sources --context lab-test >> "$(NS_POLICY)"
cp "$(NS_POLICY)" "$D/policy.before"
ns_run
st_is "step 1f already done, same nodes" 0 skipped
ns_unchanged "already done"
printf '{"nodes": %s}\n' "$THREE" > "$D/world.json"
ns_run
st_is "step 1f done, nodes differ since" 1 refused
ns_unchanged "differs"
ns_case other-key "{}"
printf 'platformNetpol:\n  extraS3ClientNamespaces: [news]\n' >> "$(NS_POLICY)"; cp "$(NS_POLICY)" "$D/policy.before"
ns_run
st_is "a hand-written platformNetpol block" 1 refused
ns_unchanged "hand-written block"
assert_artifact "never a second block" "ns_blocks" "1"
ns_case inside "{}"
ns_run
sed 's/^# tockmox:end write-node-sources/  extraS3ClientNamespaces: [news]\n&/' "$(NS_POLICY)" > "$D/edited" && cp "$D/edited" "$(NS_POLICY)"; cp "$D/edited" "$D/policy.before"
ns_run
st_is "a setting added inside the block" 1 refused
ns_unchanged "edited inside"
ns_case half-marker "{}"
printf '# tockmox:begin write-node-sources\nplatformNetpol:\n' >> "$(NS_POLICY)"; cp "$(NS_POLICY)" "$D/policy.before"
ns_run
st_is "a marker without its end" 1 refused
ns_unchanged "half a block"

path_begin "N4" "write-node-sources: a site that is already running"
ns_case running '{"root": true, "forge": true}'
ns_forge built-in
ns_run
st_is "built-in forge, already applied" 1 refused
ns_unchanged "already applied"
ns_case published '{"forge": true}'
ns_forge built-in
ns_run
st_is "published, not applied yet" 0 ok
assert_artifact "says to publish again" "st_next | grep -c 'bootstrap-forge'" "1"
ns_case external '{"root": true}'
ns_forge external
ns_run
st_is "your own forge, already applied" 0 ok
assert_artifact "says to commit and push" "st_next | grep -c 'commit and push'" "1"
ns_case no-argo '{"no_argo": true}'
ns_run
st_is "a cluster with no Argo CD yet" 0 ok

path_begin "N5" "write-node-sources: refusals, dry run"
ns_case no-cidr '{"nodes": [{"name":"node-a","ip":"192.0.2.11"}]}'
ns_run
st_is "no per-node range" 1 refused
ns_unchanged "no range"
ns_case unreachable '{"unreachable": true}'
ns_run
st_is "cluster does not answer" 1 failed
ns_unchanged "unreachable"
ns_case unconfirmed '{}'
st_run write-node-sources --site "$D/site" --context lab-test --no-prompt --json
st_is "not confirmed" 1 refused
ns_unchanged "not confirmed"
ns_case dry '{}'
st_run write-node-sources --site "$D/site" --context lab-test --dry-run --json
st_is "dry run" 0 ok
ns_unchanged "dry run"
ns_case nosite '{}'
st_run write-node-sources --site "$D/nowhere" "${ST_YES[@]}" --json
st_is "not a site directory" 1 refused
