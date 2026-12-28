#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh after bootstrap-forge-tests.sh, whose stand-in cluster and forge it uses.
# install/bootstrap-forge.sh from a folder that is older than the forge, or that has its own
# commit: it stops, says how to go on, and pushes nothing. The way it names then works.

# A commit the folder does not have, put on the forge's main the way a merged pull request would.
st_forge_moves() {
  ( export PATH="$REAL_PATH" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
    git clone -q "$D/state/forge/tockmox/site.git" "$D/clone"
    printf 'merged in the forge\n' > "$D/clone/merged-in-the-forge"
    git -C "$D/clone" add -A
    git -C "$D/clone" -c user.name=t -c user.email=t@example.invalid commit -q -m "a merged change"
    git -C "$D/clone" push -q origin main )
}
st_head() { fk_git rev-parse main; }
st_says() {  # the words a reader needs, one count each, on one line
  for w in 'Refusing to overwrite it' 'This folder is out of date' 'Get a current clone of the repository from the forge' \
           'run the same command again' 'with --site naming that clone' 'new --kit-out'; do
    tr '\n' ' ' < "$D/out/stderr" | tr -s ' ' | grep -c -F -e "$w" || true
  done | tr -d '\n'
}

for st_name in behind diverged; do
  fk_case "st-$st_name"
  fk_run
  assert_artifact "ST $st_name: the first publish finishes" "echo $FS_STATUS" "0"
  st_forge_moves
  if [ "$st_name" = diverged ]; then
    printf 'only in this folder\n' > "$D/site/only-here"   # the run commits what the folder holds
  fi
  ST_BEFORE="$(st_head)"
  fk_run
  assert_artifact "ST $st_name: a folder that lacks the forge's history is refused" "echo $FS_STATUS" "1"
  assert_artifact "ST $st_name: the message says how to go on" "st_says" "111111"
  assert_artifact "ST $st_name: nothing is pushed" "[ \"\$(st_head)\" = '$ST_BEFORE' ] && echo unchanged" "unchanged"
  fk_run --site "$D/clone"
  assert_artifact "ST $st_name: the same command with --site naming a current clone finishes" "echo $FS_STATUS" "0"
done
