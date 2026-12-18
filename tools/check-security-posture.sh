#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE SECURITY POSTURE PAGE NAMES ALL SIX CONTROLS AND EXPLAINS EVERY FAIL.
#
#   ./tools/check-security-posture.sh            check docs/operations/security-posture.md
#   ./tools/check-security-posture.sh FILE       check a copy (to prove it goes red)
#
# WHY. A posture page that quietly drops a control, or lists a failure with no
# reason, reads as cleaner than the platform is. Nothing else would notice: the
# docs gates check links, style and frontmatter, not whether the page is whole.
#
# WHAT IT ASSERTS, on the table rows of the page:
#   1. each of the six controls has a row: CIS Kubernetes Benchmark via
#      kube-bench, NSA/CISA hardening, Pod Security restricted, OpenSSF
#      Scorecard, SLSA level, image scan summary.
#   2. each row's status is PASS, FAIL or NOT MEASURED.
#   3. a FAIL row carries a reason or a fix reference in the next column.
#
# WHAT IT DOES NOT PROVE: that a status is true. It reads the page, not a run.
# It is not yet listed in tools/check-all.sh.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
page="${1:-$root/docs/operations/security-posture.md}"

if [ ! -f "$page" ]; then
  echo "FAIL: $page does not exist" >&2
  exit 1
fi

fail=0
bad() { echo "FAIL: $*" >&2; fail=1; }

# pattern (extended regex, case-insensitive) :: name
controls=(
  'CIS.*kube-bench::CIS Kubernetes Benchmark via kube-bench'
  'NSA/CISA::NSA/CISA hardening'
  'Pod Security.*restricted::Pod Security restricted'
  'OpenSSF Scorecard::OpenSSF Scorecard'
  'SLSA::SLSA level'
  'image scan::image scan summary'
)

rows="$(grep -E '^\|' "$page" || true)"

for c in "${controls[@]}"; do
  pat="${c%%::*}"
  name="${c##*::}"
  # first table cell only, so a mention in a reason column does not count
  row="$(printf '%s\n' "$rows" | awk -F'|' -v p="$pat" 'tolower($2) ~ tolower(p) {print; exit}')"
  if [ -z "$row" ]; then
    bad "no row for control: $name"
    continue
  fi
  status="$(printf '%s\n' "$row" | awk -F'|' '{gsub(/\*/, "", $3); gsub(/^ +| +$/, "", $3); print toupper($3)}')"
  case "$status" in
    PASS*|"NOT MEASURED"*) ;;
    FAIL*)
      reason="$(printf '%s\n' "$row" | awk -F'|' '{gsub(/^ +| +$/, "", $4); print $4}')"
      if [ "${#reason}" -lt 10 ]; then
        bad "FAIL row has neither a reason nor a fix reference: $name"
      fi
      ;;
    *) bad "status of '$name' is not PASS, FAIL or NOT MEASURED: '$status'" ;;
  esac
done

if [ "$fail" -ne 0 ]; then
  exit 1
fi
echo "OK: security posture page names all six controls, every FAIL explained"
