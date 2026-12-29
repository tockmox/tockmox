#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# The export, step 3 of 3: store each bundle, read it back, then store its manifest.
# The manifest goes last, so a bundle that does not match the manifest beside it, or has none,
# is one that did not finish. Nothing is ever deleted here.
#
# TARGETS names the destinations, "shipped", "offsite" or both. For each, the variables that
# start with SHIPPED_ or OFFSITE_ say where it is. One that fails does not stop the other; the
# job fails at the end.
set -eu
: "${TARGETS:?}" "${WORK:?}"

# s3 KEY [curl arguments]. The key pair goes to curl on stdin, never on its command line.
s3() {
  KEY=$1; shift
  if [ -n "$CA" ]; then set -- "$@" --cacert "$CA"; fi
  printf 'user = "%s:%s"\n' "$ID" "$SECRET" \
    | curl -sS -f -K - --aws-sigv4 "aws:amz:$REGION:s3" --connect-timeout 15 --max-time 3000 "$@" "$ENDPOINT/$BUCKET/$KEY"
}

store() {
  FILE=$1; NAME="${PREFIX:+$PREFIX/}$2/$(basename "$1")"
  s3 "$NAME" -o /dev/null --upload-file "$FILE" || { echo "could not store $NAME"; return 1; }
  WANT=$(sha256sum < "$FILE" | cut -d' ' -f1)
  GOT=$( { s3 "$NAME" || echo "the read failed"; } | sha256sum | cut -d' ' -f1)
  [ "$WANT" = "$GOT" ] || { echo "$NAME does not read back as it was stored"; return 1; }
}

# pair MANIFEST FOLDER: the bundle first, then the manifest beside it.
pair() {
  for BUNDLE in "${1%.manifest.json}".tar.gz*; do
    [ -f "$BUNDLE" ] || { echo "there is a manifest and no bundle: $1"; return 1; }
    store "$BUNDLE" "$2" || return 1
  done
  store "$1" "$2" || return 1
  echo "$NAME and its bundle are stored and read back the same."
}

BAD=0; STORED=0
bad() { BAD=$((BAD + 1)); echo "export: FAILED: $1" >&2; }
for F in "$WORK"/out/*.FAILED; do
  if [ -f "$F" ]; then bad "$(cat "$F")"; fi
done
for TARGET in $TARGETS; do
  case "$TARGET" in
    shipped) ENDPOINT=$SHIPPED_ENDPOINT BUCKET=$SHIPPED_BUCKET REGION=$SHIPPED_REGION PREFIX="" CA=""
             ID=${SHIPPED_KEY_ID:-} SECRET=${SHIPPED_KEY_SECRET:-} ;;
    offsite) ENDPOINT=$OFFSITE_ENDPOINT BUCKET=$OFFSITE_BUCKET REGION=$OFFSITE_REGION PREFIX=${OFFSITE_PREFIX:-} CA=${OFFSITE_CA_FILE:-}
             ID=${OFFSITE_KEY_ID:-} SECRET=${OFFSITE_KEY_SECRET:-} ;;
    *) echo "export: unknown destination $TARGET" >&2; exit 1 ;;
  esac
  case "$ID$SECRET" in
    '') bad "$TARGET: there is no key pair"; continue ;;
    *\"*|*\\*) bad "$TARGET: the key pair holds a quote or a backslash, which cannot be passed safely"; continue ;;
  esac
  FOUND=0
  for F in "$WORK/out/$TARGET"/*/*.FAILED "$WORK/out/$TARGET"/*/*.manifest.json; do
    [ -f "$F" ] || continue
    FOUND=1
    case "$F" in *.FAILED) bad "$TARGET: $(cat "$F")"; continue ;; esac
    if SAID=$(pair "$F" "$(basename "$(dirname "$F")")"); then STORED=$((STORED + 1)); echo "export: $TARGET: $SAID"
    else bad "$TARGET: $SAID"; fi
  done
  [ "$FOUND" = 1 ] || bad "$TARGET: there is no sealed bundle to send"
done
[ "$BAD" = 0 ] || { echo "export: $STORED stored, $BAD failed. The first reason is above." >&2; exit 1; }
