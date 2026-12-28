# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Every file is encrypted before it leaves for the backup store, with a key only this site has. Sourced by the
# file backup and the file restore. The key is a mounted file, so it is in no command line and no log.
KEY="${KEY:-/keys/backup-key}"
[ "$(wc -c < "$KEY" 2>/dev/null || echo 0)" -ge 32 ] || { echo "STOP: the backup key is missing or shorter than 32 characters"; exit 1; }
seal() { openssl enc -aes-256-cbc -salt -pbkdf2 -iter 200000 -pass "file:$KEY" -in "$1" -out "$2"; }
unseal() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$KEY" -in "$1" -out "$2" 2>/dev/null; }
