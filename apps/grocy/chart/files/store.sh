# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Talks to the backup store. Sourced by the other scripts. POSIX sh, curl, sha256sum.
# The store's access keys are files that Kubernetes mounts, so they are in no variable, command line or log.
# The HTTP status is what counts: curl exits 0 on a 403.
WORK="${WORK:-/tmp}"
KEYS="${KEYS:-/store-keys}"
for f in ACCESS_KEY_ID ACCESS_SECRET_KEY REGION; do
  [ -s "$KEYS/$f" ] || { echo "STOP: the Secret with the store's keys has no $f"; exit 1; }
done
[ -n "${STORE:-}" ] || { echo "STOP: STORE is empty"; exit 1; }
umask 077
{
  printf 'user = "'; tr -d '\n' < "$KEYS/ACCESS_KEY_ID"; printf ':'; tr -d '\n' < "$KEYS/ACCESS_SECRET_KEY"; printf '"\n'
  printf 'aws-sigv4 = "aws:amz:'; tr -d '\n' < "$KEYS/REGION"; printf ':s3"\n'
} > "$WORK/curl.cfg"

# A new pod's network rules can arrive some seconds after the pod starts. Until then the store refuses it.
tries=0
until curl -s -o /dev/null --connect-timeout 5 --max-time 20 "$STORE/"; do
  tries=$((tries + 1))
  [ "$tries" -lt 30 ] || { echo "STOP: the store does not answer"; exit 1; }
  sleep 2
done

s3() { # METHOD NAME OUTFILE [curl args]; prints the HTTP status
  m="$1"; k="$2"; o="$3"; shift 3
  if [ "$m" = HEAD ]; then set -- -I "$@"; else set -- -X "$m" "$@"; fi
  curl -sS -K "$WORK/curl.cfg" --connect-timeout 10 --max-time 1800 -o "$o" -w '%{http_code}' "$@" "$STORE/$k"
}
sum() { sha256sum < "$1" | cut -d' ' -f1; }

put() { # FILE NAME: write it, read it back, compare
  h1=$(sum "$1")
  c=$(s3 PUT "$2" "$WORK/reply" -H "x-amz-content-sha256: $h1" -T "$1") || c="none"
  [ "$c" = 200 ] || { echo "STOP: the store refused $2 (HTTP $c)"; return 1; }
  c=$(s3 GET "$2" "$WORK/back") || c="none"
  if [ "$c" != 200 ] || [ "$(sum "$WORK/back")" != "$h1" ]; then
    # Take the bad copy away, or the next run would find it there and count it as a good one.
    s3 DELETE "$2" /dev/null > /dev/null || true
    echo "STOP: $2 does not read back as written (HTTP $c)"; return 1
  fi
  rm -f "$WORK/back"
}
get() { # NAME FILE: 0 found, 3 not there, 1 anything else
  c=$(s3 GET "$1" "$2") || c="none"
  case "$c" in 200) return 0 ;; 404) return 3 ;; *) echo "STOP: the store answered HTTP $c for $1"; return 1 ;; esac
}
