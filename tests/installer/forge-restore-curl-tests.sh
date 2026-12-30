#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh after forge-restore-tests.sh, whose site, copy and kit it uses.
# A restore from a bucket that cannot read the copy, on a curl that lists --aws-sigv4
# but is old: the message names the curl version and the way round it.

rs_case rc1
mkdir -p "$D/bin"
cat > "$D/bin/curl" <<'EOS'
#!/bin/sh
case "$1" in
  --help) echo "     --aws-sigv4 <provider1[:provider2[:region[:service]]]>"; exit 0 ;;
  --version) echo "curl 7.81.0 (x86_64-pc-linux-gnu) libcurl/7.81.0"; echo "Protocols: http https"; exit 0 ;;
esac
cat >/dev/null
printf 400
EOS
chmod +x "$D/bin/curl"
printf 'ACCESS-ID\nSECRET-KEY\n' > "$D/inputs/s3"
RS_PATH="$D/bin:$RS_PATH" rs_run --restore-from offsite --offsite-s3-endpoint https://s3.example.invalid \
  --offsite-s3-bucket copies --offsite-s3-credentials inputs/s3 "${RS_KIT[@]}" --dry-run
assert_artifact "RC1 a copy that cannot be read stops the run" \
  "echo $RS_STATUS; rs_err | grep -c 'failed: HTTP 400'" "$(printf '1\n1')"
assert_artifact "RC1 the message names this curl's version, the older-curl cause and the file route" \
  "tr '\n' ' ' < '$D/out/stderr' | tr -s ' ' | grep -o -e 'this curl is version 7.81.0' -e 'older curl, such as 7.81' -e '--restore-from file:PATH'" \
  "$(printf 'older curl, such as 7.81\nthis curl is version 7.81.0\n--restore-from file:PATH')"
assert_artifact "RC1 nothing is installed: no kubectl or helm call, no new kit" \
  "rs_cluster_calls; [ -e '$D/kits/new.kit' ] && echo kit || echo no-kit" "$(printf '0\nno-kit')"
assert_artifact "RC1 the secret key is not printed" "cat '$D/out/stdout' '$D/out/stderr' | grep -c 'SECRET-KEY' || true" "0"
