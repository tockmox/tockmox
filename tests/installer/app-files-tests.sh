#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Group AF: the installer writes each application's switch file into the site's apps/
# folder, switched off, so nobody copies it by hand. The list is the folders under apps/ that have a
# recipe.yaml, never a name typed into the installer.
#
# HERMETIC. --no-cluster, and git is stubbed like every other case in this tier.

AF_CFG="$WORK/app-files"; mkdir -p "$AF_CFG"
# The built-in forge is the default (I1d), so this site carries no placeholder to exempt.
grep -v '^  forge: external$' "$PARITY_CFG" > "$AF_CFG/tockmox.yaml"
AF_SITE="$AF_CFG/tockmox-site"

# The expected list is read from the tree, so an application added later extends this test with no edit here.
AF_EXPECT="$(cd "$REPO_ROOT/apps" && for d in */; do if [ -f "$d/recipe.yaml" ]; then echo "${d%/}.yaml"; fi; done)"
AF_COUNT="$(printf '%s\n' "$AF_EXPECT" | grep -c .)"
AF_VERSION="$(sed -n 's/^VERSION="\(.*\)"$/\1/p' "$INSTALLER")"
AF_FORGE="http://tockmox-forge-http.tockmox-forge.svc.cluster.local:3000/tockmox/site.git"

path_begin "AF" "install/tockmox-install.sh writes one switch file per application in apps/, switched off"

run_config "$AF_CFG" --config tockmox.yaml --no-cluster

assert_artifact \
  "a new site holds one switch file for each application folder, and no other" \
  "ls '$AF_SITE/apps' 2>/dev/null | grep '\.yaml\$' | sort | tr '\n' ' '" \
  "$(printf '%s\n' "$AF_EXPECT" | sort | tr '\n' ' ')"

assert_artifact \
  "every switch file carries enabled: false" \
  "grep -L 'enabled: false' '$AF_SITE'/apps/*.yaml 2>/dev/null | wc -l | tr -d ' '" \
  "0"

assert_artifact \
  "no switch file is switched on" \
  "grep -l 'enabled: true' '$AF_SITE'/apps/*.yaml 2>/dev/null | wc -l | tr -d ' '" \
  "0"

assert_artifact \
  "the tockmox repository address is filled in, in every switch file" \
  "grep -h 'repoURL: https://github.com/tockmox/tockmox.git' '$AF_SITE'/apps/*.yaml 2>/dev/null | wc -l | tr -d ' '" \
  "$AF_COUNT"

assert_artifact \
  "the tockmox revision is filled in, in every switch file" \
  "grep -h 'targetRevision: v$AF_VERSION' '$AF_SITE'/apps/*.yaml 2>/dev/null | wc -l | tr -d ' '" \
  "$AF_COUNT"

assert_artifact \
  "the site repository is the built-in forge's address, in every switch file" \
  "grep -h 'repoURL: $AF_FORGE' '$AF_SITE'/apps/*.yaml 2>/dev/null | wc -l | tr -d ' '" \
  "$AF_COUNT"

# The one value the installer cannot know is the person's own e-mail address (vaultwarden's first account),
# so it is the one line left for them to fill in. Any other FILL_IN_ or PLACEHOLDER_ is a failure.
assert_artifact \
  "the only value left to fill in is vaultwarden's first-account e-mail" \
  "grep -h -e 'FILL_IN_' -e 'PLACEHOLDER_' '$AF_SITE'/apps/*.yaml 2>/dev/null | sed 's/^ *//'" \
  "firstAccount: FILL_IN_YOUR_EMAIL"

# A second run over the same site, with --force, changes no switch file. (Without --force it refuses, I5.)
cp -R "$AF_SITE/apps" "$WORK/af-apps-first"
run_config "$AF_CFG" --config tockmox.yaml --no-cluster --force

assert_artifact \
  "a second run leaves every switch file byte-identical" \
  "diff -r '$WORK/af-apps-first' '$AF_SITE/apps' >/dev/null 2>&1 && echo identical || echo changed" \
  "identical"

# A file the person has edited stays as it is, through a --force run.
assert_artifact \
  "the switch file to edit is there before the edit" \
  "test -f '$AF_SITE/apps/grocy.yaml' && echo there || echo missing" \
  "there"
printf '# my own note, added after the first run\n' >> "$AF_SITE/apps/grocy.yaml"
cp "$AF_SITE/apps/grocy.yaml" "$WORK/af-edited.yaml"
run_config "$AF_CFG" --config tockmox.yaml --no-cluster --force

assert_artifact \
  "a switch file the person edited is not changed by a --force run" \
  "cmp -s '$WORK/af-edited.yaml' '$AF_SITE/apps/grocy.yaml' && echo untouched || echo OVERWRITTEN" \
  "untouched"
