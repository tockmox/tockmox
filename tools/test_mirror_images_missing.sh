#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# --missing-only copies only what the mirror lacks. Hermetic: a stub skopeo on
# PATH holds a mirror with one of two entries present, and logs every copy.
#
#   ./tools/test_mirror_images_missing.sh
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin"
cat > "$T/bin/skopeo" <<'STUB'
#!/usr/bin/env bash
# inspect --raw REF: a manifest only for REFs listed in $STUB_PRESENT.
# inspect --format ...: nothing (no digest to compare, so a copy is never skipped by it).
# copy ... SRC DST: logged as "SRC DST".
case "$1" in
  copy)
    eval "src=\${$(($# - 1))}"; eval "dst=\${$#}"
    echo "${src#docker://} ${dst#docker://}" >> "$STUB_LOG"
    exit 0 ;;
  inspect)
    case " $* " in *" --raw "*) ;; *) exit 1 ;; esac
    eval "ref=\${$#}"; ref="${ref#docker://}"
    if grep -qxF "$ref" "$STUB_PRESENT"; then echo '{"schemaVersion":2}'; exit 0; fi
    echo "manifest unknown" >&2; exit 1 ;;
esac
exit 1
STUB
chmod +x "$T/bin/skopeo"

printf 'quay.io/org/have:1\nquay.io/org/lack:2\n' > "$T/images.txt"
printf 'reg.test/m/org/have:1\n' > "$T/present.txt"
: > "$T/copy.log"

out="$(STUB_PRESENT="$T/present.txt" STUB_LOG="$T/copy.log" PATH="$T/bin:$PATH" \
  bash "$HERE/mirror-images.sh" --registry reg.test/m --images "$T/images.txt" --missing-only 2>&1)"; rc=$?

fail=0
check() { if [ "$1" = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; fail=1; fi; }

[ "$rc" -eq 0 ]; check $? "exit 0 (got $rc)"
[ "$(wc -l < "$T/copy.log")" -eq 1 ]; check $? "exactly one copy made"
grep -qxF "quay.io/org/lack:2 reg.test/m/org/lack:2" "$T/copy.log"; check $? "the missing entry was copied"
! grep -q 'org/have' "$T/copy.log"; check $? "the present entry was not copied"
printf '%s' "$out" | grep -q '1 copied of 2 entries'; check $? "prints the count: 1 copied of 2 entries"

echo; [ "$fail" -eq 0 ] && echo "test_mirror_images_missing: passed" || echo "test_mirror_images_missing: FAILED"
exit "$fail"
