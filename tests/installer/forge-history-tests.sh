#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Groups H1-H9: install/forge-history.py reads a REAL dump,
# made by install/forge-offsite-copy.sh TASK=dump against lib/forge-stub.py in git mode and
# read back from the pushed forge-dump branch. Each red case mutates a copy of the good dump,
# so each proves its check can go red. H7-H9 restore that dump into the stub forge.

HF="$REPO_ROOT/install/forge-history.py"

# hf_check DIR: the check's output (stdout and stderr) and "rc=<exit>"
hf_check() { python3 "$HF" check "$1" 2>&1; echo "rc=$?"; }
# hf_lines DIR: per PR line: number, title, whether it names the approver and the path
hf_lines() {
  python3 "$HF" issues "$1" | python3 -c '
import json, sys
for l in sys.stdin:
    o = json.loads(l)
    print(o["number"], o["title"], "approver" in o["body"], "a.yaml" in o["body"])'
}

path_begin "H0" "a real dump is made and read back from the remote's forge-dump branch"
dp_start h
dp_run TASK=dump MODE=git GIT_REMOTE_URL="http://127.0.0.1:$DP_PORT/remote/site.git"
HG="$D/good"; mkdir -p "$HG"
(PATH="$DP_PATH" git -C "$D/root/remote/site.git" archive forge-dump dump | tar -x -C "$HG")
HG="$HG/dump"
dp_stop
assert_artifact "the dump job exited 0 and the dump has a manifest" \
  "echo $DP_STATUS; test -f '$HG/MANIFEST' && echo yes || echo no" "$(printf '0\nyes')"

path_begin "H1" "check on a real dump prints the counts line and exits 0"
assert_artifact "the counts line and rc=0" \
  "hf_check '$HG' | sed 's/^dump [0-9TZ]* /dump /'" \
  "$(printf 'dump of tockmox/site: 3 pull requests, 3 reviews, 3 review comments, 3 issue comments\nrc=0')"

path_begin "H2" "issues emits one line per PR, ascending, naming reviewers and paths"
assert_artifact "three lines, titles Restored: #n, approver and a.yaml in each body" \
  "hf_lines '$HG'" \
  "$(printf '1 Restored: #1 change 1 True True\n2 Restored: #2 change 2 True True\n3 Restored: #3 change 3 True True')"

path_begin "H3" "a changed pull-requests count in the MANIFEST makes check exit 1 naming the count"
cp -R "$HG" "$D/m3"
sed 's/^pull-requests 3/pull-requests 4/' "$HG/MANIFEST" > "$D/m3/MANIFEST"
assert_artifact "exit 1 and the message names pull-requests" \
  "hf_check '$D/m3' | sed -n '/pull-requests/p;/^rc=/p' | tr '\n' '|'" \
  "forge-history: MANIFEST says pull-requests 4, but 3 were read|rc=1|"

path_begin "H4" "a v2 MANIFEST first line makes check exit 1"
cp -R "$HG" "$D/m4"
sed '1s/.*/format tockmox-forge-dump v2/' "$HG/MANIFEST" > "$D/m4/MANIFEST"
assert_artifact "exit 1 and the message names the v1 format" \
  "hf_check '$D/m4' | grep -E 'v1|^rc=' | tr '\n' '|'" \
  'forge-history: MANIFEST first line is not "format tockmox-forge-dump v1"|rc=1|'

path_begin "H5" "a truncated review-comments file makes check exit 1"
cp -R "$HG" "$D/m5"
head -c 20 "$HG/review-comments-1-10.json" > "$D/m5/review-comments-1-10.json"
assert_artifact "exit 1 and the message names the file" \
  "hf_check '$D/m5' | sed -n 's/^\(forge-history: review-comments-1-10.json\).*/\1/p;/^rc=/p' | tr '\n' '|'" \
  "forge-history: review-comments-1-10.json|rc=1|"

path_begin "H6" "a 70000-character PR body is cut with the note"
cp -R "$HG" "$D/m6"
python3 - "$D/m6/pulls-1.json" <<'PYEOF'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d[0]["body"] = "x" * 70000
json.dump(d, open(p, "w"))
PYEOF
hf_cut() {
  # The reader takes the first line and then reads to the end. A reader that leaves after one line (head -n 1)
  # can close the pipe while forge-history is still writing: the writer dies of a broken pipe, pipefail fails
  # the assertion, and the answer printed was right. Seen about one run in six.
  python3 "$HF" issues "$D/m6" | python3 -c '
import json, sys
b = json.loads(sys.stdin.readline())["body"]
sys.stdin.read()
print("x" * 60000 in b, "x" * 60001 in b, ("x" * 60000 + "\n\n_(cut: the full text is in the forge dump)_\n") in b)'
}
assert_artifact "60000 kept, not 60001, and the note follows the cut description" \
  "hf_cut" "True False True"

# hf_restore: restore the good dump into the running stub; prints its summary line and rc
hf_restore() { printf 'admin:pw\n' | python3 "$HF" restore "$HG" --api "http://127.0.0.1:$DP_PORT/api/v1" --repo tockmox/site 2>&1; echo "rc=$?"; }
# hf_issues: what the stub now holds: per issue, its number, state, label and title
hf_issues() {
  python3 -c '
import json, sys
st = json.load(open(sys.argv[1]))
for i in st["issues"]:
    print(i["number"], i["state"], ",".join(l["name"] for l in i["labels"]), i["title"])' "$D/root/issues.json"
}

path_begin "H7" "restore posts one closed issue per pull request, labelled restored-from-dump"
dp_start h7
assert_artifact "the summary names three restored and none failed" \
  "hf_restore | sed 's/ from the forge dump of .*//'" \
  "$(printf '3 pull requests restored as closed issues (0 already present, 0 failed)\nrc=0')"
assert_artifact "the forge holds three closed, labelled issues" \
  "hf_issues" \
  "$(printf '1 closed restored-from-dump Restored: #1 change 1\n2 closed restored-from-dump Restored: #2 change 2\n3 closed restored-from-dump Restored: #3 change 3')"

path_begin "H8" "a second restore creates nothing twice"
assert_artifact "the summary names three already present" \
  "hf_restore | sed 's/ from the forge dump of .*//'" \
  "$(printf '0 pull requests restored as closed issues (3 already present, 0 failed)\nrc=0')"
assert_artifact "still three issues on the forge" "hf_issues | wc -l | tr -d ' '" "3"

path_begin "H9" "restore refuses a credential that is not user:password on stdin"
assert_artifact "exit 2 and the message says where the credential goes" \
  "printf 'nocolon\n' | python3 '$HF' restore '$HG' --api 'http://127.0.0.1:$DP_PORT/api/v1' --repo tockmox/site 2>&1; echo rc=\$?" \
  "$(printf 'forge-history: restore reads user:password from the first line of stdin\nrc=2')"
dp_stop

# ---- a second repair keeps the history (H10-H15). A repaired forge has no pull requests (PRS=0): its
# history is the closed issues, so the next dump must carry them.

# hr_dump: dump the running stub to its git remote and unpack what was pushed into $D/next/dump
hr_dump() {
  dp_run TASK=dump MODE=git GIT_REMOTE_URL="http://127.0.0.1:$DP_PORT/remote/site.git"
  mkdir -p "$D/next"
  PATH="$DP_PATH" git -C "$D/root/remote/site.git" archive forge-dump dump 2>/dev/null | tar -x -C "$D/next" 2>/dev/null || true
}
# hr_restore DIR: restore the dump in DIR into the running stub
hr_restore() { printf 'admin:pw\n' | python3 "$HF" restore "$1" --api "http://127.0.0.1:$DP_PORT/api/v1" --repo tockmox/site 2>&1; echo "rc=$?"; }
# hr_bodies: one hash over the title and the body of every issue the stub holds
hr_bodies() { python3 -c '
import hashlib, json, sys
print(hashlib.sha256(json.dumps([(i["title"], i["body"]) for i in json.load(open(sys.argv[1]))["issues"]]).encode()).hexdigest())' "$1"; }

path_begin "H10" "the dump taken right after a repair carries the restored history"
dp_start h10 PRS=0
hr_restore "$HG" >/dev/null
hr_dump
FIRST="$D/root/issues.json"; HN="$D/next/dump"
assert_artifact "the job exits 0 and says what it carries" \
  "echo $DP_STATUS; sed 's/, to .*//' '$D/out/stdout'" \
  "$(printf '0\ndumped: 0 pull requests, 0 reviews, 0 review comments, 0 issue comments, 3 restored changes')"
assert_artifact "the manifest counts them, and check reads the dump whole" \
  "grep '^restored-issues' '$HN/MANIFEST'; hf_check '$HN' | sed 's/^dump [0-9TZ]* /dump /'" \
  "$(printf 'restored-issues 3\ndump of tockmox/site: 0 pull requests, 0 reviews, 0 review comments, 0 issue comments, 3 restored changes\nrc=0')"
dp_stop

path_begin "H11" "a second repair from that dump brings back the same history, word for word"
dp_start h11 PRS=0
assert_artifact "three restored, none failed" \
  "hr_restore '$HN' | sed 's/ from the forge dump of .*//'" \
  "$(printf '3 pull requests restored as closed issues (0 already present, 0 failed)\nrc=0')"
assert_artifact "three closed, labelled issues with their old titles" \
  "hf_issues" \
  "$(printf '1 closed restored-from-dump Restored: #1 change 1\n2 closed restored-from-dump Restored: #2 change 2\n3 closed restored-from-dump Restored: #3 change 3')"
assert_artifact "titles and bodies are the ones of the first repair" \
  "[ \"\$(hr_bodies '$FIRST')\" = \"\$(hr_bodies '$D/root/issues.json')\" ] && echo same || echo DIFFERENT" "same"
assert_artifact "a rerun creates nothing twice" \
  "hr_restore '$HN' | sed 's/ from the forge dump of .*//'; hf_issues | wc -l | tr -d ' '" \
  "$(printf '0 pull requests restored as closed issues (3 already present, 0 failed)\nrc=0\n3')"
dp_stop

path_begin "H12" "changes made after a repair and the history from before it come back together"
dp_start h12 PRS=1
hr_restore "$HG" >/dev/null
python3 - "$D/root/issues.json" <<'PYEOF'
import json, sys
st = json.load(open(sys.argv[1]))
for i in st["issues"]:  # as on a real forge: the pull request made after the repair takes the next number
    i["number"] += 10
    i["html_url"] = "http://forge/tockmox/site/issues/%d" % i["number"]
st["issues"][1]["title"] = "Restored: #1 change 1"  # an old change with the number and the title of the new one
json.dump(st, open(sys.argv[1], "w"))
PYEOF
hr_dump
HB="$D/next/dump"
dp_stop
dp_start h12b PRS=0
assert_artifact "four are restored: three old, and the new one although an old one has its title" \
  "hr_restore '$HB' | sed 's/ from the forge dump of .*//'; hf_issues | cut -d' ' -f4-" \
  "$(printf '4 pull requests restored as closed issues (0 already present, 0 failed)\nrc=0\nRestored: #1 change 1\nRestored: #1 change 1\nRestored: #3 change 3\nRestored: #1 change 1')"
dp_stop

path_begin "H13" "restored changes that the dump cannot read stop it, and the last good dump stays the latest"
dp_start h13 PRS=0
hr_restore "$HG" >/dev/null
# shellcheck disable=SC2046
dp_run TASK=dump $(dp_bucket)
good="$(dp_pointer_field dump)"
sleep 1
touch "$D/root/hide-issues"
# shellcheck disable=SC2046
dp_run TASK=dump $(dp_bucket)
assert_artifact "refused reading: the job fails and the pointer still names the good dump" \
  "echo $DP_STATUS; [ -n '$good' ] && [ \"\$(dp_pointer_field dump)\" = '$good' ] && echo kept || echo REPLACED" "$(printf '1\nkept')"
assert_artifact "... and the message names the status and the command that helps" \
  "grep -c 'HTTP 404.*run bootstrap-forge again' '$D/out/stderr'" "1"
rm "$D/root/hide-issues"
python3 -c 'import json,sys; p=sys.argv[1]; st=json.load(open(p)); st["issues"]=[]; json.dump(st,open(p,"w"))' "$D/root/issues.json"
# shellcheck disable=SC2046
dp_run TASK=dump $(dp_bucket)
assert_artifact "the label with no issue: the job fails, says so, and the pointer still names the good dump" \
  "echo $DP_STATUS; grep -c 'restored-from-dump' '$D/out/stderr'; [ \"\$(dp_pointer_field dump)\" = '$good' ] && echo kept || echo REPLACED" "$(printf '1\n1\nkept')"
dp_stop

path_begin "H14" "a forge that was never repaired: its ordinary issues stay out of the dump"
dp_start h14
printf '{"labels":[{"id":1,"name":"bug"}],"issues":[{"html_url":"http://forge/tockmox/site/issues/9","number":9,"title":"mine","body":"","state":"open","labels":[]}]}' > "$D/root/issues.json"
hr_dump
assert_artifact "the job exits 0, the manifest counts no restored change, and no issue is stored" \
  "echo $DP_STATUS; grep '^restored-issues' '$D/next/dump/MANIFEST'; ls '$D/next/dump' | grep -c '^restored-' || true" "$(printf '0\nrestored-issues 0\n0')"
dp_stop

path_begin "H15" "a dump that lost a page of restored changes, or its count, is refused"
cp -R "$HN" "$WORK/dump/m15"
rm -f "$WORK/dump/m15/restored-issues-1.json"
assert_artifact "a lost page: exit 1 naming the count" \
  "hf_check '$WORK/dump/m15' | tr '\n' '|'" "forge-history: MANIFEST says restored-issues 3, but 0 were read|rc=1|"
cp "$HN/restored-issues-1.json" "$WORK/dump/m15/" 2>/dev/null || true
sed '/^restored-issues/d' "$HN/MANIFEST" > "$WORK/dump/m15/MANIFEST"
assert_artifact "a lost count: exit 1 naming it" \
  "hf_check '$WORK/dump/m15' | tr '\n' '|'" "forge-history: MANIFEST says restored-issues (nothing), but 3 were read|rc=1|"
cp -R "$HG" "$WORK/dump/m15b"
sed '/^restored-issues/d' "$HG/MANIFEST" > "$WORK/dump/m15b/MANIFEST"
assert_artifact "a dump made before this change has neither, and still reads whole" \
  "hf_check '$WORK/dump/m15b' | sed 's/^dump [0-9TZ]* /dump /'" \
  "$(printf 'dump of tockmox/site: 3 pull requests, 3 reviews, 3 review comments, 3 issue comments\nrc=0')"
