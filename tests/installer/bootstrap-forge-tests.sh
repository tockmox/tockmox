#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Groups F1-F56: install/bootstrap-forge.sh.
#
# HERMETIC, and deliberately narrow: every case here is a REFUSAL, and the
# assertion that matters in each is that the refusal came before any write to a
# cluster (no `create`, `apply`, `label` or `helm` in the shim's call log). The
# shims are bootstrap-secrets' (lib/shims/), which answer the read-only calls the
# forge script makes before it writes anything and fail loudly on anything else.
#
# WHAT THIS IS NOT. Nothing here installs a forge, talks to its API or pushes a
# site. That path was run for real on 2026-10-31 against a lab k3s cluster in throwaway
# namespaces (install, repository, users, teams, tokens, push,
# the rule on main read back, ArgoCD's credential cloning main from inside the
# cluster, the kit opened with its passphrase and refused with a wrong one, and a
# second run adopting everything). A shim that answered the forge API would prove
# only that the shim agrees with the script.

FS="$WORK/forge"; mkdir -p "$FS"
FORGE_URL="http://tockmox-forge-http.tockmox-forge.svc.cluster.local:3000/tockmox/site.git"

fs_case() {  # name [built-in|external]  ->  $D with a site and inputs
  D="$FS/$1"; rm -rf "$D"; mkdir -p "$D/state" "$D/tmp" "$D/inputs" "$D/out" "$D/kits"
  cp -R "$SITE_C/tockmox-site" "$D/site"
  if [ "${2:-built-in}" = built-in ]; then
    # What site.forge: built-in writes: the in-cluster address where the placeholder was.
    grep -rl PLACEHOLDER_SITE_REPO_URL "$D/site" | while IFS= read -r f; do
      sed "s|PLACEHOLDER_SITE_REPO_URL|$FORGE_URL|g" "$f" > "$f.tmp" && mv "$f.tmp" "$f"
    done
  fi
  : > "$D/state/calls.log"
  printf 'KITPASSMARKER-1\n' > "$D/inputs/pass"
  # Shaped like bootstrap-secrets' export (age output), which bootstrap-forge now checks
  # for; the payload is not a real key, and nothing here decrypts it.
  printf 'age-encryption.org/v1\nnot a real backup\n' > "$D/inputs/seal.enc"
}
FS_STATUS=0
fs_run() {
  set +e
  ( cd "$D" && env PATH="$SHIMS:$PATH" FAKE_STATE="$D/state" REAL_OPENSSL="$REAL_OPENSSL" \
      TMPDIR="$D/tmp" NO_COLOR=1 bash "$INSTALLER" bootstrap-forge "$@" ) >"$D/out/stdout" 2>"$D/out/stderr"
  FS_STATUS=$?
  set -e
}
fs_err() { cat "$D/out/stderr"; }
fs_writes() { grep -cE '^(kubectl .*(create|apply|label|delete|exec|port-forward)|helm )' "$D/state/calls.log" || true; }
FS_OK=(--yes-context lab-test --yes-server https://192.0.2.10:6443 --no-prompt)

# F1. A site generated for an external forge is refused: ArgoCD would read a
# placeholder, and this script would build a repository nothing points at.
fs_case f1 external
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}"
assert_artifact "F1 an external-forge site is refused, naming the placeholder" \
  "echo $FS_STATUS; fs_err | grep -c 'generated for an external forge'" "$(printf '1\n1')"
assert_artifact "F1 ... and nothing was written to the cluster" "fs_writes" "0"

# F2. No kit, no run: the kit is what makes a rebuild possible.
fs_case f2
fs_run --site "$D/site" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}"
assert_artifact "F2 --kit-out is required" "echo $FS_STATUS; fs_err | grep -c -- '--kit-out FILE is required'" "$(printf '1\n1')"

# F3. A kit inside the site repository would be pushed to the forge it exists to rebuild.
fs_case f3
fs_run --site "$D/site" --kit-out "$D/site/kit.enc" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}"
assert_artifact "F3 a kit inside the site repository is refused" "echo $FS_STATUS; fs_err | grep -c 'inside the site repository'" "$(printf '1\n1')"

# F4. No way to encrypt, no kit: there is no plaintext path.
fs_case f4
fs_run --site "$D/site" --kit-out "$D/kits/k" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}"
assert_artifact "F4 no age recipient and no passphrase file is refused" "echo $FS_STATUS; fs_err | grep -c 'no way to encrypt the recovery kit'" "$(printf '1\n1')"

# F5. The sealing-key backup is required unless its absence is stated.
fs_case f5
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" "${FS_OK[@]}"
assert_artifact "F5 a missing --sealing-key-backup is refused" "echo $FS_STATUS; fs_err | grep -c -- '--sealing-key-backup FILE is required'" "$(printf '1\n1')"

# F6. An existing kit is never overwritten: it may be the only copy.
fs_case f6; printf 'older kit\n' > "$D/kits/k"
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}"
assert_artifact "F6 an existing kit file is refused and left as it was" \
  "echo $FS_STATUS; fs_err | grep -c 'already exists'; cat '$D/kits/k'" "$(printf '1\n1\nolder kit')"

# F6b. A sealing-key backup that is not bootstrap-secrets' encrypted export would make a
# kit no rebuild can open the key from. The usual one is the plain YAML that
# fresh-install.md 7 has the reader write: refused before anything, and no kit written.
fs_case f6b
printf 'apiVersion: v1\nitems:\n- apiVersion: v1\n  data:\n    tls.key: AAAA\n' > "$D/inputs/seal-yaml"
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal-yaml" "${FS_OK[@]}"
assert_artifact "F6b a plain YAML key export is refused as --sealing-key-backup, naming the fix" \
  "echo $FS_STATUS; fs_err | grep -c 'is not bootstrap-secrets. encrypted key export'; fs_err | grep -c 'bootstrap-secrets --mode reuse'" "$(printf '1\n1\n1')"
assert_artifact "F6b ... no kit was written and nothing was written to the cluster" \
  "test -e '$D/kits/k' && echo kit || echo none; fs_writes" "$(printf 'none\n0')"
for magic in 'age-encryption.org/v1' '-----BEGIN AGE ENCRYPTED FILE-----' 'Salted__'; do
  fs_case f6b-ok; printf '%s\nx\n' "$magic" > "$D/inputs/seal-ok"
  fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal-ok" --dry-run "${FS_OK[@]}"
  assert_artifact "F6b an encrypted export ($magic) passes the check" \
    "fs_err | grep -c 'is not bootstrap-secrets. encrypted key export' || true" "0"
done

# F6c. The first bytes of openssl's output are random after its marker. The tr of macOS stops on them
# ("Illegal byte sequence") unless it is told that the input is bytes. This stand-in does the same.
mac_tr() {  # -> $D/bin/tr, and a passphrase-sealed export in $D/inputs/seal-bytes
  mkdir -p "$D/bin"
  { printf '#!%s\n' "$(command -v python3)"; cat <<'PY'
import os, subprocess, sys
data = sys.stdin.buffer.read()
if os.environ.get("LC_ALL") != "C":
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        sys.exit("tr: Illegal byte sequence")
path = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep) if p != os.path.dirname(os.path.abspath(__file__)))
sys.exit(subprocess.run(["tr"] + sys.argv[1:], input=data, env=dict(os.environ, PATH=path)).returncode)
PY
  } > "$D/bin/tr"; chmod +x "$D/bin/tr"
  printf 'Salted__\377\234\000\201\376\303\050\200rest of the sealed export, which nothing here opens\n' > "$D/inputs/seal-bytes"
}
fs_case f6c; mac_tr
PATH="$D/bin:$PATH" fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal-bytes" --dry-run "${FS_OK[@]}"
assert_artifact "F6c a passphrase-sealed export passes the check with the tr of macOS" \
  "echo $FS_STATUS; fs_err | grep -cE 'Illegal byte|encrypted key export' || true" "$(printf '0\n0')"

# F7. An empty --context is what an unset shell variable produces; never fall back.
fs_case f7
fs_run --site "$D/site" --context "" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}"
assert_artifact "F7 an empty --context is refused" "echo $FS_STATUS; fs_err | grep -c -- '--context was given empty'" "$(printf '1\n1')"

# F8. A confirmation that does not match is not a confirmation.
fs_case f8
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" \
  --yes-context some-other-cluster --yes-server https://192.0.2.10:6443 --no-prompt
assert_artifact "F8 a mismatched --yes-context is refused" "echo $FS_STATUS; fs_err | grep -c 'does not match the context in use'" "$(printf '1\n1')"
assert_artifact "F8 ... before any write to the cluster" "fs_writes" "0"

# F9. --no-prompt without the two confirmations refuses rather than guessing.
fs_case f9
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" --no-prompt
assert_artifact "F9 --no-prompt without --yes-context is refused" "echo $FS_STATUS; fs_err | grep -c 'cannot be confirmed'" "$(printf '1\n1')"

# F10. A dry run plans and touches nothing, and writes no kit.
fs_case f10
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" --dry-run "${FS_OK[@]}"
assert_artifact "F10 a dry run exits clean with a plan" "echo $FS_STATUS; grep -c 'Plan (dry run, nothing changed)' '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F10 ... writes nothing to the cluster and no kit" "fs_writes; [ -e '$D/kits/k' ] && echo kit || echo no-kit" "$(printf '0\nno-kit')"

# F11. The generator, site.forge: built-in: every Application names the forge,
# nothing carries the placeholder, and the observability layer gets the off-site
# copy's alerts. The external route gets none of that.
FG="$FS/gen-built-in"; mkdir -p "$FG"
sed 's|^  name: ci-interactive|  name: ci-interactive\n  forge: built-in|' "$PARITY_CFG" > "$FG/tockmox.yaml"
run_config "$FG" --config tockmox.yaml --no-cluster
cp "$WORK/cfg-out.txt" "$FG/cfg-out.txt"
assert_artifact "F11 site.forge: built-in generates cleanly" "echo $CONFIG_STATUS" "0"
assert_artifact "F11 ... with no placeholder left anywhere" \
  "{ grep -rl PLACEHOLDER_SITE_REPO_URL '$FG/tockmox-site' || true; } | wc -l | tr -d ' '" "0"
assert_artifact "F11 ... root.yaml names the forge's in-cluster address" \
  "grep -c '$FORGE_URL' '$FG/tockmox-site/bootstrap/root.yaml'" "1"
assert_artifact "F11 ... and the observability layer turns on the off-site copy's alerts" \
  "python3 -c 'import yaml,sys; print(yaml.safe_load(open(sys.argv[1]))[\"siteForge\"][\"enabled\"])' '$FG/tockmox-site/site/values/observability.yaml'" "True"
assert_artifact "F11 the external route carries no siteForge key" \
  "grep -c '^siteForge:' '$SITE_C/tockmox-site/site/values/observability.yaml' || true" "0"
assert_artifact "F11 ... the identity layer turns on the forge's sign-in" \
  "python3 -c 'import yaml,sys; print(yaml.safe_load(open(sys.argv[1]))[\"sso\"][\"apps\"][\"forge\"][\"enabled\"])' '$FG/tockmox-site/site/values/identity.yaml'" "True"
assert_artifact "F11 ... and its next steps end with connecting it" \
  "grep -c 'bootstrap-forge --site .* --connect-sign-in' '$FG/cfg-out.txt'" "1"
assert_artifact "F11 the external route does not turn the forge's sign-in on" \
  "grep -c 'forge:' '$SITE_C/tockmox-site/site/values/identity.yaml' || true" "0"

# F12-F16. The off-site copy's flags are refused before any cluster write.
os_run() { fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}" "$@"; }
fs_case f12; printf 'GKexample\nsecretexample\n' > "$D/inputs/s3"; printf 'bot\ntoken\n' > "$D/inputs/git"
os_run --offsite-s3-endpoint https://s3.example.com --offsite-s3-bucket site-copy --offsite-s3-credentials "$D/inputs/s3" \
  --offsite-git https://git.example.com/me/site.git --offsite-git-credentials "$D/inputs/git"
assert_artifact "F12 two off-site destinations at once are refused" \
  "echo $FS_STATUS; fs_err | grep -c 'not both'" "$(printf '1\n1')"
assert_artifact "F12 ... before any write to the cluster" "fs_writes" "0"

fs_case f13; printf 'GKexample\nsecretexample\n' > "$D/site/s3-creds"
os_run --offsite-s3-endpoint https://s3.example.com --offsite-s3-bucket site-copy --offsite-s3-credentials "$D/site/s3-creds"
assert_artifact "F13 a credentials file inside the site repository is refused (it would be pushed)" \
  "echo $FS_STATUS; fs_err | grep -c 'inside the site repository'" "$(printf '1\n1')"

fs_case f14; printf 'GKexample\n' > "$D/inputs/s3"
os_run --offsite-s3-endpoint https://s3.example.com --offsite-s3-bucket site-copy --offsite-s3-credentials "$D/inputs/s3"
assert_artifact "F14 a one-line credentials file is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'must have two lines'" "$(printf '1\n1')"

fs_case f15; printf 'bot\ntoken\n' > "$D/inputs/git"
os_run --offsite-git 'https://bot:token@git.example.com/me/site.git' --offsite-git-credentials "$D/inputs/git"
assert_artifact "F15 a git URL carrying credentials is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'no credentials in it'" "$(printf '1\n1')"

fs_case f16; printf 'GKexample\nsecretexample\n' > "$D/inputs/s3"
os_run --offsite-s3-endpoint https://s3.example.com/path --offsite-s3-bucket site-copy --offsite-s3-credentials "$D/inputs/s3"
assert_artifact "F16 an endpoint with a path is refused (the bucket is its own flag)" \
  "echo $FS_STATUS; fs_err | grep -c 'with no path'" "$(printf '1\n1')"

# F17. A dry run with a destination plans the copy and writes nothing.
fs_case f17; printf 'GKexample\nsecretexample\n' > "$D/inputs/s3"
os_run --offsite-s3-endpoint https://s3.example.com --offsite-s3-bucket site-copy --offsite-s3-prefix lab/site \
  --offsite-s3-credentials "$D/inputs/s3" --dry-run
assert_artifact "F17 a dry run names the off-site copy it would make" \
  "echo $FS_STATUS; grep -c 'off-site copy (bucket) to https://s3.example.com/site-copy/lab/site' '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F17 ... and writes nothing to the cluster" "fs_writes" "0"
assert_artifact "F17 ... and says the nightly forge dump goes to the same place" \
  "grep -c 'nightly forge dump of pull requests, reviews and comments to the same place' '$D/out/stdout'" "1"

# F18-F23. Sign-in through Authentik. Everything it needs comes from the
# site, so a contradiction or a missing domain is refused before the cluster is touched.
fs_case f18
fs_run --site "$D/site" --connect-sign-in --no-sign-in "${FS_OK[@]}"
assert_artifact "F18 --connect-sign-in with --no-sign-in is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'contradict each other'" "$(printf '1\n1')"
assert_artifact "F18 ... before any write to the cluster" "fs_writes" "0"

fs_case f19; rm -f "$D/site/bootstrap/applications/tockmox-identity.yaml"
fs_run --site "$D/site" --connect-sign-in "${FS_OK[@]}"
assert_artifact "F19 --connect-sign-in on a site without the identity layer is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'no Authentik to connect the forge to'" "$(printf '1\n1')"

fs_case f20
sed 's/^  internalDomain: .*/  internalDomain: ""/' "$D/site/site/values/global.yaml" > "$D/g" && mv "$D/g" "$D/site/site/values/global.yaml"
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}"
assert_artifact "F20 sign-in with no internalDomain is refused, naming the key" \
  "echo $FS_STATUS; fs_err | grep -c 'global.internalDomain is empty'" "$(printf '1\n1')"
assert_artifact "F20 ... before any write to the cluster" "fs_writes" "0"

fs_case f21
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" --forge-host 'forge;rm' "${FS_OK[@]}"
assert_artifact "F21 a forge host that is not a host name is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'is not a host name'" "$(printf '1\n1')"
fs_case f21b
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" --admin-group 'admins"}' "${FS_OK[@]}"
assert_artifact "F21 an admin group that could break the forge's group map is refused" \
  "echo $FS_STATUS; fs_err | grep -c -- '--admin-group must be'" "$(printf '1\n1')"

# F22. A dry run names the browser address, Authentik and the mapping, and writes nothing.
fs_case f22
DOM="$(sed -n 's/^  internalDomain: *//p' "$D/site/site/values/global.yaml" | tr -d '"')"
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" --dry-run "${FS_OK[@]}"
assert_artifact "F22 a dry run derives forge.<internalDomain> and maps the admin group to approvers" \
  "echo $FS_STATUS; grep -c \"sign-in .*forge.$DOM/ through Authentik at auth.$DOM; tockmox-admins -> team approvers\" '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F22 ... warns that this site's identity values do not turn the forge on" \
  "grep -c 'does not turn on sso.apps.forge' '$D/out/stderr' '$D/out/stdout' | awk -F: '{s+=\$2} END {print s}'" "1"
assert_artifact "F22 ... and writes nothing to the cluster" "fs_writes" "0"
fs_case f22b
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" --no-sign-in --dry-run "${FS_OK[@]}"
assert_artifact "F22 --no-sign-in plans a forge that answers only in the cluster" \
  "echo $FS_STATUS; grep -c 'sign-in     none (--no-sign-in)' '$D/out/stdout'" "$(printf '0\n1')"

# F23. --connect-sign-in needs neither the kit nor its encryption: a dry run plans it.
fs_case f23
fs_run --site "$D/site" --connect-sign-in --dry-run "${FS_OK[@]}"
assert_artifact "F23 --connect-sign-in plans without a kit" \
  "echo $FS_STATUS; grep -c \"add or update the forge's sign-in source 'authentik'\" '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F23 ... and writes nothing to the cluster" "fs_writes" "0"

# F24. --no-sign-in on a site whose identity values turn the forge's application on:
# its blueprint would read a client secret nobody wrote, and Authentik would apply none
# of its blueprints. Refused, naming the key, before the cluster is touched.
fs_case f24
printf 'sso:\n  apps:\n    forge:\n      enabled: true\n' >> "$D/site/site/values/identity.yaml"
fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" --no-sign-in "${FS_OK[@]}"
assert_artifact "F24 --no-sign-in with sso.apps.forge on is refused, naming the key" \
  "echo $FS_STATUS; fs_err | grep -c 'Set sso.apps.forge.enabled: false'" "$(printf '1\n1')"
assert_artifact "F24 ... before any write to the cluster" "fs_writes" "0"

# F25-F30. The Tockmox charts repository, for a site with no route to GitHub:
# --charts-repo and --charts-tag are checked before the cluster is touched. A real
# (tiny) git repository is built with the real git, so the tag and the file at the
# tag are read the way the installer reads them.
# run.sh stubs git to always fail (offline determinism); these cases need the real one,
# so the stub's directory is taken off PATH for the calls below and only for them.
REAL_PATH="${PATH//$STUB:/}"
mk_charts() {  # DIR [with-chart|without-chart|with-deps]  -> repo at DIR, tag v9.9.9 on its one commit
  local d="$1"; mkdir -p "$d/charts/tockmox-platform"
  if [ "${2:-with-chart}" = with-chart ]; then
    printf 'apiVersion: v2\nname: tockmox-platform\nversion: 9.9.9\n' > "$d/charts/tockmox-platform/Chart.yaml"
  elif [ "$2" = with-deps ]; then
    # One upstream dependency, locked, and ignored the way the real tree ignores it; its archive is vendored
    # (not committed) beside the checkout, as tools/helm-deps.sh leaves it.
    printf 'charts/*/charts/\n*.tgz\n' > "$d/.gitignore"
    printf 'apiVersion: v2\nname: tockmox-platform\nversion: 9.9.9\ndependencies:\n  - name: upstream\n    version: 1.2.3\n    repository: "https://charts.example.invalid"\n' \
      > "$d/charts/tockmox-platform/Chart.yaml"
    printf 'dependencies:\n- name: upstream\n  repository: https://charts.example.invalid\n  version: 1.2.3\ndigest: sha256:0\n' \
      > "$d/charts/tockmox-platform/Chart.lock"
    mkdir -p "$d/charts/tockmox-platform/charts"; printf 'archive' > "$d/charts/tockmox-platform/charts/upstream-1.2.3.tgz"
  else
    printf 'nothing here\n' > "$d/README"
  fi
  ( cd "$d" && export PATH="$REAL_PATH" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null && git init -q -b main . \
      && git add -A && git -c user.name=t -c user.email=t@example.com commit -q -m seed && git tag v9.9.9 )
}
ch_run() { PATH="$REAL_PATH" fs_run --site "$D/site" --kit-out "$D/kits/k" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" "${FS_OK[@]}" "$@"; }

fs_case f25; mk_charts "$D/charts-src"
ch_run --charts-repo "$D/charts-src"
assert_artifact "F25 --charts-repo without --charts-tag is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'go together'" "$(printf '1\n1')"
assert_artifact "F25 ... before any write to the cluster" "fs_writes" "0"

fs_case f26; mk_charts "$D/charts-src"
ch_run --charts-repo "$D/charts-src" --charts-tag v0.0.0
assert_artifact "F26 a tag that is not in the checkout is refused, naming it" \
  "echo $FS_STATUS; fs_err | grep -c \"no tag 'v0.0.0'\"" "$(printf '1\n1')"
assert_artifact "F26 ... before any write to the cluster" "fs_writes" "0"

fs_case f27; mk_charts "$D/charts-src" without-chart
ch_run --charts-repo "$D/charts-src" --charts-tag v9.9.9
assert_artifact "F27 a checkout that is not the Tockmox charts repository is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'not the Tockmox charts repository'" "$(printf '1\n1')"
assert_artifact "F27 ... before any write to the cluster" "fs_writes" "0"

fs_case f28; mkdir -p "$D/not-git"
ch_run --charts-repo "$D/not-git" --charts-tag v9.9.9
assert_artifact "F28 a directory that is not a git checkout is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'is not a git checkout'" "$(printf '1\n1')"

fs_case f29; mk_charts "$D/charts-src"
ch_run --charts-repo "$D/charts-src" --charts-tag 'v9 9'
assert_artifact "F29 a tag that is not a tag name is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'is not a tag name'" "$(printf '1\n1')"

fs_case f30; mk_charts "$D/charts-src" with-deps
ch_run --charts-repo "$D/charts-src" --charts-tag v9.9.9 --dry-run
assert_artifact "F30 a dry run with a good checkout exits clean and names the charts repository, the tag and the vendored tag" \
  "echo $FS_STATUS; grep -c 'create tockmox/charts (read by' '$D/out/stdout'; grep -c 'push tag v9.9.9 and main' '$D/out/stdout'; grep -c 'as v9.9.9-vendored (v9.9.9 plus 1 vendored subchart archives) and push it' '$D/out/stdout'" "$(printf '0\n1\n1\n1')"
assert_artifact "F30 ... and writes nothing to the cluster" "fs_writes" "0"
assert_artifact "F30 ... and no ref in the checkout" \
  "PATH='$REAL_PATH' git -C '$D/charts-src' tag --list 'v9.9.9-vendored' | wc -l | tr -d ' '" "0"

# F50-F52. The subchart archives reach the forge in a commit of their own, TAG-vendored, the tag
# tockmox.revision names: .gitignore keeps them out of the release commit, and a disconnected Argo CD that reads a
# commit without them fetches every subchart from its chart repository (the 2026-11-21 air-gap lane). Each case is a
# refusal before any write; install/charts-vendored-tag.sh's own cases are tests/executed-docs/charts-vendored-test.sh.
fs_case f50; mk_charts "$D/charts-src" with-deps; rm -f "$D/charts-src/charts/tockmox-platform/charts/upstream-1.2.3.tgz"
ch_run --charts-repo "$D/charts-src" --charts-tag v9.9.9
assert_artifact "F50 a missing subchart archive is refused, naming it and tools/helm-deps.sh" \
  "echo $FS_STATUS; fs_err | grep -c 'charts/tockmox-platform/charts/upstream-1.2.3.tgz'; fs_err | grep -c 'tools/helm-deps.sh'" "$(printf '1\n1\n1')"
assert_artifact "F50 ... before any write to the cluster" "fs_writes" "0"

fs_case f51; mk_charts "$D/charts-src" with-deps
# The in-cluster address, its DNS suffix in two parts as site-repo-server.sh writes it, so the public-text
# scrubber does not read the standard in-cluster name as a site host.
CH_DNS="cluster"; CH_DNS="${CH_DNS}.local"
CH_URL_IN="http://tockmox-forge-http.tockmox-forge.svc.${CH_DNS}:3000/tockmox/charts.git"
for f in "$D/site/bootstrap/applications/"*.yaml; do
  awk -v url="$CH_URL_IN" '/- repoURL:/ && !done { sub(/repoURL:.*/, "repoURL: " url); done=1; first=1; print; next }
    first && /targetRevision:/ { sub(/targetRevision:.*/, "targetRevision: v9.9.9"); first=0 } { print }' "$f" > "$f.tmp" && mv "$f.tmp" "$f"
done
ch_run --charts-repo "$D/charts-src" --charts-tag v9.9.9
assert_artifact "F51 a site that reads the charts at the release tag, which carries no archives, is refused, naming the vendored tag" \
  "echo $FS_STATUS; fs_err | grep -c 'Set tockmox.revision: v9.9.9-vendored'" "$(printf '1\n1')"
assert_artifact "F51 ... before any write to the cluster" "fs_writes" "0"

fs_case f52; mk_charts "$D/charts-src" with-deps; PATH="$REAL_PATH" git -C "$D/charts-src" tag v9.9.9-vendored v9.9.9
ch_run --charts-repo "$D/charts-src" --charts-tag v9.9.9-vendored
assert_artifact "F52 a vendored tag given as --charts-tag is refused, naming the release tag" \
  "echo $FS_STATUS; fs_err | grep -c \"Name the release tag it is made from ('v9.9.9')\"" "$(printf '1\n1')"
ch_run --charts-repo "$D/charts-src" --charts-tag v9.9.9
assert_artifact "F52 a v9.9.9-vendored in the checkout whose tree lacks the archives is refused, naming the archive" \
  "echo $FS_STATUS; fs_err | grep -c 'v9.9.9-vendored lacks charts/tockmox-platform/charts/upstream-1.2.3.tgz'" "$(printf '1\n1')"
assert_artifact "F52 ... before any write to the cluster" "fs_writes" "0"

# F31-F35. --offsite-git-ca: a git remote on a private CA (and a private address).
# Refusals before any write, and the dry run's plan naming the trust and the one host
# allowed. What the forge's chart and the copy jobs are then handed is read in F48-F49; that Forgejo and git
# honour it is proven on the lab, not here (see the header).
printf -- '-----BEGIN CERTIFICATE-----\nMIIBfake\n-----END CERTIFICATE-----\n' > "$FS/ca.pem"
fs_case f31; printf 'bot\ntoken\n' > "$D/inputs/git"
os_run --offsite-git https://git.example.internal/lab/site.git --offsite-git-credentials "$D/inputs/git" --offsite-git-ca "$D/inputs/no-such-ca.pem"
assert_artifact "F31 an unreadable --offsite-git-ca is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'cannot read --offsite-git-ca'" "$(printf '1\n1')"
assert_artifact "F31 ... before any write to the cluster" "fs_writes" "0"

fs_case f32; printf 'bot\ntoken\n' > "$D/inputs/git"; printf 'not a certificate\n' > "$D/inputs/ca.txt"
os_run --offsite-git https://git.example.internal/lab/site.git --offsite-git-credentials "$D/inputs/git" --offsite-git-ca "$D/inputs/ca.txt"
assert_artifact "F32 a CA file with no PEM certificate is refused" \
  "echo $FS_STATUS; fs_err | grep -c 'holds no PEM certificate'" "$(printf '1\n1')"
assert_artifact "F32 ... before any write to the cluster" "fs_writes" "0"

fs_case f33
os_run --offsite-git-ca "$FS/ca.pem"
assert_artifact "F33 a CA with no git remote is refused (it names the missing URL)" \
  "echo $FS_STATUS; fs_err | grep -c 'must be an https URL'" "$(printf '1\n1')"

fs_case f34; printf 'GKexample\nsecretexample\n' > "$D/inputs/s3"
os_run --offsite-s3-endpoint https://s3.example.com --offsite-s3-bucket site-copy --offsite-s3-credentials "$D/inputs/s3" --offsite-git-ca "$FS/ca.pem"
assert_artifact "F34 --offsite-git-ca beside a bucket is refused as two destinations" \
  "echo $FS_STATUS; fs_err | grep -c 'not both'" "$(printf '1\n1')"

fs_case f35; printf 'bot\ntoken\n' > "$D/inputs/git"
os_run --offsite-git https://git.example.internal:8443/lab/site.git --offsite-git-credentials "$D/inputs/git" --offsite-git-ca "$FS/ca.pem" --dry-run
assert_artifact "F35 a dry run plans the trust and allows the remote's host alone, without its port" \
  "echo $FS_STATUS; grep -c 'for git.example.internal in the forge.s push mirror and the copy job; the forge allows git.example.internal alone' '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F35 ... and writes nothing to the cluster" "fs_writes" "0"

# F36-F47. The approvers watcher, run for real. Everything above is a refusal; these cases run the whole
# installer against a stand-in cluster (lib/shims-run/kubectl and helm, lib/fake-kubectl.py) and a stand-in
# forge (lib/forge-stub.py with ADMIN=1), and read back WHAT WAS MADE: the forge user and its one token with
# its scopes, the two Secrets, the ConfigMap, the Deployment, the two NetworkPolicies and the site values.
# The stand-in forge enforces a token the way the forge does (scope for the route, and the user must be able
# to see the thing), so "the token can read the team and nothing else" is exercised, not asserted.
#
# WHAT THIS DOES NOT PROVE: that a real Forgejo 15 answers a read:organization token the way the stand-in
# does, that Authentik lets the service account list its group, that the NetworkPolicies are enforced by a
# real CNI, or that the PodMonitor is scraped. Those are lab items (docs/administration/site-forge.md).
RUN_SHIMS="$HERE/lib/shims-run"
FKUBE="$HERE/lib/fake-kubectl.py"
WATCHER="tockmox-approver-watch"
WNAME="tockmox-forge-approver-watch"     # the Deployment, and the Secrets' name in both namespaces
fk_case() {  # name [with-identity]  ->  $D, a built-in-forge site whose values turn the forge on, an empty cluster
  fs_case "$1"
  [ "${2:-with-identity}" = with-identity ] && printf 'sso:\n  apps:\n    forge:\n      enabled: true\n' >> "$D/site/site/values/identity.yaml"
  printf '\nsiteForge:\n  enabled: true\n' >> "$D/site/site/values/observability.yaml"
  mkdir -p "$D/state/objs/_ns"; : > "$D/state/objs/_ns/argocd"
}
fk_run() {
  set +e
  ( cd "$D" && env PATH="$RUN_SHIMS:$REAL_PATH" FAKE_STATE="$D/state" TMPDIR="$D/tmp" NO_COLOR=1 \
      GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null bash "$INSTALLER" bootstrap-forge \
      --site "$D/site" --kit-out "$D/kits/k$FK_N" --passphrase-file "$D/inputs/pass" --sealing-key-backup "$D/inputs/seal.enc" \
      "${FS_OK[@]}" "$@" ) >"$D/out/stdout" 2>"$D/out/stderr"
  FS_STATUS=$?
  set -e
  FK_N=$((FK_N + 1))
}
FK_N=1
fk_get()  { FAKE_STATE="$D/state" python3 "$FKUBE" @get "$@"; }                    # NS KIND NAME PATH
fk_obj()  { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$D/state/objs/$1/$2/$3.json" "$4"; }
fk_forge() { python3 -c 'import json,sys; st=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$D/state/forge/forge.json" "$1"; }
fk_git() { PATH="$REAL_PATH" git --git-dir "$D/state/forge/tockmox/site.git" "$@"; }   # the run.sh git stub always fails
fk_cluster() { { find "$D/state/objs" -type f ! -path '*/_ns/*' 2>/dev/null || true; } | wc -l | tr -d ' '; }
fk_watch_sum() {  # one checksum over everything the watcher is made of, to compare two runs
  { for f in "tockmox-forge/Secret/$WNAME" "tockmox-authentik/Secret/$WNAME" "tockmox-forge/ConfigMap/$WNAME-script" \
             "tockmox-forge/Deployment/$WNAME" "tockmox-forge/NetworkPolicy/$WNAME" "tockmox-authentik/NetworkPolicy/$WNAME" \
             "tockmox-forge/ServiceAccount/$WNAME"; do
      cat "$D/state/objs/$f.json"; echo
    done
    fk_forge "st['tokens']['$WATCHER']"
    cat "$D/site/site/values/observability.yaml" "$D/site/site/values/identity.yaml"
  } | cksum
}
FKNS=tockmox-forge; FKID=tockmox-authentik

# F36. A dry run plans the watcher, with its user, its one token's scopes and both Secrets, and touches nothing:
# no cluster object, no change to the site's values.
fk_case f36
fk_run --dry-run
assert_artifact "F36 a dry run names the watcher's user, token scopes, Secrets and Deployment" \
  "echo $FS_STATUS; grep -c \"the approvers watcher: forge user $WATCHER (team Owners only, one token: read:organization, read:repository)\" '$D/out/stdout'; grep -c 'Secret tockmox-forge-approver-watch in tockmox-forge and tockmox-forge-approver-watch in tockmox-authentik, Deployment tockmox-forge-approver-watch' '$D/out/stdout'" "$(printf '0\n1\n1')"
assert_artifact "F36 ... writes nothing to the cluster, makes no object and leaves the site's values alone" \
  "fs_writes; fk_cluster; cat '$D/site/site/values/observability.yaml' '$D/site/site/values/identity.yaml' | grep -c approverWatch || true" "$(printf '0\n0\n0')"
fk_case f36b without-identity
fk_run --dry-run --no-sign-in
assert_artifact "F36 with --no-sign-in the plan says there is no watcher, and why" \
  "echo $FS_STATUS; grep -c 'no approvers watcher (--no-sign-in' '$D/out/stdout'; grep -c 'the approvers watcher:' '$D/out/stdout' || true" "$(printf '0\n1\n0')"

# F37. The run itself.
fk_case f37
fk_run
assert_artifact "F37 the run finishes" "echo $FS_STATUS; grep -c 'Done' '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F37 the watcher's forge user exists and is not a forge admin" \
  "fk_forge \"'$WATCHER' in st['users'] and not st['users']['$WATCHER']['is_admin']\"" "True"
assert_artifact "F37 it has exactly ONE token, scoped read:organization and read:repository and nothing else" \
  "fk_forge \"[sorted(v['scopes']) for v in st['tokens']['$WATCHER'].values()]\"" "[['read:organization', 'read:repository']]"
assert_artifact "F37 it is in Owners only (ruled 2026-11-11): not approvers, not readers, not the change team" \
  "fk_forge \"sorted(t['name'] for t in st['teams'].values() if '$WATCHER' in t['members'])\"" "['Owners']"
assert_artifact "F37 Owners holds the admin and the watcher, and nobody else" \
  "fk_forge \"[sorted(t['members']) for t in st['teams'].values() if t['name'] == 'Owners']\"" "[['tockmox-admin', '$WATCHER']]"
assert_artifact "F37 the readers team may read issues, where a repair puts the old changes, and no other team is given them" \
  "fk_forge \"sorted((t['name'], 'repo.issues' in (t.get('units') or [])) for t in st['teams'].values() if t['name'] != 'Owners')\"" "[('approvers', False), ('changes', False), ('readers', True)]"
assert_artifact "F37 the forge Secret holds the token the forge issued, and an Authentik token of 48 characters" \
  "t=\$(fk_get $FKNS Secret $WNAME data/forge-token); a=\$(fk_get $FKNS Secret $WNAME data/authentik-token); [ \"\$t\" = \"\$(fk_forge \"list(st['tokens']['$WATCHER'].values())[0]['sha1']\")\" ] && echo token-matches; echo \${#a}" "$(printf 'token-matches\n48')"
assert_artifact "F37 the identity Secret holds the SAME Authentik token under the name the blueprint reads" \
  "[ \"\$(fk_get $FKID Secret $WNAME data/FORGE_APPROVER_WATCH_TOKEN)\" = \"\$(fk_get $FKNS Secret $WNAME data/authentik-token)\" ] && echo same" "same"
assert_artifact "F37 the ConfigMap carries install/forge-approver-watch.py exactly" \
  "fk_get $FKNS ConfigMap $WNAME-script data/forge-approver-watch.py | cmp - '$REPO_ROOT/install/forge-approver-watch.py' && echo identical" "identical"
assert_artifact "F37 the Deployment runs it in the move job's pinned image, non-root, with a read-only root filesystem and limits" \
  "fk_obj $FKNS Deployment $WNAME \"[d['spec']['template']['spec']['containers'][0]['image'], d['spec']['template']['spec']['securityContext']['runAsNonRoot'], d['spec']['template']['spec']['containers'][0]['securityContext']['readOnlyRootFilesystem'], d['spec']['template']['spec']['containers'][0]['securityContext']['allowPrivilegeEscalation'], sorted(d['spec']['template']['spec']['containers'][0]['resources']['limits']), sorted(d['spec']['template']['spec']['containers'][0]['resources']['requests'])]\"" \
  "['alpine/k8s:1.37.4@sha256:cab28545efcaa712d0493994d01040683f625ee4db65aa43c37d8e666a65a887', True, True, False, ['cpu', 'memory'], ['cpu', 'memory']]"
assert_artifact "F37 ... mounts the script and the one Secret, with no Kubernetes token and no credential in its environment" \
  "fk_obj $FKNS Deployment $WNAME \"[sorted(v['name'] for v in d['spec']['template']['spec']['volumes']), d['spec']['template']['spec']['automountServiceAccountToken']]\"; grep -c \"\$(fk_get $FKNS Secret $WNAME data/forge-token)\" '$D/state/objs/$FKNS/Deployment/$WNAME.json' || true" \
  "$(printf "[['credentials', 'script', 'tmp'], False]\n0")"
assert_artifact "F37 the ServiceAccount has no Role or binding" \
  "find '$D/state/objs' -path '*Role*' -name '$WNAME*' | wc -l | tr -d ' '" "0"
assert_artifact "F37 its NetworkPolicy is a default-deny pair: Prometheus in, only the forge, Authentik and DNS out" \
  "fk_obj $FKNS NetworkPolicy $WNAME \"[d['spec']['policyTypes'], [p['port'] for r in d['spec']['ingress'] for p in r['ports']], sorted(p['port'] for r in d['spec']['egress'] for p in r['ports']), [r['from'][0]['namespaceSelector']['matchLabels']['kubernetes.io/metadata.name'] for r in d['spec']['ingress']]]\"" \
  "[['Ingress', 'Egress'], [9470], [53, 53, 3000, 9000], ['tockmox-monitoring']]"
assert_artifact "F37 Authentik admits that one pod to its server on 9000, and nobody else new" \
  "fk_obj $FKID NetworkPolicy $WNAME \"[d['spec']['policyTypes'], d['spec']['ingress'][0]['from'][0]['namespaceSelector']['matchLabels']['kubernetes.io/metadata.name'], d['spec']['ingress'][0]['from'][0]['podSelector']['matchLabels'], len(d['spec']['ingress']), d['spec']['ingress'][0]['ports'][0]['port']]\"" \
  "[['Ingress'], 'tockmox-forge', {'app.kubernetes.io/name': 'tockmox-forge-approver-watch'}, 1, 9000]"
assert_artifact "F37 the site's values turn on both switches" \
  "python3 -c 'import yaml,sys; print(yaml.safe_load(open(sys.argv[1]))[\"siteForge\"][\"approverWatch\"], yaml.safe_load(open(sys.argv[2]))[\"sso\"][\"apps\"][\"forge\"][\"approverWatch\"])' '$D/site/site/values/observability.yaml' '$D/site/site/values/identity.yaml'" "True True"
assert_artifact "F37 ... and the forge's main, which ArgoCD reads, carries them" \
  "fk_git show main:site/values/observability.yaml | grep -c 'approverWatch: true'; fk_git show main:site/values/identity.yaml | grep -c 'approverWatch: true'" "$(printf '1\n1')"
assert_artifact "F37 the Deployment's pod carries the label, and names the metrics port, that the observability chart's PodMonitor selects" \
  "fk_obj $FKNS Deployment $WNAME \"sorted(d['spec']['template']['metadata']['labels'].items()), d['spec']['template']['spec']['containers'][0]['ports'][0]['name']\"" \
  "([('app.kubernetes.io/name', 'tockmox-forge-approver-watch')], 'metrics')"
# Read from the template, not rendered: a render needs the chart's subcharts, which a checkout (and the kit)
# does not carry. The charts job renders the template with the all-on values.
assert_artifact "F37 ... and the chart's PodMonitor selects that label (the release's default), on that port, in the forge's default namespace" \
  "grep -c -F -e 'default \"tockmox-forge\" -}}' -e 'printf \"%s-approver-watch\" \$release' -e '- port: metrics' '$REPO_ROOT/charts/tockmox-observability/templates/site-forge-monitor.yaml'" \
  "4"

# F38. A re-run on the finished install changes nothing the watcher is made of, keeps its token and mints none.
fk_watch_sum > "$D/sum1"
# a readers team as an earlier version made it: without the right to read issues
python3 -c 'import json,sys; p=sys.argv[1]; st=json.load(open(p)); [t.update(units=["repo.code","repo.pulls"]) for t in st["teams"].values() if t["name"]=="readers"]; json.dump(st,open(p,"w"))' "$D/state/forge/forge.json"
fk_run
fk_watch_sum > "$D/sum2"
assert_artifact "F38 a re-run lets a readers team made by an earlier version read issues, and stays read-only" \
  "fk_forge \"[(t['permission'], t['units']) for t in st['teams'].values() if t['name'] == 'readers']\"" "[('read', ['repo.code', 'repo.pulls', 'repo.issues'])]"
assert_artifact "F38 a re-run succeeds and says the watcher's token still works" \
  "echo $FS_STATUS; grep -c \"the approvers watcher's forge token still works; kept\" '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F38 ... and changes nothing: the Secrets, ConfigMap, Deployment, policies, token and the site's values are byte-identical" \
  "cmp '$D/sum1' '$D/sum2' && echo unchanged" "unchanged"
assert_artifact "F38 ... the watcher still has exactly one token" \
  "fk_forge \"len(st['tokens']['$WATCHER'])\"" "1"

# F39. A token the forge no longer accepts is replaced, and the old one is gone: still exactly one.
OLD="$(fk_forge "list(st['tokens']['$WATCHER'].values())[0]['sha1']")"
python3 - "$D/state/forge/forge.json" "$WATCHER" <<'PY'
import json, sys
p, u = sys.argv[1], sys.argv[2]
st = json.load(open(p))
for rec in st["tokens"][u].values():
    rec["sha1"] = "revoked." + rec["sha1"]          # what the Secret holds is now a token the forge does not know
json.dump(st, open(p, "w"))
PY
fk_run
assert_artifact "F39 a token the forge rejects is replaced by a new one in the Secret, and only one token remains" \
  "echo $FS_STATUS; [ \"\$(fk_get $FKNS Secret $WNAME data/forge-token)\" = \"\$(fk_forge \"list(st['tokens']['$WATCHER'].values())[0]['sha1']\")\" ] && echo secret-follows; fk_forge \"len(st['tokens']['$WATCHER'])\"; grep -c 'forge token still works' '$D/out/stdout' || true" \
  "$(printf '0\nsecret-follows\n1\n0')"
[ -n "$OLD" ]

# F40. The Authentik token is kept from either namespace: lose the forge-side Secret and the run puts the
# identity layer's value back, so Authentik and the watcher never disagree.
AK="$(fk_get $FKID Secret $WNAME data/FORGE_APPROVER_WATCH_TOKEN)"
rm -f "$D/state/objs/$FKNS/Secret/$WNAME.json"
fk_run
assert_artifact "F40 with the watcher's own Secret lost, the identity layer's Authentik token is kept and restored" \
  "echo $FS_STATUS; [ \"\$(fk_get $FKNS Secret $WNAME data/authentik-token)\" = '$AK' ] && echo restored; [ \"\$(fk_get $FKID Secret $WNAME data/FORGE_APPROVER_WATCH_TOKEN)\" = '$AK' ] && echo unchanged" \
  "$(printf '0\nrestored\nunchanged')"

# F44. The watcher's own token, against the stand-in forge's enforced rules (lib/forge-stub.py admin_token, the
# way Forgejo 15 answers a user who is not a site admin): it reads who is in approvers through the watcher's own
# forge read, it is refused on a team write, and the team search would not have found the team. Then the
# watcher's account is put back in readers only, the 2026-11-10 shape: the same read must fail, which is the
# defect the first lab run found and this stand-in used to hide.
python3 - "$D/state/forge/forge.json" <<'PY'
import json, sys
p = sys.argv[1]; st = json.load(open(p))
st["users"]["alice"] = {"is_admin": False}
for t in st["teams"].values():
    if t["name"] == "approvers" and "alice" not in t["members"]:
        t["members"].append("alice")
json.dump(st, open(p, "w"))
PY
rm -f "$D/state/aw.port"
ADMIN=1 python3 "$HERE/lib/forge-stub.py" "$D/state/forge" "$D/state/aw.port" & AWS_PID=$!
for _ in $(seq 1 50); do [ -s "$D/state/aw.port" ] && break; sleep 0.1; done
AWS_URL="http://127.0.0.1:$(cat "$D/state/aw.port")"
WTOK="$(fk_get $FKNS Secret $WNAME data/forge-token)"
APPROVERS_ID="$(fk_forge "[t['id'] for t in st['teams'].values() if t['name'] == 'approvers'][0]")"
aw_read() {  # the watcher's own forge read, with its own token: the members, or the ReadError
  python3 -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("aw", sys.argv[1]); aw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aw)
try:
    members, _ = aw.forge_state(sys.argv[2], sys.argv[3], "tockmox", "approvers", "site")
    print(sorted(members))
except aw.ReadError as e:
    print("ReadError:", e)
' "$REPO_ROOT/install/forge-approver-watch.py" "$AWS_URL" "$WTOK"
}
tok_curl() {  # METHOD PATH: what the forge answers the watcher's token (the token goes in on stdin, never argv)
  printf 'header = "Authorization: token %s"\n' "$WTOK" | curl -sS -o "$D/tok.body" -w '%{http_code}' -K - -X "$1" "$AWS_URL/api/v1$2"
}
assert_artifact "F44 the watcher's own read, with its own token, sees who is in approvers" "aw_read" "['alice']"
assert_artifact "F44 its token is refused on a team write (adding and removing a member)" \
  "tok_curl PUT /teams/$APPROVERS_ID/members/$WATCHER; echo; tok_curl DELETE /teams/$APPROVERS_ID/members/alice; echo; fk_forge \"[sorted(t['members']) for t in st['teams'].values() if t['name'] == 'approvers']\"" \
  "$(printf "403\n403\n[['alice']]")"
assert_artifact "F44 ... and the team search, which the forge limits to the caller's own teams, does not find approvers" \
  "tok_curl GET '/orgs/tockmox/teams/search?q=approvers'; echo; python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))[\"data\"]))' '$D/tok.body'" \
  "$(printf '200\n0')"
python3 - "$D/state/forge/forge.json" "$WATCHER" <<'PY'
import json, sys
p, u = sys.argv[1], sys.argv[2]; st = json.load(open(p))
for t in st["teams"].values():
    if t["name"] == "Owners" and u in t["members"]:
        t["members"].remove(u)
    if t["name"] == "readers" and u not in t["members"]:
        t["members"].append(u)
json.dump(st, open(p, "w"))
PY
assert_artifact "F44 with the account in readers only (the first design), the same read fails, so nobody is judged" \
  "aw_read | grep -c \"^ReadError: GET .*/api/v1/teams/$APPROVERS_ID/members?.*: HTTP 403\$\"" "1"
kill "$AWS_PID" 2>/dev/null || true
wait "$AWS_PID" 2>/dev/null || true

# F41. Without sign-in there is no admin group to compare with: no user, no token, no Deployment, no policy,
# and the observability switch stays off, so the alerts that read the watcher do not fire for want of one.
fk_case f41 without-identity
fk_run --no-sign-in
assert_artifact "F41 --no-sign-in installs no watcher" \
  "echo $FS_STATUS; fk_forge \"'$WATCHER' in st['users'] or '$WATCHER' in st['tokens']\"; ls '$D/state/objs/$FKNS/Deployment' 2>/dev/null | grep -c approver || true; grep -c approverWatch '$D/site/site/values/observability.yaml' || true" \
  "$(printf '0\nFalse\n0\n0')"

# F42. A value the operator already set is theirs: a false stays false. And with no siteForge block to
# attach to, the run says what to add by hand and does not invent one.
fk_case f42
python3 - "$D/site/site/values/observability.yaml" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read().replace("siteForge:\n  enabled: true\n", "siteForge:\n  enabled: true\n  approverWatch: false\n")
open(p, "w").write(s)
PY
fk_run
assert_artifact "F42 an approverWatch: false the operator wrote is left false" \
  "echo $FS_STATUS; grep -c 'approverWatch: false' '$D/site/site/values/observability.yaml'; grep -c 'approverWatch: true' '$D/site/site/values/observability.yaml' || true" "$(printf '0\n1\n0')"
fk_case f42b
python3 - "$D/site/site/values/observability.yaml" <<'PY'
import sys
p = sys.argv[1]
open(p, "w").write(open(p).read().replace("\nsiteForge:\n  enabled: true\n", "\n"))
PY
fk_run
assert_artifact "F42 with no siteForge block the run finishes, adds none, and says what to add by hand" \
  "echo $FS_STATUS; grep -c 'siteForge' '$D/site/site/values/observability.yaml' || true; grep -c 'has no siteForge block with enabled: true' '$D/out/stderr' '$D/out/stdout' | awk -F: '{s+=\$2} END {print s}'" "$(printf '0\n0\n1')"

# F43. The template refuses what would make a wrong Deployment.
assert_artifact "F43 the watcher template refuses a missing image, a bad namespace and a bad checksum" \
  "bash '$REPO_ROOT/install/forge-approver-watch-template.sh' --namespace tockmox-forge >/dev/null 2>&1; echo \$?; bash '$REPO_ROOT/install/forge-approver-watch-template.sh' --namespace 'Bad_NS' --image a/b:1 >/dev/null 2>&1; echo \$?; bash '$REPO_ROOT/install/forge-approver-watch-template.sh' --namespace x --image a/b:1 --script-sha 'a;b' >/dev/null 2>&1; echo \$?" \
  "$(printf '2\n2\n2')"

# F48-F49. The off-site git copy on a private CA, run for real on the stand-ins. F32-F35 are refusals and a
# dry run; these read WHAT WAS MADE: the values the forge's chart was handed, the ConfigMap, the two CronJobs
# and the push mirror the forge was asked for. They do NOT show that Forgejo honours the allow-list, that git
# reads the file, or that a copy arrives: nothing is pushed here. Those are lab items.
OSG_URL="https://git.example.internal:8443/lab/site.git"
fk_values() { python3 -c 'import yaml,sys; v=yaml.safe_load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$D/state/helm-values.yaml" "$1"; }
fk_cj() {  # NAME -> the trust a CronJob's one container carries: its GIT_SSL_CAINFO, the mount there, the ConfigMap behind it
  fk_obj "$FKNS" CronJob "$1" "(lambda p: ([e['value'] for e in p['containers'][0]['env'] if e['name'] == 'GIT_SSL_CAINFO'], [m['name'] for m in p['containers'][0]['volumeMounts'] if m['mountPath'] == '/run/offsite-ca'], [x['configMap']['name'] for x in p['volumes'] if x['name'] == 'ca']))(d['spec']['jobTemplate']['spec']['template']['spec'])"
}
fk_case f48; printf 'bot\ntoken-not-a-real-one\n' > "$D/inputs/git"
fk_run --offsite-git "$OSG_URL" --offsite-git-credentials "$D/inputs/git" --offsite-git-ca "$FS/ca.pem"
assert_artifact "F48 the forge is handed the CA: one file for git, mounted in the container and the init containers" \
  "echo $FS_STATUS; fk_values \"[e['value'] for e in v['deployment']['env'] if e['name'] == 'GIT_SSL_CAINFO'], [x['configMap'] for x in v['extraVolumes'] if x['name'] == 'offsite-ca'], [[m['mountPath'] for m in v[k] if m['name'] == 'offsite-ca'] for k in ('extraContainerVolumeMounts', 'extraInitVolumeMounts')]\"" \
  "$(printf "0\n(['/etc/tockmox-offsite-ca/offsite-ca.crt'], [{'name': 'tockmox-forge-offsite-ca', 'items': [{'key': 'ca.crt', 'path': 'offsite-ca.crt'}]}], [['/etc/tockmox-offsite-ca'], ['/etc/tockmox-offsite-ca']])")"
assert_artifact "F48 the forge may mirror to the remote's host alone: no port, no wildcard, private networks not opened" \
  "fk_values \"v['gitea']['config']['migrations']\"" "{'ALLOWED_DOMAINS': 'git.example.internal'}"
assert_artifact "F48 the ConfigMap holds the file the operator gave, byte for byte" \
  "fk_obj '$FKNS' ConfigMap tockmox-forge-offsite-ca \"d['data']['ca.crt'] == open('$FS/ca.pem').read()\"" "True"
assert_artifact "F48 the copy job and the nightly dump both read that ConfigMap as git's CA" \
  "fk_cj tockmox-forge-offsite; fk_cj tockmox-forge-dump" \
  "$(printf "(['/run/offsite-ca/ca.crt'], ['ca'], ['tockmox-forge-offsite-ca'])\n(['/run/offsite-ca/ca.crt'], ['ca'], ['tockmox-forge-offsite-ca'])")"
assert_artifact "F48 the forge was asked for one push mirror to the remote, on every commit, and the first copy and dump were started" \
  "fk_forge \"[(m['remote_address'], m['sync_on_commit']) for m in st['push_mirrors']]\"; ls '$D/state/objs/$FKNS/Job' | sed 's/-first-.*//' | sort | tr '\n' ' '" \
  "$(printf "[('%s', True)]\ntockmox-forge-dump tockmox-forge-offsite " "$OSG_URL")"

# F49. The same run without a CA: nothing above appears on its own, and the allow-list is the same one host.
fk_case f49; printf 'bot\ntoken-not-a-real-one\n' > "$D/inputs/git"
fk_run --offsite-git "$OSG_URL" --offsite-git-credentials "$D/inputs/git"
assert_artifact "F49 without --offsite-git-ca the forge gets no CA file, no mount and no ConfigMap" \
  "echo $FS_STATUS; fk_values \"[e['name'] for e in v['deployment']['env']], [x['name'] for x in v['extraVolumes']], v['gitea']['config']['migrations']\"; ls '$D/state/objs/$FKNS/ConfigMap' | grep -c offsite-ca || true" \
  "$(printf "0\n(['SSL_CERT_DIR'], ['tockmox-ca'], {'ALLOWED_DOMAINS': 'git.example.internal'})\n0")"
assert_artifact "F49 and neither job is pointed at one" \
  "fk_cj tockmox-forge-offsite; fk_cj tockmox-forge-dump" "$(printf "([], [], [])\n([], [], [])")"

# F53. The rule on main comes off for the installer's own push. A run that stops there must not leave it off.
fk_case f53
fk_run
F53_RULE="st['protections'].get('tockmox/site', {}).get('enable_push'), st['protections'].get('tockmox/site', {}).get('approvals_whitelist_teams')"
assert_artifact "F53 a finished run leaves the rule on main" "echo $FS_STATUS; fk_forge \"$F53_RULE\"" "$(printf "0\n(False, ['approvers'])")"
printf '#!/bin/sh\nexit 1\n' > "$D/state/forge/tockmox/site.git/hooks/pre-receive"; chmod +x "$D/state/forge/tockmox/site.git/hooks/pre-receive"
printf '\n# a later edit\n' >> "$D/site/site/values/policy.yaml"
fk_run
assert_artifact "F53 a run whose push fails puts the rule back and says so" \
  "echo $FS_STATUS; fk_forge \"$F53_RULE\"; cat '$D/out/stderr' '$D/out/stdout' | grep -c 'pushing the site to the forge failed'; cat '$D/out/stderr' '$D/out/stdout' | grep -c 'the rule on main of tockmox/site is in place'" \
  "$(printf "1\n(False, ['approvers'])\n1\n1")"

fk_nokey() {  # as fk_run, for a kit without the sealing key
  set +e
  ( cd "$D" && env PATH="$RUN_SHIMS:$REAL_PATH" FAKE_STATE="$D/state" TMPDIR="$D/tmp" NO_COLOR=1 GIT_CONFIG_GLOBAL=/dev/null \
      GIT_CONFIG_SYSTEM=/dev/null bash "$INSTALLER" bootstrap-forge --site "$D/site" --kit-out "$D/kits/k" \
      --passphrase-file "$D/inputs/pass" --no-sealing-key-backup "${FS_OK[@]}" "$@" ) >"$D/out/stdout" 2>"$D/out/stderr"
  FS_STATUS=$?
  set -e
}

# F54. Run on its own, it says what comes next, under one Done. Run by move-in-forge (--inside-move), the next steps are
# that command's: they are not printed, the parts read as parts of it, and the move's temporary tree is never named.
fk_case f54
fk_run
assert_artifact "F54 alone: one Done, the root to apply and --connect-sign-in, naming the site" \
  "echo $FS_STATUS; grep -c '^== Done' '$D/out/stdout'; grep -c 'next: kubectl --context lab-test apply -f $D/site/bootstrap/root.yaml' '$D/out/stdout'; grep -c -- '--connect-sign-in$' '$D/out/stdout'" \
  "$(printf '0\n1\n1\n1')"
fk_case f54b
fk_run --inside-move /home/me/my-site
assert_artifact "F54 inside a move: it finishes, with no Done, no next step, no sign-in to connect by hand, and no failed try at it" \
  "echo $FS_STATUS; grep -c 'Done' '$D/out/stdout' || true; grep -cE 'next:|--connect-sign-in|finish with' '$D/out/stdout' || true; grep -c 'auth list' '$D/state/calls.log' || true" \
  "$(printf '0\n0\n0\n0')"
assert_artifact "F54 ... its headings are parts (--), none is the move's own (==)" \
  "grep -c '^== ' '$D/out/stdout' || true; grep -c '^  -- The recovery kit' '$D/out/stdout'" "$(printf '0\n1')"
assert_artifact "F54 ... it names your checkout and neither its temporary tree nor options you did not type" \
  "grep -c 'site        the migrated copy of /home/me/my-site' '$D/out/stdout'; cat '$D/out/stdout' '$D/out/stderr' | grep -cE '$D/site([^/]|$|/bootstrap)|--yes-context|--yes-server|--replace-argocd-credential|--inside-move' || true" \
  "$(printf '1\n0')"
fk_case f54c; printf 'bot\ntoken-not-a-real-one\n' > "$D/inputs/git"
fk_nokey --inside-move /home/me/my-site --scratch-kit --offsite-git "$OSG_URL" --offsite-git-credentials "$D/inputs/git"
assert_artifact "F54 the move's second pass, whose kit is a scratch file: the kit is written and never named" \
  "echo $FS_STATUS; ls '$D/kits' | wc -l | tr -d ' '; cat '$D/out/stdout' '$D/out/stderr' | grep -cE '$D/kits|mode reuse' || true; grep -c 'nothing new to keep' '$D/out/stdout'" "$(printf '0\n1\n0\n1')"

# F55. Argo CD's repository Secret made with `kubectl create`, as install.md's own-forge route makes it: replaced with no
# warning from kubectl, and the run writes the forge's address and user into it.
fk_case f55
mkdir -p "$D/state/objs/argocd/Secret"
printf '{"apiVersion":"v1","kind":"Secret","metadata":{"name":"tockmox-site-repo","namespace":"argocd"},"data":{"url":"%s"}}' \
  "$(printf 'https://git.example.invalid/me/site.git' | base64 | tr -d '\n')" > "$D/state/objs/argocd/Secret/tockmox-site-repo.json"
fk_run --replace-argocd-credential
assert_artifact "F55 a Secret kubectl apply did not make is replaced, and kubectl has nothing to warn about" \
  "echo $FS_STATUS; cat '$D/out/stdout' '$D/out/stderr' | grep -c 'last-applied-configuration' || true; fk_get argocd Secret tockmox-site-repo data/url; echo; fk_get argocd Secret tockmox-site-repo data/username" \
  "$(printf '0\n0\n%s\ntockmox-argocd' "$FORGE_URL")"
assert_artifact "F55 ... only that one Secret needed it" "grep -c 'apply set-last-applied' '$D/state/calls.log'" "1"

# F56. Two pieces of advice, each only when it applies and each a command that can be pasted.
fk_case f56
fk_run
assert_artifact "F56 no Authentik yet: nothing about restarting its worker; a kit with the key: nothing about backing it up" \
  "echo $FS_STATUS; grep -c 'rollout restart' '$D/out/stdout' || true; grep -c 'mode reuse' '$D/out/stdout' || true" "$(printf '0\n0\n0')"
fk_case f56b
: > "$D/state/worker"
fk_run
assert_artifact "F56 Authentik already runs: the one command that restarts its worker" \
  "echo $FS_STATUS; grep -c 'kubectl --context lab-test -n tockmox-authentik rollout restart deploy/tockmox-identity-authentik-worker$' '$D/out/stdout'" "$(printf '0\n1')"
fk_run
assert_artifact "F56 ... and not on a second run, when the token was already there" \
  "echo $FS_STATUS; grep -c 'rollout restart' '$D/out/stdout' || true" "$(printf '0\n0')"
fk_case f56c
: > "$D/state/worker"
fk_nokey --inside-move "$D/site"
assert_artifact "F56 inside a move the worker restarts itself, so nothing is said about it" \
  "echo $FS_STATUS; grep -c 'rollout restart' '$D/out/stdout' || true" "$(printf '0\n0')"
SEAL_CMD="$(sed -n 's/^ *\(.*tockmox-install.sh bootstrap-secrets --mode reuse .*\)$/\1/p' "$D/out/stdout")"
assert_artifact "F56 a kit without the sealing key says how to back it up, in one command that names the site, the cluster, a new file beside the kit and the kit's own encryption" \
  "printf '%s\n' \"\$SEAL_CMD\" | sed -E 's/[0-9]{8}T[0-9]{6}Z/STAMP/'" \
  "$INSTALLER bootstrap-secrets --mode reuse --site $D/site --context lab-test --backup-out $D/kits/sealed-secrets-key-STAMP.enc --passphrase-file $D/inputs/pass"
# The command is run as printed, with --dry-run, against the shims' cluster.
set +e
( cd "$D" && env PATH="$SHIMS:$REAL_PATH" FAKE_STATE="$D/state" REAL_OPENSSL="$REAL_OPENSSL" TMPDIR="$D/tmp" NO_COLOR=1 \
    bash -c "$SEAL_CMD --dry-run --yes-context lab-test --yes-server https://192.0.2.10:6443 --no-prompt" ) >"$D/out/seal" 2>&1
set -e
assert_artifact "F56 ... and bootstrap-secrets takes every word of it: it goes on to look for the controller (the shims' cluster has none)" \
  "grep -c 'request is consistent' '$D/out/seal'; grep -c 'Looking for a sealed-secrets controller' '$D/out/seal'" "$(printf '1\n1')"

# F57. A site folder behind the forge's main is refused as out of date, with the one command that goes on from a current copy.
fk_case f57
fk_run
assert_artifact "F57 the first publish finishes" "echo $FS_STATUS" "0"
( G=(env PATH="$REAL_PATH" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null git)
  "${G[@]}" clone -q "$D/state/forge/tockmox/site.git" "$D/f57clone"
  printf 'merged in the forge\n' > "$D/f57clone/merged-in-the-forge"
  "${G[@]}" -C "$D/f57clone" add -A
  "${G[@]}" -C "$D/f57clone" -c user.name=t -c user.email=t@example.invalid commit -q -m "a merged change"
  "${G[@]}" -C "$D/f57clone" push -q origin main )
F57_BEFORE="$(fk_git rev-parse main)"
fk_run
assert_artifact "F57 a folder behind the forge is refused" "echo $FS_STATUS" "1"
assert_artifact "F57 ... it says the folder is out of date, and to get a current clone from the forge" \
  "cat '$D/out/stdout' '$D/out/stderr' | grep -c -F 'This folder is out of date'; cat '$D/out/stdout' '$D/out/stderr' | grep -c -F 'Get a current clone of the repository from the forge'" "$(printf '1\n1')"
assert_artifact "F57 ... it gives the exact command to run again, with the clone and a new kit file named" \
  "cat '$D/out/stdout' '$D/out/stderr' | grep -c -E 'bootstrap-forge --site PATH_TO_CLONE --context [^ ]+ --kit-out NEW_FILE\$'" "1"
assert_artifact "F57 ... and it does not warn that a fresh copy would lose a commit" \
  "cat '$D/out/stdout' '$D/out/stderr' | grep -c 'would lose'" "0"
assert_artifact "F57 ... and nothing is pushed" "[ \"\$(fk_git rev-parse main)\" = '$F57_BEFORE' ] && echo unchanged" "unchanged"

# F58. A site folder holding a commit the forge lacks gets different words, because a fresh copy would lose that commit.
fk_case f58
fk_run
assert_artifact "F58 the first publish finishes" "echo $FS_STATUS" "0"
( G=(env PATH="$REAL_PATH" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null git)
  "${G[@]}" clone -q "$D/state/forge/tockmox/site.git" "$D/f58clone"
  printf 'merged in the forge\n' > "$D/f58clone/merged-in-the-forge"
  "${G[@]}" -C "$D/f58clone" add -A
  "${G[@]}" -C "$D/f58clone" -c user.name=t -c user.email=t@example.invalid commit -q -m "a merged change"
  "${G[@]}" -C "$D/f58clone" push -q origin main )
printf 'only in this folder\n' > "$D/site/only-here"   # the run commits what the folder holds, so this is a commit the forge lacks
F58_BEFORE="$(fk_git rev-parse main)"
fk_run
assert_artifact "F58 a folder with a commit of its own is refused" "echo $FS_STATUS" "1"
assert_artifact "F58 ... it says the folder has a commit the forge does not have, and that a fresh clone would lose it" \
  "cat '$D/out/stdout' '$D/out/stderr' | grep -c -F 'has a commit the forge does not have'; cat '$D/out/stdout' '$D/out/stderr' | grep -c -F 'A fresh clone would lose that commit'" "$(printf '1\n1')"
assert_artifact "F58 ... it gives the exact command to run again, with the clone and a new kit file named" \
  "cat '$D/out/stdout' '$D/out/stderr' | grep -c -E 'bootstrap-forge --site PATH_TO_CLONE --context [^ ]+ --kit-out NEW_FILE\$'" "1"
assert_artifact "F58 ... and nothing is pushed" "[ \"\$(fk_git rev-parse main)\" = '$F58_BEFORE' ] && echo unchanged" "unchanged"
