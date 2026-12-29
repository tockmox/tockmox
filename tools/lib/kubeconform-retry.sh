# shellcheck shell=bash
# SPDX-License-Identifier: Apache-2.0
#
# kubeconform, run again when all that failed was the download of a schema. Sourced by
# check-kubeconform.sh and check-posture-probe.sh. kubeconform reads the Kubernetes schemas from
# the network, and one refused download turned a gate red with nothing wrong in the tree.
#
#   kubeconform_retry INPUT OUT [flags]   validates the file INPUT, writes what the last try said to
#                                         OUT, and returns its exit status
#
# WHAT IS TRIED AGAIN. Only a run with no invalid resource where every error is a failed download:
# up to 3 tries in all, with a short wait. The tries share a cache folder, so each keeps what the
# one before it got, and so does every later call of the same script. ANY OTHER FAILURE RETURNS AT
# ONCE, also when a download failed beside it: an invalid resource, a file that does not parse, a
# crash. A third failed download is still a failure, never a pass or a skip, and OUT says that it
# was the download.
#
# The caller makes KUBECONFORM_CACHE, an empty folder, and removes it.
# KUBECONFORM_WAIT: seconds before the second try, tripled before the third (5; the self-tests set 0).
# Bash 3.2 compatible.

kubeconform_retry() {
  local input="$1" out="$2" try=1 rc lost wait="${KUBECONFORM_WAIT:-5}"
  shift 2
  while :; do
    kubeconform -cache "$KUBECONFORM_CACHE" "$@" < "$input" > "$out" 2>&1; rc=$?
    [ "$rc" -eq 0 ] && return 0
    lost="$(grep -c 'failed validation: failed downloading schema at ' "$out")"
    [ "$lost" -gt 0 ] && grep "Invalid: 0, Errors: $lost," "$out" >/dev/null || return "$rc"
    if [ "$try" -eq 3 ]; then
      echo "THE DOWNLOAD FAILED, 3 times: $lost resource(s) were not checked, because their Kubernetes schema could not be downloaded. Nothing was found wrong in this repository's files. Run the gate again." >> "$out"
      return "$rc"
    fi
    echo "  kubeconform could not download the schema of $lost resource(s); try $((try + 1)) of 3 in $wait s" >&2
    sleep "$wait"
    try=$((try + 1)); wait=$((wait * 3))
  done
}

# For the two self-tests: put a stand-in kubeconform in the folder BIN. It counts its calls in
# BIN/calls, fails the download on the first LOST of them, and then answers THEN (ok or invalid).
kubeconform_stand_in() {
  mkdir -p "$1"; : > "$1/calls"
  cat > "$1/kubeconform" <<EOF
#!/bin/sh
cat > /dev/null
echo "\$*" >> "$1/calls"
if [ "\$(wc -l < "$1/calls")" -le $2 ]; then
  echo "stdin - Deployment d failed validation: failed downloading schema at https://example.invalid/d.json: giving up after 3 attempt(s)"
  [ "$3" = invalid ] || { echo "Summary: 2 resources found parsing stdin - Valid: 1, Invalid: 0, Errors: 1, Skipped: 0"; exit 1; }
  echo "stdin - Service s is invalid: additional properties 'portz' not allowed"
  echo "Summary: 2 resources found parsing stdin - Valid: 0, Invalid: 1, Errors: 1, Skipped: 0"; exit 1
fi
[ "$3" = ok ] && { echo "Summary: 2 resources found parsing stdin - Valid: 2, Invalid: 0, Errors: 0, Skipped: 0"; exit 0; }
echo "stdin - Service s is invalid: additional properties 'portz' not allowed"
echo "Summary: 2 resources found parsing stdin - Valid: 1, Invalid: 1, Errors: 0, Skipped: 0"; exit 1
EOF
  chmod 755 "$1/kubeconform"
}
