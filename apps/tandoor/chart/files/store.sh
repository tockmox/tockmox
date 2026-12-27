# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Talks to the backup store. Sourced by the other scripts. POSIX sh, curl, sha256sum.
# The HTTP status is what counts: curl exits 0 on a 403.
WORK="${WORK:-/tmp}"
for v in S3_ENDPOINT S3_BUCKET S3_PREFIX S3_KEY S3_SECRET S3_REGION; do
  eval "x=\${$v:-}"
  [ -n "$x" ] || { echo "STOP: $v is empty"; exit 1; }
done
# Settings for curl in a file, so that the key is not in the process list.
umask 077
printf 'user = "%s:%s"\naws-sigv4 = "aws:amz:%s:s3"\n' "$S3_KEY" "$S3_SECRET" "$S3_REGION" > "$WORK/curl.cfg"

# A new pod's network rules can arrive some seconds after the pod starts. Until then the store refuses it.
tries=0
until curl -s -o /dev/null --connect-timeout 5 --max-time 20 "$S3_ENDPOINT/"; do
  tries=$((tries + 1))
  [ "$tries" -lt 30 ] || { echo "STOP: the store does not answer at $S3_ENDPOINT"; exit 1; }
  sleep 2
done

s3() { # METHOD KEY OUTFILE [curl args]; prints the HTTP status
  m="$1"; k="$2"; o="$3"; shift 3
  if [ "$m" = HEAD ]; then set -- -I "$@"; else set -- -X "$m" "$@"; fi
  curl -sS -K "$WORK/curl.cfg" --connect-timeout 10 --max-time 1800 -o "$o" -w '%{http_code}' \
    "$@" "$S3_ENDPOINT/$S3_BUCKET/$S3_PREFIX/$k"
}
sum() { sha256sum < "$1" | cut -d' ' -f1; }

put() { # FILE KEY SHA256: write it, read it back, compare
  c=$(s3 PUT "$2" "$WORK/reply" -H "x-amz-content-sha256: $3" -T "$1") || c="none"
  [ "$c" = 200 ] || { echo "STOP: the store refused $2 (HTTP $c)"; return 1; }
  c=$(s3 GET "$2" "$WORK/back") || c="none"
  if [ "$c" != 200 ] || [ "$(sum "$WORK/back")" != "$3" ]; then
    # Take the bad copy away, or the next run would find it there and count it as a good one.
    s3 DELETE "$2" /dev/null > /dev/null || true
    echo "STOP: $2 does not read back as written (HTTP $c)"; return 1
  fi
  rm -f "$WORK/back"
}
get() { # KEY FILE: 0 found, 3 not there, 1 anything else
  c=$(s3 GET "$1" "$2") || c="none"
  case "$c" in 200) return 0 ;; 404) return 3 ;; *) echo "STOP: the store answered HTTP $c for $1"; return 1 ;; esac
}
