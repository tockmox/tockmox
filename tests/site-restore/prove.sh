#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE PROOF THAT A SITE COMES BACK FROM ITS EXPORT: site A is copied, site B is a new
# cluster built from the same site repository and sealing key, and A's people, chats and
# gateway keys must work on B. It needs two real clusters, so no check runs it: a person
# does, or a self-running cloud test, which calls the same five steps with --json.
#
#   prove.sh record  --dir D --context SITE_A       makes one test key, writes down what is
#                                                   there, runs both exports now
#   prove.sh fetch   --dir D --endpoint URL --bucket B --credentials FILE [--prefix P] [--region R]
#   prove.sh restore --dir D --context SITE_B --identity AGE_KEY_FILE
#   ...commit D/commit.txt to site B's repository, and wait for it to be applied...
#   prove.sh verify  --dir D --context SITE_B
#   prove.sh undo    --dir D --context SITE_A|SITE_B
#
# Exit codes are the installer's: 0 done, 1 refused or failed, 75 not there yet, run it again.
#
# GOOD   verify ends with "GOOD: every account, chat and key of site A is on site B".
# STOP   any line with a cross, or exit 1. Nothing in use has been changed by record, fetch
#        or restore. What changes site B is the commit.
# UNDO   on site B: revert that commit, wait until it is applied, then `undo`, which drops the
#        restored databases if nothing uses them. On site A: `undo` deletes the test key.
#
# D holds bundles, digests of names and passwords, and one working gateway key: the script
# keeps it private (0700). Delete it when you are done.
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=../../install/step-lib.sh disable=SC1091
. "$ROOT/install/step-lib.sh"

AI=tockmox-ai; ID=tockmox-authentik
CONSOLE=tockmox-ai-open-webui-0; GATEWAY=deploy/tockmox-ai-litellm
DIR=""; IDENTITY=""; ENDPOINT=""; BUCKET=""; PREFIX=""; REGION="us-east-1"; CREDENTIALS=""

usage() { sed -n '4,29p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; common_usage; }
case "${1:-}" in
  record|fetch|restore|verify|undo) STAGE=$1; shift ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 1 ;;
esac
step_begin "site-restore $STAGE"
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --dir) DIR="${2:?--dir needs a directory}"; shift 2 ;;
    --identity) IDENTITY="${2:?--identity needs a file}"; shift 2 ;;
    --endpoint) ENDPOINT="${2:?--endpoint needs an address}"; shift 2 ;;
    --bucket) BUCKET="${2:?--bucket needs a name}"; shift 2 ;;
    --prefix) PREFIX="${2:?--prefix needs a path}"; shift 2 ;;
    --region) REGION="${2:?--region needs a name}"; shift 2 ;;
    --credentials) CREDENTIALS="${2:?--credentials needs a file}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) refuse "unknown argument: $1" ;;
  esac
done
[[ -n "$DIR" ]] || refuse "--dir is missing"
umask 077
mkdir -p "$DIR"; chmod 700 "$DIR"

# sql NAMESPACE CLUSTER DATABASE QUERY: read from the primary.
sql() {
  local pod
  pod="$(k -n "$1" get cluster.postgresql.cnpg.io "$2" -o jsonpath='{.status.currentPrimary}')" && [[ -n "$pod" ]] || return 1
  k -n "$1" exec "$pod" -c postgres -- psql -X -A -t -v ON_ERROR_STOP=1 -U postgres -d "$3" -c "$4"
}
app_database() {  # NAMESPACE CLUSTER OWNER -> the database that application is connected to now
  sql "$1" "$2" postgres "SELECT datname FROM pg_stat_activity WHERE usename = '$3' GROUP BY 1 ORDER BY count(*) DESC LIMIT 1"
}

# facts FOLDER: one line for each key, account and chat. Digests, so no name or hash of a
# password is written down as it is. An account's line covers its name and its password.
facts() {
  local gw id
  mkdir -p "$1"
  gw="$(app_database "$AI" tockmox-litellm-db litellm)" || return 1
  id="$(app_database "$ID" tockmox-authentik-db authentik)" || return 1
  [[ -n "$gw" && -n "$id" ]] || return 1
  printf '%s\n' "$gw" > "$1/gateway.database"; printf '%s\n' "$id" > "$1/signin.database"
  sql "$AI" tockmox-litellm-db "$gw" 'SELECT md5(token) FROM "LiteLLM_VerificationToken"' > "$1/keys" || return 1
  sql "$ID" tockmox-authentik-db "$id" "SELECT md5(username || ':' || password) FROM authentik_core_user" > "$1/accounts" || return 1
  k -n "$AI" exec "$CONSOLE" -c open-webui -- python3 -c '
import hashlib, os, sqlite3
db = sqlite3.connect("file:%s/webui.db?mode=ro" % (os.environ.get("DATA_DIR") or "/app/backend/data"), uri=True)
for table, columns in (("user", "id, email"), ("chat", "id, user_id, title")):
    for row in db.execute("SELECT %s FROM \"%s\"" % (columns, table)):
        print(table, hashlib.md5(repr(row).encode()).hexdigest())
' > "$1/console" || return 1
  awk '$1=="chat"' "$1/console" > "$1/chats"; awk '$1=="user"' "$1/console" > "$1/people"; rm "$1/console"
  for f in keys accounts chats people; do LC_ALL=C sort -o "$1/$f" "$1/$f"; done
}
count() { wc -l < "$1" | tr -d ' '; }

# gateway CODE [stdin]: Python in the gateway's own pod, which has the admin key in its environment.
gateway() { k -n "$AI" exec -i "$GATEWAY" -c litellm -- python3 -c "$1"; }
MAKE_KEY='
import json, os, sys, urllib.request
def ask(path, body=None):
    r = urllib.request.Request("http://127.0.0.1:4000" + path, json.dumps(body).encode() if body else None,
        {"Authorization": "Bearer " + os.environ["PROXY_MASTER_KEY"], "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=60))
models = [m["id"] for m in ask("/v1/models")["data"]][:1]
if not models: sys.exit("the gateway has no model, so a key cannot be made for one")
print(ask("/key/generate", {"key_alias": sys.stdin.read().strip(), "models": models, "duration": "14d", "max_budget": 0.01,
    "object_permission": {"mcp_servers": ["no-mcp-servers"]}})["key"])
'
TRY_KEY='
import sys, urllib.error, urllib.request
try:
    print(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:4000/v1/models", headers={"Authorization": "Bearer " + sys.stdin.read().strip()}), timeout=60).status)
except urllib.error.HTTPError as e: print(e.code)
'
DROP_KEY='
import json, os, sys, urllib.request
urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:4000/key/delete", json.dumps({"keys": [sys.stdin.read().strip()]}).encode(),
    {"Authorization": "Bearer " + os.environ["PROXY_MASTER_KEY"], "Content-Type": "application/json"}), timeout=60)
print("deleted")
'

export_now() {  # chats|databases: runs that export and adds the names it stored to D/names
  local job end state log
  job="$1-export-$(date +%s)"
  k -n "$AI" create job "$job" --from="cronjob/tockmox-$1-export" >/dev/null || fail "the $1 export is not turned on here" "docs/operations/backup-restore.md, \"Copy the chats off the cluster\""
  step running "$1" "running $job"
  end=$(( $(date +%s) + 1800 ))
  while :; do
    state="$(k -n "$AI" get job "$job" -o jsonpath='{range .status.conditions[?(@.status=="True")]}{.type} {end}')" || state=""
    case " $state" in
      *" Complete "*) break ;;
      *" Failed "*) k -n "$AI" logs "job/$job" --all-containers --tail=30 >&2 || true; fail "the $1 export failed" ;;
    esac
    [[ $(date +%s) -lt $end ]] || fail "the $1 export did not finish in 30 minutes"
    sleep 5
  done
  log="$(k -n "$AI" logs "job/$job" --all-containers)"
  printf '%s\n' "$log" | grep -oE '(chats|gateway|signin)-[0-9]{8}T[0-9]{6}Z\.tar\.gz(\.age)?' | sort -u >> "$DIR/names" \
    || fail "the $1 export finished and its log names no bundle"
  step ok "$1" "the $1 export is stored"
}

pair() {  # KIND: sets BUNDLE and MANIFEST
  local name
  name="$(grep "^$1-" "$DIR/names" | tail -n 1)" || true
  BUNDLE="$DIR/$name"; MANIFEST="$DIR/${name%%.tar.gz*}.manifest.json"
  [[ -n "$name" && -f "$BUNDLE" && -f "$MANIFEST" ]] || refuse "the $1 bundle is not in $DIR" "run fetch first"
}

case "$STAGE" in
record)
  name_cluster; confirm_cluster
  [[ ! -e "$DIR/server" ]] || refuse "$DIR already holds a record" "name an empty directory"
  if $DRY_RUN; then finish ok "would make one key, read the facts and run both exports on $CONTEXT"; fi
  STEP_NOW=key
  # A record that does not finish takes its test key away again.
  step_cleanup() { [[ -s "$DIR/server" || ! -s "$DIR/key" ]] || { gateway "$DROP_KEY" < "$DIR/key" >/dev/null && rm "$DIR/key"; }; }
  printf 'site-restore-proof-%s' "$(date +%s)" | gateway "$MAKE_KEY" > "$DIR/key" || fail "could not make a test key"
  [[ "$(gateway "$TRY_KEY" < "$DIR/key")" == 200 ]] || fail "the gateway does not accept the key it just made"
  step ok key "one test key, for one model, with a budget of one cent and 14 days to live"
  STEP_NOW=facts
  facts "$DIR/a" || fail "could not read the keys, accounts and chats"
  [[ -s "$DIR/a/chats" && -s "$DIR/a/people" && -s "$DIR/a/accounts" ]] || fail "site A has no chat or no account, so it would prove nothing" "sign in once, and have one chat"
  step ok facts "$(count "$DIR/a/accounts") accounts, $(count "$DIR/a/people") people in the console, $(count "$DIR/a/chats") chats, $(count "$DIR/a/keys") keys"
  : > "$DIR/names"
  export_now databases; export_now chats
  printf '%s\n' "$SERVER" > "$DIR/server"
  finish ok "site A is recorded and exported" "next: fetch" ;;

fetch)
  STEP_NOW=fetch
  [[ -n "$ENDPOINT" && -n "$BUCKET" && -r "$CREDENTIALS" ]] || refuse "--endpoint, --bucket and --credentials (two lines: the key's ID, then its secret) are needed"
  [[ -s "$DIR/names" ]] || refuse "$DIR holds no record" "run record first"
  while read -r name; do
    folder=databases; [[ "$name" == chats-* ]] && folder=chats
    for f in "$name" "${name%%.tar.gz*}.manifest.json"; do
      printf 'user = "%s:%s"\n' "$(sed -n 1p "$CREDENTIALS")" "$(sed -n 2p "$CREDENTIALS")" \
        | curl -fsS -K - --aws-sigv4 "aws:amz:$REGION:s3" -o "$DIR/$f" "$ENDPOINT/$BUCKET/${PREFIX:+$PREFIX/}$folder/$f" || fail "could not fetch $f"
    done
    step ok fetch "$name"
  done < "$DIR/names"
  finish ok "every bundle is here" "next: restore, on site B" ;;

restore)
  name_cluster
  [[ -s "$DIR/server" ]] || refuse "$DIR holds no finished record" "run record first"
  [[ "$SERVER" != "$(cat "$DIR/server")" ]] || refuse "this is site A. The proof is that another cluster can take over" "name site B with --context"
  confirm_cluster
  id_flag=(); [[ -z "$IDENTITY" ]] || id_flag=(--identity "$IDENTITY")
  STEP_NOW=check
  for kind in gateway signin chats; do
    pair "$kind"; tool=restore-databases.py; [[ $kind == chats ]] && tool=restore-chats.py
    python3 "$ROOT/install/$tool" --bundle "$BUNDLE" --manifest "$MANIFEST" ${id_flag[@]+"${id_flag[@]}"} --check >&2 || fail "the $kind bundle is not good" "nothing was changed"
  done
  step ok check "the three bundles open, and every file in them is the one its manifest names"
  if $DRY_RUN; then finish ok "would restore beside what runs on $CONTEXT"; fi
  : > "$DIR/commit.new"
  for kind in gateway signin chats; do
    STEP_NOW=$kind; pair "$kind"; tool=restore-databases.py; [[ $kind == chats ]] && tool=restore-chats.py
    python3 "$ROOT/install/$tool" --bundle "$BUNDLE" --manifest "$MANIFEST" ${id_flag[@]+"${id_flag[@]}"} --context "$CONTEXT" --yes > "$DIR/$kind.said" \
      || { cat "$DIR/$kind.said" >&2; fail "the $kind restore stopped. Site B still runs on what it had"; }
    cat "$DIR/$kind.said" >&2
    printf '# ---- %s\n' "$kind" >> "$DIR/commit.new"
    # The blocks the tool printed: from the first line that names a file or a top-level key.
    awk '/^(# site\/values|open-webui:|litellm:|authentik:)/ {on=1} /^The database / {on=0} on' "$DIR/$kind.said" >> "$DIR/commit.new"
    sed -n 's/^restore databases: \([a-z0-9_]*\) holds the copy.*/\1/p' "$DIR/$kind.said" > "$DIR/$kind.new"
    step ok "$kind" "restored beside what is in use"
  done
  mv "$DIR/commit.new" "$DIR/commit.txt"
  printf '%s\n' "$SERVER" > "$DIR/server-b"
  finish ok "restored on site B. Nothing is in use yet" "next: commit $DIR/commit.txt to site B's repository, wait until it is applied, then verify" ;;

verify)
  name_cluster
  [[ -s "$DIR/server-b" && "$SERVER" == "$(cat "$DIR/server-b")" ]] || refuse "this is not the cluster that restore ran on"
  STEP_NOW=applied
  facts "$DIR/b" || finish waiting "site B's databases or console do not answer yet" "run this again in a minute"
  for kind in gateway signin; do
    [[ "$(cat "$DIR/b/$kind.database")" == "$(cat "$DIR/$kind.new")" ]] \
      || finish waiting "the $kind application is on $(cat "$DIR/b/$kind.database"), not on the restored $(cat "$DIR/$kind.new")" "has the commit been applied? Run this again in a minute"
  done
  step ok applied "both applications are on the restored databases"
  bad=0
  for f in accounts people chats keys; do
    STEP_NOW=$f
    missing="$(LC_ALL=C comm -23 "$DIR/a/$f" "$DIR/b/$f" | wc -l | tr -d ' ')"
    if [[ "$missing" == 0 ]]; then step ok "$f" "$(count "$DIR/a/$f") of $(count "$DIR/a/$f") $f of site A are here"
    else step failed "$f" "$missing of $(count "$DIR/a/$f") $f of site A are missing or changed"; bad=1; fi
  done
  STEP_NOW=key
  good="$(gateway "$TRY_KEY" < "$DIR/key")" || good=none
  none="$(printf 'sk-a-key-nobody-made' | gateway "$TRY_KEY")" || none=none
  if [[ "$good" == 200 && "$none" != 200 ]]; then step ok key "the key made on site A works here, and a made-up one is refused ($none)"
  else step failed key "the key made on site A was answered with $good, and a made-up one with $none"; bad=1; fi
  # The console has a key of its own, which a Job of site B made in the database site B started with.
  STEP_NOW=consolekey
  own="$(k -n "$AI" exec "$CONSOLE" -c open-webui -- python3 -c '
import os, urllib.error, urllib.request
r = urllib.request.Request(os.environ["OPENAI_API_BASE_URL"].rstrip("/") + "/models", headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})
try: print(urllib.request.urlopen(r, timeout=60).status)
except urllib.error.HTTPError as e: print(e.code)
')" || own=none
  if [[ "$own" == 200 ]]; then step ok consolekey "the console's own key works"
  else step failed consolekey "the console's own key was answered with $own" "delete the Job that makes it: docs/operations/backup-restore.md, \"Restore a whole site from an export\""; bad=1; fi
  STEP_NOW=compare
  [[ $bad == 0 ]] || fail "site B does not have all of site A"
  finish ok "GOOD: every account, chat and key of site A is on site B" "sign in to site B's console with an account of site A, and open a chat: no script can do that for you" ;;

undo)
  name_cluster; confirm_cluster
  if [[ -s "$DIR/server" && "$SERVER" == "$(cat "$DIR/server")" ]]; then
    STEP_NOW=key
    gateway "$DROP_KEY" < "$DIR/key" >/dev/null || fail "could not delete the test key. It ends by itself 14 days after it was made"
    finish ok "the test key is deleted on site A"
  fi
  [[ -s "$DIR/server-b" && "$SERVER" == "$(cat "$DIR/server-b")" ]] || refuse "this is neither of the two clusters in $DIR"
  for kind in gateway signin; do
    STEP_NOW=$kind; ns=$AI; cluster=tockmox-litellm-db
    [[ $kind == gateway ]] || { ns=$ID; cluster=tockmox-authentik-db; }
    name="$(cat "$DIR/$kind.new")"
    # Only a name restore-databases.py makes, and without FORCE: PostgreSQL refuses while it is in use.
    [[ "$name" =~ ^[a-z][a-z0-9_]*_r[0-9]{8}t[0-9]{6}z$ ]] || refuse "'$name' is not a restored database"
    sql "$ns" "$cluster" postgres "DROP DATABASE IF EXISTS \"$name\"" >/dev/null || fail "$name is still in use" "revert the commit, wait until it is applied, then run this again"
    step ok "$kind" "$name is dropped"
  done
  finish ok "the restored databases are gone from site B" "the chats' copy stays in pre-upgrade/ on the console's volume until you delete it" ;;
esac
