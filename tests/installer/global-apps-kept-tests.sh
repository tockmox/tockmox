#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. A --force run rewrites site/values/global.yaml, so an apps block that a person or the console put
# there must come through the rewrite unchanged. A site with no such block gets the file exactly as a first run writes
# it. A block the installer cannot read stops the run before anything is written, and the site stays as it was.
#
# HERMETIC. --no-cluster, and git is stubbed like every other case in this tier.

GK_CFG="$WORK/global-kept"; mkdir -p "$GK_CFG"
# The built-in forge is the default (I1d), so this site carries no placeholder to exempt.
grep -v '^  forge: external$' "$PARITY_CFG" > "$GK_CFG/tockmox.yaml"
GK_GLOBAL="$GK_CFG/tockmox-site/site/values/global.yaml"

path_begin "GK1" "a --force run keeps an apps block that is already in global.yaml, byte for byte"

run_config "$GK_CFG" --config tockmox.yaml --no-cluster
printf 'apps:\n  # Switched on by hand. A --force run must not switch it off.\n  grocy:\n    enabled: true\n' >> "$GK_GLOBAL"
cp "$GK_GLOBAL" "$WORK/gk-block-before.yaml"
run_config "$GK_CFG" --config tockmox.yaml --no-cluster --force

assert_artifact \
  "a --force run over a site with an apps block in global.yaml exits clean" \
  "echo $CONFIG_STATUS" \
  "0"

assert_artifact \
  "the apps block is still in global.yaml after a --force run, once" \
  "grep -c '^apps:' '$GK_GLOBAL' || true" \
  "1"

assert_artifact \
  "a --force run leaves global.yaml byte-identical, the block and its comment included" \
  "cmp -s '$WORK/gk-block-before.yaml' '$GK_GLOBAL' && echo identical || echo changed" \
  "identical"

path_begin "GK2" "a --force run over a site with no apps block writes global.yaml exactly as a first run does"

GK2_CFG="$WORK/global-kept-none"; mkdir -p "$GK2_CFG"
grep -v '^  forge: external$' "$PARITY_CFG" > "$GK2_CFG/tockmox.yaml"
GK2_GLOBAL="$GK2_CFG/tockmox-site/site/values/global.yaml"
run_config "$GK2_CFG" --config tockmox.yaml --no-cluster
cp "$GK2_GLOBAL" "$WORK/gk-none-first.yaml"
run_config "$GK2_CFG" --config tockmox.yaml --no-cluster --force

assert_artifact \
  "a first run writes no apps key into global.yaml" \
  "grep -c '^apps:' '$WORK/gk-none-first.yaml' || true" \
  "0"

assert_artifact \
  "a --force run with no apps block writes global.yaml byte-identical to the first run" \
  "cmp -s '$WORK/gk-none-first.yaml' '$GK2_GLOBAL' && echo identical || echo changed" \
  "identical"

# A block the installer cannot read is refused before anything is written. The site is snapshotted after the
# block is added, so any write at all, global.yaml included, shows up as a change.
# gk_refused <label> <block text> <reason fragment the message must carry>
gk_refused() {
  local dir="$WORK/gk-$1" site
  site="$dir/tockmox-site"
  mkdir -p "$dir"; cp "$GK_CFG/tockmox.yaml" "$dir/tockmox.yaml"
  run_config "$dir" --config tockmox.yaml --no-cluster
  printf '%s' "$2" >> "$site/site/values/global.yaml"
  cp -R "$site" "$dir/before"
  run_config "$dir" --config tockmox.yaml --no-cluster --force

  assert_artifact \
    "an apps block that is $1 is refused by a --force run" \
    "test $CONFIG_STATUS -ne 0 && echo refused || echo 'RAN ANYWAY'" \
    "refused"

  assert_artifact \
    "the refusal says the apps block cannot be read, and why, on one line" \
    "grep -c 'apps block.*cannot be read.*$3' '$WORK/cfg-out.txt' || true" \
    "1"

  assert_artifact \
    "and the refused run wrote nothing: the site is as it was, global.yaml included" \
    "diff -r '$dir/before' '$site' >/dev/null 2>&1 && echo untouched || echo CHANGED" \
    "untouched"
}

path_begin "GK3" "a broken apps block is refused before anything is written, and the old file stays"

gk_refused "nothing-under"  $'apps:\n  # nothing switched on yet\n'                 'nothing under apps'
gk_refused "two-keys"       $'apps:\n  grocy:\n    enabled: true\napps:\n  grocy:\n    enabled: false\n' 'more than one top-level apps'
gk_refused "tab-indented"   $'apps:\n\tgrocy:\n\t\tenabled: true\n'               'indented with a tab'
