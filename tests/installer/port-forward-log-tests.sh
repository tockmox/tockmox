#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh after bootstrap-forge-tests.sh, whose stand-in cluster and forge it uses.
# The scripts start a port-forward in the background and read its log at once. The background
# command makes that file, and on a busy machine the first read can come before it. The script
# then ended with "sed: can't read ...", with nothing said. So the script makes the file first.

path_begin "PF" "a port-forward whose log comes late does not end the script"
for pf_script in "$REPO_ROOT"/install/*.sh; do
  grep -Eq '^ *kubectl .*port-forward .*2>&1 &$' "$pf_script" || continue
  assert_artifact "PF $(basename "$pf_script"): the log is made before the port-forward starts" \
    "awk '/^ *kubectl .*port-forward .*2>&1 &\$/ { print (prev ~ /^ *: > \"/) ? \"made first\" : \"NOT MADE FIRST\" } { prev = \$0 }' '$pf_script'" "made first"
done
# For real: a copy of the installer whose port-forward starts a second late.
PF_COPY="$WORK/pf-late"; mkdir -p "$PF_COPY"
for pf_part in install charts tools tests ci docs; do cp -R "$REPO_ROOT/$pf_part" "$PF_COPY/$pf_part"; done
sed -E 's/^(kubectl .*port-forward .*2>&1) &$/( sleep 1; exec \1 ) \&/' "$REPO_ROOT/install/bootstrap-forge.sh" > "$PF_COPY/install/bootstrap-forge.sh"
assert_artifact "PF the copy starts its port-forward late" "grep -c '^( sleep 1; exec kubectl' '$PF_COPY/install/bootstrap-forge.sh'" "1"
fk_case pf-late
PF_INSTALLER="$INSTALLER"; INSTALLER="$PF_COPY/install/tockmox-install.sh"
fk_run
INSTALLER="$PF_INSTALLER"
assert_artifact "PF bootstrap-forge still finishes" "echo $FS_STATUS" "0"
