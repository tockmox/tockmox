#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# train-morning.sh ... the morning after the overnight train produced a release
# candidate: bind the maintainer's signature to exactly what was tested, in one run.
#
#   tools/train-morning.sh SPEC          REPORT ONLY (default): run every check, print every
#                                        command it would run with its values resolved, change nothing
#   tools/train-morning.sh SPEC --go     do it
#   tools/train-morning.sh --selftest    prove each refusal in throwaway repos under /tmp/pt-morning
#
# WHY. A patch release was about seventeen relayed actions: read the packet, find
# the SHA, merge the template re-pin, fast-forward, tag, sign, checksum, upload,
# each one a place to copy the wrong value or do the steps in the wrong order.
# The overnight train (a bot) builds and proves the candidate on a train/X.Y.Z
# branch; it holds no key and cannot push main, release-* or a tag. Everything
# that needs the maintainer's signature happens here, once, in a fixed order.
#
# SAFETY CONTRACT.
#   - The candidate SHA comes from THIS machine's git (origin/TRAIN_BRANCH after a
#     fetch), never from the packet. It must equal head_sha in the lab witness, which
#     the train cannot write and nobody assembles by hand: the lab stage writes it into
#     its own record for the run, and this script reads it by run name (WITNESS_RUN)
#     from STAGE_REPORTS, a clone of the repo the stage lands its records in. The record
#     must be on origin's STAGE_REPORTS_BRANCH, created by one commit that adds only it
#     and names STAGE_SUBMITTER (the stage's caller) as its submitter, never edited after,
#     and hold exactly one ```json lab-witness block whose run and outcome agree with
#     the record's heading. The outcome must be READY; NOT READY, a missing or an empty
#     outcome stop the run. A spec that names a hand-made WITNESS file is refused.
#   - origin/REL_BRANCH must be an ancestor of the SHA: the fast-forward is a plain
#     push, never --force, and git refuses anything else.
#   - The diff origin/REL_BRANCH..SHA may touch none of FORBIDDEN (below): the trust
#     root, the security contact, the verification page, the workflows, the Renovate
#     config and the release tools. A train that edits those is not a patch.
#   - The required workflows (REQUIRED) must have a green run on that exact SHA, and
#     any OPTIONAL one that ran must be green.
#   - check-all is evidence too. When the SHA's tree holds .github/workflows/check-all.yaml
#     (0.9 on), check-all joins REQUIRED. A line without it (release-0.8) has no check-all
#     run to read, so the spec must name CHECK_ALL_RESULTS: the results file of
#     `tools/check-all.sh --strict` run on the train head. Its .meta.json beside it must
#     name the SHA, a clean checkout and a full run (no --changed-from, no --shard), and
#     every row must be a pass: a skip, a timeout, an unselected gate or a failure stops
#     the run (RELEASING.md: a SKIP is not green). A results file named on a 0.9 line is
#     read the same way.
#   - The tag may not already exist on another commit; SIGNING_KEY must be the key
#     .gitsigners (at the SHA) vouches for, checked BEFORE anything is signed.
#   - Order (council ruling): verify, merge the template re-pin, fast-forward, tag,
#     sign the gate report and write SHA256SUMS, publish with --verify-tag. The
#     re-pin merges before the tag because release-tag.yaml goes red otherwise;
#     the Release is created last and with --verify-tag so GitHub can never create
#     an unsigned tag on our behalf.
#   - After the Release is published the morning reads it back before it says DONE: it
#     waits for every asset (on 0.9, release-assets.yaml's three), downloads them, and
#     checks that SHA256SUMS verifies the archive, the archive is git archive of the SHA
#     (its embedded commit id and its files), the gate report's signature verifies, the
#     attached images.txt is the tag's, and on 0.9 that the provenance bundle verifies with
#     `gh attestation verify`. Any miss stops the run with the Release named as unverified.
#   - Report-only is the default. The checks run for real (they only read); every
#     mutation is printed as "would run: $ ..." and skipped. --go runs them in that
#     order, stopping at the first failure.
# THE ARCHIVE AND SHA256SUMS. When the candidate's tree holds
# .github/workflows/release-assets.yaml, that workflow builds both from the tag
# after the Release is published, with signed build provenance (RELEASING.md,
# Checksums), and this script builds neither: it attaches only the gate report
# and its signature. A release line without that file (release-0.8) builds them
# here as before; the workflow cannot run for it, because a release event runs
# the workflow as it is at the tagged commit.
# IMAGES.TXT. Every Release attaches images.txt from the SHA: the air-gap mirror list
# RELEASING.md promises, which release-assets.yaml does not build. verify refuses a
# candidate without one; publish writes it to DIST_DIR just before the Release is
# created, or before a Release that lacks it gets it uploaded.
# RESUMABLE. Rerun with the same SPEC after a stop. A step whose end state already
# holds (branch at the SHA, tag on the SHA and verified, .sig that verifies,
# SHA256SUMS that checks, Release with every asset) is skipped with a message.
#
# SPEC is a bash file of assignments. Paths are absolute.
#   REPO             clone of the product repo        default $HOME/src/tockmox-oss
#   GH_REPO          owner/repo on GitHub             default tockmox/tockmox
#   REL_BRANCH       release-0.8
#   TRAIN_BRANCH     train/0.8.2
#   TAG              v0.8.2, or an rc: v0.8.2-rc1 (the Release is created with --prerelease)
#   WITNESS_RUN      the lab stage's run name for this candidate (its record is <STAGE_REPORTS_DIR>/<run>.md)
#   STAGE_REPORTS    a clone of the repo the lab stage lands its run records in (it is fetched, never written)
#   STAGE_SUBMITTER  the stage's caller, as the record's commit names it (a "Submitted-by: ..." line)
#   STAGE_REPORTS_DIR     where the records live in that repo               default qa/stage-runs
#   STAGE_REPORTS_BRANCH  the branch the records merge to                   default main
#   TEMPLATE_PIN_PR  number of the re-pin PR in TEMPLATE_REPO (default tockmox/tockmox-site-template)
#   GATE_REPORT      the drafted GATE-REPORT-vX.Y.Z.md
#   SIGNING_KEY      private half of the tag key; its public half must be in .gitsigners
#   RELEASE_NOTES    the drafted Release body (the CHANGELOG section)
#   ANNOUNCE         optional: a Discussions category; adds --discussion-category
#   DIST_DIR         where the archive and SHA256SUMS go  default <spec dir>/dist-TAG
#   TRAIN_LOG        the one-line log                      default $HOME/src/_train-log.txt
#   CHECK_ALL_RESULTS  results file of `tools/check-all.sh --strict` on the train head
#                    (its .meta.json beside it); required when the SHA has no check-all.yaml
#   ASSETS_WAIT      seconds to wait for the Release's assets after publish   default 600
#   ASSETS_POLL      seconds between looks                                     default 15
#
# ON THE CI EVIDENCE. ci.yaml runs on pull_request and on pushes to main and
# release-*; a push to train/** starts nothing. The runs on the SHA therefore come
# from the train's PR against REL_BRANCH. Because the fast-forward is a fast-forward,
# the synthetic merge commit a pull_request run tests has the SHA's tree, and the
# push to REL_BRANCH in step 3 starts the push-event runs on the SHA itself; the
# event of each run is printed so the gate report can say which it was.
#
# Requires git 2.34+, gh 2.49+ (authenticated; `gh attestation`), ssh-keygen, python3, tar,
# gzip, sha256sum or shasum.
# macOS bash 3.2 clean: no associative arrays, no mapfile.
set -euo pipefail

# The paths a train may not touch. A hit anywhere in origin/REL_BRANCH..SHA stops
# the run before anything is merged, pushed or signed. ** matches any depth.
FORBIDDEN=(
  ".gitsigners"
  "SECURITY.md"
  "docs/**/verify.md"
  ".github/**"
  "renovate.json5"
  "tools/release-preflight.sh"
  "tools/train-morning.sh"
  "tools/site-pin-at-tag.sh"
)

SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
# vX.Y.Z (a final) or vX.Y.Z-rcN (a release candidate, N from 1, published as a pre-release)
TAG_RE='^v[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*(-rc[1-9][0-9]*)?$'

usage() { sed -n '7,10p' "$SELF" | sed 's/^# \{0,1\}//'; exit 2; }

say()  { printf '%s  %s\n' "$(date '+%H:%M:%S')" "$*"; }
stop() { echo; echo "STOP: $*" >&2; exit 1; }
q()    { printf '%q' "$1"; }
# act CMD-STRING: print the command with its values resolved; run it only under --go.
# Every mutation goes through here, so the report is the exact list of what --go does.
act() {
  ACTIONS=$((ACTIONS + 1))
  if [ "$GO" = 1 ]; then printf '    $ %s\n' "$*"; eval "$*"
  else printf '    would run: $ %s\n' "$*"; fi
}
sha256_tool() { if command -v sha256sum >/dev/null 2>&1; then echo "sha256sum"; else echo "shasum -a 256"; fi; }

# ---------------------------------------------------------------- spec
load_spec() {
  SPEC="$1"
  [ -f "$SPEC" ] || stop "no spec $SPEC"
  REPO="$HOME/src/tockmox-oss"; GH_REPO="tockmox/tockmox"
  TEMPLATE_REPO="tockmox/tockmox-site-template"
  REQUIRED="ci policy-gate"; OPTIONAL="executed-docs"
  TRAIN_LOG="$HOME/src/_train-log.txt"; ANNOUNCE=""; DIST_DIR=""
  REL_BRANCH=""; TRAIN_BRANCH=""; TAG=""; WITNESS=""; TEMPLATE_PIN_PR=""
  WITNESS_RUN=""; STAGE_REPORTS=""; STAGE_SUBMITTER=""
  STAGE_REPORTS_DIR="qa/stage-runs"; STAGE_REPORTS_BRANCH="main"
  GATE_REPORT=""; SIGNING_KEY=""; RELEASE_NOTES=""
  CHECK_ALL_RESULTS=""; ASSETS_WAIT=600; ASSETS_POLL=15
  # shellcheck disable=SC1090
  . "$SPEC"
  [ -z "$WITNESS" ] || stop "spec names WITNESS ($WITNESS), a witness file made outside the lab. The witness is read from the lab stage's own record by run name: name WITNESS_RUN, STAGE_REPORTS and STAGE_SUBMITTER instead."
  for v in REL_BRANCH TRAIN_BRANCH TAG WITNESS_RUN STAGE_REPORTS STAGE_SUBMITTER TEMPLATE_PIN_PR GATE_REPORT SIGNING_KEY RELEASE_NOTES; do
    eval "val=\${$v:-}"; [ -n "$val" ] || stop "spec is missing $v"
  done
  printf '%s\n' "$WITNESS_RUN" | grep -E '^[a-z0-9]([a-z0-9-]{0,40}[a-z0-9])?$' >/dev/null \
    || stop "WITNESS_RUN '$WITNESS_RUN' is not a stage run name (lowercase letters, digits and dashes, at most 42)"
  [ -d "$STAGE_REPORTS/.git" ] || stop "STAGE_REPORTS $STAGE_REPORTS is not a git clone"
  printf '%s\n' "$TAG" | grep -E "$TAG_RE" >/dev/null || stop "TAG '$TAG' is not vX.Y.Z or vX.Y.Z-rcN"
  case "$TEMPLATE_PIN_PR" in ''|*[!0-9]*) stop "TEMPLATE_PIN_PR '$TEMPLATE_PIN_PR' is not a PR number" ;; esac
  for f in "$GATE_REPORT" "$RELEASE_NOTES"; do [ -s "$f" ] || stop "spec names a file that is missing or empty: $f"; done
  [ -z "$CHECK_ALL_RESULTS" ] || [ -s "$CHECK_ALL_RESULTS" ] || stop "spec names a file that is missing or empty: $CHECK_ALL_RESULTS"
  case "$ASSETS_WAIT$ASSETS_POLL" in *[!0-9]*) stop "ASSETS_WAIT and ASSETS_POLL are whole seconds" ;; esac
  [ "$ASSETS_POLL" -gt 0 ] || stop "ASSETS_POLL must be at least 1"
  [ -r "$SIGNING_KEY" ] || stop "cannot read SIGNING_KEY $SIGNING_KEY"
  [ -d "$REPO/.git" ] || stop "REPO $REPO is not a git clone"
  [ -n "$DIST_DIR" ] || DIST_DIR="$(cd "$(dirname "$SPEC")" && pwd)/dist-$TAG"
  VER="${TAG#v}"
  ARCHIVE="$DIST_DIR/tockmox-${VER}.tar.gz"
  for t in git gh ssh-keygen python3 tar gzip; do command -v "$t" >/dev/null 2>&1 || stop "$t not on PATH"; done
  SHA256="$(sha256_tool)"
  # internal tracker ids never ship (RELEASING.md "Before the tag")
  for f in "$RELEASE_NOTES" "$GATE_REPORT"; do
    if grep -nE '\b(TM|HL)-[0-9]{4}\b' "$f"; then stop "$f carries an internal tracker id (above); strip it"; fi
  done
  grep -q '<<' "$GATE_REPORT" && stop "$GATE_REPORT still has an unfilled <<placeholder>>"
  return 0
}

g() { git -C "$REPO" "$@"; }

# gh JSON without jq: print FIELD of each object (array or single) on stdin
jfield() {
  python3 -I -c '
import json, sys
d = json.load(sys.stdin)
rows = d if isinstance(d, list) else [d]
for r in rows:
    v = r
    for k in sys.argv[1].split("."):
        v = v.get(k) if isinstance(v, dict) else None
    print("" if v is None else (str(v).lower() if isinstance(v, bool) else v))
' "$1"
}

# run_of WORKFLOW: "status conclusion event url" of the newest run of that workflow in $RUNS, or nothing
run_of() {
  printf '%s' "$RUNS" | python3 -I -c '
import json, sys
for r in json.load(sys.stdin):
    if r["name"] == sys.argv[1]:
        print("%s %s %s %s" % (r["status"], r["conclusion"] or "-", r["event"], r["url"])); break
' "$1"
}

# remote_tag_sha: the commit origin's TAG points at (peeled), or nothing
remote_tag_sha() {
  g ls-remote --tags origin "refs/tags/$TAG" "refs/tags/$TAG^{}" \
    | awk '/\^\{\}$/ {p=$1} !/\^\{\}$/ {t=$1} END {if (p) print p; else if (t) print t}'
}

forbidden_hit() { # path -> 0 if a FORBIDDEN pattern matches
  fh_p="$1"
  for fh_pat in "${FORBIDDEN[@]}"; do
    fh_glob="${fh_pat//\*\*/*}"            # docs/**/verify.md -> docs/*/verify.md (case * crosses /)
    fh_flat="${fh_pat//\/\*\*\//\/}"        # ... and docs/verify.md at depth zero
    # shellcheck disable=SC2254
    case "$fh_p" in $fh_glob|$fh_flat) return 0 ;; esac
  done
  return 1
}

# The version bump's `tools/stamp-docs.sh` rewrites the footer of every page under
# docs/, verify.md included, so every train diff touched a FORBIDDEN path by
# construction and the first train (0.8.2) could not have been signed by this
# script. The footer is generated text between the stamp markers and says nothing
# about verification; a change confined to it is not a change to the page. Only
# verify.md takes this exemption: the other FORBIDDEN paths carry no footer.
footer_only_change() { # OLD-SHA NEW-SHA PATH -> 0 if the two versions differ only between the footer markers
  fo_strip() { sed '/<!-- tockmox:footer:begin -->/,/<!-- tockmox:footer:end -->/d'; }
  case "$3" in */verify.md|verify.md) ;; *) return 1 ;; esac
  fo_a=$(g show "$1:$3" 2>/dev/null | fo_strip) || return 1
  fo_b=$(g show "$2:$3" 2>/dev/null | fo_strip) || return 1
  [ -n "$fo_a" ] && [ "$fo_a" = "$fo_b" ]
}

# ---------------------------------------------------------------- the lab witness, by run name
# The stage's record for WITNESS_RUN, read from origin (never from a working tree), and the
# provenance that makes it the stage's: one commit, which adds that file and nothing else and
# names STAGE_SUBMITTER, and no later commit touches it. Its ```json lab-witness block becomes
# $WITNESS, the JSON the checks below read; nothing else in the record is trusted.
sr() { git -C "$STAGE_REPORTS" "$@"; }
read_witness() {
  wr_ref="refs/remotes/origin/$STAGE_REPORTS_BRANCH"
  wr_path="${STAGE_REPORTS_DIR%/}/$WITNESS_RUN.md"
  say "  fetch the lab records (reads only): git -C $STAGE_REPORTS fetch origin $STAGE_REPORTS_BRANCH"
  sr fetch -q origin "+refs/heads/$STAGE_REPORTS_BRANCH:$wr_ref" || stop "git fetch of $STAGE_REPORTS_BRANCH in $STAGE_REPORTS failed"
  sr cat-file -e "$wr_ref:$wr_path" 2>/dev/null \
    || stop "no lab record for run $WITNESS_RUN: $wr_path is not on origin/$STAGE_REPORTS_BRANCH of $STAGE_REPORTS. The stage has not landed it yet (it merges on green), or the run name is wrong; nothing here is signed without it."
  wr_commits=$(sr log --format=%H "$wr_ref" -- "$wr_path")
  wr_n=$(printf '%s\n' "$wr_commits" | grep -c . || true)
  [ "$wr_n" = 1 ] \
    || stop "the lab record $wr_path has $wr_n commits on origin/$STAGE_REPORTS_BRANCH: it was changed after the stage wrote it. A record is created once and never edited; it is not read."
  wr_files=$(sr show --format= --name-status "$wr_commits")
  [ "$wr_files" = "A	$wr_path" ] \
    || stop "the commit that wrote $wr_path ($wr_commits) also changes other files, or does not add it: only the stage's own one-file record is read. It changed:
$wr_files"
  sr log -1 --format=%B "$wr_commits" | grep -xF "Submitted-by: $STAGE_SUBMITTER" >/dev/null \
    || stop "the commit that wrote $wr_path ($wr_commits) does not name $STAGE_SUBMITTER as its submitter: it was not landed by the lab stage, so it is not read."
  WITNESS="$(mktemp)"
  sr show "$wr_ref:$wr_path" | python3 -I -c '
import json, re, sys
run = sys.argv[1]
lines = sys.stdin.read().splitlines()
def no(msg):
    print(msg, file=sys.stderr); sys.exit(1)
if not lines:
    no("the record is empty")
m = re.match(r"^# .+ (\S+): (READY|NOT READY)$", lines[0])
if not m or m.group(1) != run:
    no("its heading is not \"# ... %s: READY|NOT READY\" (it reads: %s)" % (run, lines[0][:120]))
blocks, cur = [], None
for ln in lines[1:]:
    if cur is None and ln.strip() == "```json lab-witness":
        cur = []
    elif cur is not None and ln.strip() == "```":
        blocks.append("\n".join(cur)); cur = None
    elif cur is not None:
        cur.append(ln)
if cur is not None:
    no("its lab-witness block is not closed")
if len(blocks) != 1:
    no("it holds %d lab-witness blocks; exactly one is read" % len(blocks))
try:
    w = json.loads(blocks[0])
except ValueError as e:
    no("its lab-witness block is not JSON (%s)" % e)
if not isinstance(w, dict) or w.get("schema") != "tockmox.lab-witness/v1":
    no("its lab-witness block is not schema tockmox.lab-witness/v1")
if w.get("run") != run:
    no("its lab-witness block names run %r, not %r" % (w.get("run"), run))
if "outcome" in w and w.get("outcome") != m.group(2):
    no("its lab-witness block says outcome=%r while its heading says %s" % (w.get("outcome"), m.group(2)))
json.dump(w, sys.stdout)
' "$WITNESS_RUN" > "$WITNESS" 2> "$WITNESS.err" \
    || stop "the lab record $wr_path cannot be read as a witness: $(cat "$WITNESS.err")"
  say "  lab record: $wr_path on origin/$STAGE_REPORTS_BRANCH, written once by $STAGE_SUBMITTER (commit ${wr_commits:0:12})"
}

# ---------------------------------------------------------------- 1. verify
verify() {
  say "1/8 verify"
  say "  fetch (reads only): git -C $REPO fetch origin --prune --tags"
  g fetch -q origin --prune --tags
  SHA=$(g rev-parse --verify --quiet "refs/remotes/origin/$TRAIN_BRANCH^{commit}") \
    || stop "origin has no branch $TRAIN_BRANCH"
  say "  train head, from this machine's git: $SHA (origin/$TRAIN_BRANCH)"

  read_witness
  WITNESS_SHA=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("head_sha",""))' "$WITNESS") \
    || stop "cannot read the lab witness for run $WITNESS_RUN as JSON"
  [ "$WITNESS_SHA" = "$SHA" ] \
    || stop "witness mismatch: the lab witness for run $WITNESS_RUN says head_sha=${WITNESS_SHA:-<none>}, origin/$TRAIN_BRANCH is $SHA. The lab tested something else; nothing here is signed for that."
  say "  witness agrees: run $WITNESS_RUN head_sha=$WITNESS_SHA"
  WITNESS_OUTCOME=$(python3 -I -c 'import json,sys; o=json.load(open(sys.argv[1])).get("outcome",""); print(o if isinstance(o,str) else json.dumps(o))' "$WITNESS") \
    || stop "cannot read the lab witness for run $WITNESS_RUN as JSON"
  [ "$WITNESS_OUTCOME" = READY ] \
    || stop "witness outcome: the lab witness for run $WITNESS_RUN says outcome=${WITNESS_OUTCOME:-<none>}, and only READY is signed for. The lab did not pass this candidate; nothing here is signed for it."
  say "  witness outcome: run $WITNESS_RUN outcome=$WITNESS_OUTCOME"

  REL_SHA=$(g rev-parse --verify --quiet "refs/remotes/origin/$REL_BRANCH^{commit}") \
    || stop "origin has no branch $REL_BRANCH"
  if [ "$REL_SHA" = "$SHA" ]; then
    say "  origin/$REL_BRANCH is already at the SHA (an earlier run fast-forwarded it)"
  else
    g merge-base --is-ancestor "$REL_SHA" "$SHA" \
      || stop "origin/$REL_BRANCH ($REL_SHA) is not an ancestor of $SHA: not fast-forwardable. Something landed on $REL_BRANCH after the train started; rebuild the candidate."
    say "  origin/$REL_BRANCH $REL_SHA is an ancestor: fast-forward of $(g rev-list --count "$REL_SHA..$SHA") commit(s)"
  fi
  g cat-file -e "$SHA:images.txt" 2>/dev/null \
    || stop "$SHA has no images.txt: the Release attaches it as the air-gap mirror list (RELEASING.md). Nothing was changed."

  hits=""; stamped=""
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    if forbidden_hit "$f"; then
      if footer_only_change "$REL_SHA" "$SHA" "$f"; then stamped="$stamped $f"; else hits="$hits
    $f"; fi
    fi
  done <<EOF
$(g diff --name-only "$REL_SHA" "$SHA")
EOF
  [ -z "$hits" ] || stop "the candidate touches a path a train may not change:$hits
  (FORBIDDEN in $SELF). This is not a patch; it needs a reviewed PR, not a morning signature."
  say "  diff $REL_BRANCH..SHA touches none of: ${FORBIDDEN[*]}"
  [ -z "$stamped" ] || say "  (footer stamp only, allowed:$stamped)"

  # the tag: absent, or already on this SHA (resumable)
  TAG_DONE=0
  remote_tag=$(remote_tag_sha) || stop "git ls-remote origin failed"
  if [ -n "$remote_tag" ]; then
    [ "$remote_tag" = "$SHA" ] || stop "tag $TAG already exists on origin at $remote_tag, not $SHA. A tag never moves; this is a different release."
    TAG_DONE=1
  fi
  local_tag=$(g rev-parse --verify --quiet "refs/tags/$TAG^{commit}" || true)
  if [ -n "$local_tag" ]; then
    [ "$local_tag" = "$SHA" ] || stop "tag $TAG exists in $REPO at $local_tag, not $SHA. Delete it only once you know why it is there."
  fi
  if [ "$TAG_DONE" = 1 ]; then say "  tag $TAG already on origin at the SHA (an earlier run pushed it)"
  else say "  tag $TAG does not exist on origin yet"; fi

  # the key is the one .gitsigners (at the SHA) vouches for, before anything is signed
  SIGNERS="$(mktemp)"; trap 'rm -f "$SIGNERS"' EXIT
  g show "$SHA:.gitsigners" > "$SIGNERS" || stop "no .gitsigners at $SHA"
  diff <(ssh-keygen -y -f "$SIGNING_KEY" | awk '{print $1" "$2}') <(awk '{print $2" "$3}' "$SIGNERS") >/dev/null \
    || stop "SIGNING_KEY $SIGNING_KEY is not the key .gitsigners vouches for at $SHA. Signing with it would produce signatures that verify against nothing."
  PRINCIPAL=$(awk 'NR==1{print $1}' "$SIGNERS")
  say "  key matches .gitsigners (principal $PRINCIPAL)"

  # required workflows green on that exact SHA
  RUNS=$(gh run list --repo "$GH_REPO" --commit "$SHA" --limit 100 --json name,status,conclusion,event,url) \
    || stop "gh run list failed for $SHA"
  REQ="$REQUIRED"
  if has_check_all_workflow; then
    case " $REQ " in *" check-all "*) ;; *) REQ="$REQ check-all" ;; esac
  fi
  for w in $REQ; do
    line=$(run_of "$w")
    [ -n "$line" ] || stop "no $w run on $SHA (REQUIRED). The train did not open its PR, or the runs are on another commit."
    # shellcheck disable=SC2086
    set -- $line
    { [ "$1" = completed ] && [ "$2" = success ]; } || stop "$w on $SHA is $1/$2: $4"
    say "  $w: success on $SHA ($3 event) $4"
  done
  for w in $OPTIONAL; do
    line=$(run_of "$w")
    [ -n "$line" ] || { say "  $w: did not run on $SHA (optional, path-filtered)"; continue; }
    # shellcheck disable=SC2086
    set -- $line
    { [ "$1" = completed ] && [ "$2" = success ]; } || stop "$w ran on $SHA and is $1/$2: $4"
    say "  $w: success on $SHA ($3 event) $4"
  done
  check_all_evidence
  say "  VERIFIED $SHA"
}

# ---------------------------------------------------------------- check-all evidence
has_check_all_workflow() { g cat-file -e "$SHA:.github/workflows/check-all.yaml" 2>/dev/null; }

# The rows of `tools/check-all.sh --strict` and the .meta.json it writes beside them. Read when
# the spec names them; required when the SHA has no check-all workflow to have run.
check_all_evidence() {
  if [ -z "$CHECK_ALL_RESULTS" ]; then
    has_check_all_workflow \
      || stop "no check-all evidence: $SHA has no .github/workflows/check-all.yaml, so no check-all run exists to read, and the spec names no CHECK_ALL_RESULTS. Run tools/check-all.sh --strict on a clean checkout of the train head and name its build/check-all-results.tsv."
    say "  check-all: the workflow run above is the evidence (no CHECK_ALL_RESULTS in the spec)"
    return 0
  fi
  meta="${CHECK_ALL_RESULTS%.tsv}.meta.json"
  [ -s "$meta" ] || stop "check-all evidence: $meta is missing; it is written by tools/check-all.sh beside its results, and says which commit they describe"
  why=$(python3 -I -c '
import json, sys
tsv, meta, sha = sys.argv[1:4]
m = json.load(open(meta))
rows = []
for line in open(tsv):
    if line.startswith("ord\t") or not line.strip():
        continue
    p = line.rstrip("\n").split("\t")
    if len(p) != 6:
        print("a results row does not have six columns: %r" % line.strip()); sys.exit(1)
    rows.append(p)
bad = []
if m.get("head_sha") != sha:
    bad.append("it ran on %s, not %s" % (m.get("head_sha") or "<no commit>", sha))
if m.get("clean") is not True:
    bad.append("the checkout was not clean when it started (%s path(s) differed), so the rows describe no commit" % m.get("dirty_paths"))
if m.get("changed_from") or m.get("shard"):
    bad.append("it was not a full run (changed_from=%r shard=%r)" % (m.get("changed_from"), m.get("shard")))
if not rows:
    bad.append("it has no rows")
if [int(r[0]) for r in rows] != list(range(1, len(rows) + 1)):
    bad.append("its rows are not gates 1..%d in order" % len(rows))
notpass = ["%s %s: %s" % (r[0], r[2], r[5]) for r in rows if r[2] != "pass"]
if notpass:
    bad.append("%d gate(s) did not pass, and a skip is not green: %s" % (len(notpass), "; ".join(notpass[:5]) + (" ..." if len(notpass) > 5 else "")))
if m.get("exit") != 0 or m.get("passed") != len(rows):
    bad.append("the run exited %r with %r passed of %d rows" % (m.get("exit"), m.get("passed"), len(rows)))
if bad:
    print(" AND ".join(bad)); sys.exit(1)
print("%d gates passed on %s, clean checkout, %s" % (len(rows), sha, "strict" if m.get("strict") else "not strict (no gate skipped)"))
' "$CHECK_ALL_RESULTS" "$meta" "$SHA" 2>&1) || stop "check-all evidence $CHECK_ALL_RESULTS: $why"
  say "  check-all: $why ($CHECK_ALL_RESULTS)"
}

# ---------------------------------------------------------------- 2. template re-pin
merge_template_pin() {
  say "2/8 merge the $TEMPLATE_REPO re-pin PR #$TEMPLATE_PIN_PR"
  pr=$(gh pr view "$TEMPLATE_PIN_PR" --repo "$TEMPLATE_REPO" --json state,headRefOid,baseRefName,title) \
    || stop "gh pr view $TEMPLATE_PIN_PR --repo $TEMPLATE_REPO failed"
  state=$(printf '%s' "$pr" | jfield state); head=$(printf '%s' "$pr" | jfield headRefOid)
  base=$(printf '%s' "$pr" | jfield baseRefName); title=$(printf '%s' "$pr" | jfield title)
  say "  PR #$TEMPLATE_PIN_PR \"$title\" is $state (head ${head:0:12} -> $base)"
  case "$state" in
    MERGED) say "  already merged; skipping the merge" ;;
    OPEN)
      [ "$base" = main ] || stop "PR #$TEMPLATE_PIN_PR targets $base, not main"
      # the PR's own README must pin TAG: a wrong PR number must not merge anything
      readme=$(gh api "repos/$TEMPLATE_REPO/contents/README.md?ref=$head" --jq .content \
        | python3 -I -c 'import base64,sys; sys.stdout.write(base64.b64decode(sys.stdin.read()).decode())') \
        || stop "cannot read README.md at the PR head"
      printf '%s\n' "$readme" | grep "Pinned to \*\*${TAG}\*\*" >/dev/null \
        || stop "PR #$TEMPLATE_PIN_PR does not pin $TAG (README has: $(printf '%s\n' "$readme" | grep -m1 'Pinned to' || echo '<no Pinned to line>'))"
      say "  PR head pins $TAG"
      gh pr checks "$TEMPLATE_PIN_PR" --repo "$TEMPLATE_REPO" >/dev/null 2>&1 \
        || stop "PR #$TEMPLATE_PIN_PR has a check that is not green (gh pr checks $TEMPLATE_PIN_PR --repo $TEMPLATE_REPO)"
      act "gh pr merge $TEMPLATE_PIN_PR --repo $TEMPLATE_REPO --merge --match-head-commit $head"
      if [ "$GO" = 1 ]; then
        for _ in 1 2 3 4 5 6 7 8 9 10; do
          state=$(gh pr view "$TEMPLATE_PIN_PR" --repo "$TEMPLATE_REPO" --json state | jfield state)
          [ "$state" = MERGED ] && break; sleep 3
        done
        [ "$state" = MERGED ] || stop "PR #$TEMPLATE_PIN_PR did not report MERGED"
        say "  merged; the re-pin window is open until the tag is pushed (RELEASING.md)"
      fi ;;
    *) stop "PR #$TEMPLATE_PIN_PR is $state; a closed re-pin cannot be merged" ;;
  esac
  # the alarm release-tag.yaml will raise, run here first: the template's main must pin TAG
  if [ "$state" = MERGED ]; then
    tdir=$(mktemp -d)
    turl="${SITE_TEMPLATE_URL:-https://github.com/$TEMPLATE_REPO.git}"
    git clone --quiet --depth 1 "$turl" "$tdir" 2>/dev/null || stop "could not clone $turl"
    tool=$(mktemp); g show "$SHA:tools/site-pin-at-tag.sh" > "$tool" || stop "no tools/site-pin-at-tag.sh at $SHA"
    bash "$tool" "$TAG" --dir "$tdir" | sed 's/^/  /'
    [ "${PIPESTATUS[0]}" = 0 ] || stop "the template's main does not pin $TAG after the merge"
    rm -rf "$tdir" "$tool"
  else
    say "  after the merge: tools/site-pin-at-tag.sh $TAG --dir <fresh clone of $TEMPLATE_REPO>"
  fi
}

# ---------------------------------------------------------------- 3. fast-forward
fast_forward() {
  say "3/8 fast-forward $REL_BRANCH to the SHA"
  if [ "$REL_SHA" = "$SHA" ]; then say "  already there; skipping"; return 0; fi
  act "git -C $(q "$REPO") push origin $SHA:refs/heads/$REL_BRANCH"
  if [ "$GO" = 1 ]; then
    g fetch -q origin "$REL_BRANCH"
    [ "$(g rev-parse "refs/remotes/origin/$REL_BRANCH")" = "$SHA" ] || stop "origin/$REL_BRANCH is not at $SHA after the push"
    REL_SHA="$SHA"; say "  origin/$REL_BRANCH is at $SHA"
  fi
}

# ---------------------------------------------------------------- 4. tag
verify_tag() { g -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$SIGNERS" verify-tag "$TAG"; }
tag_and_push() {
  say "4/8 signed tag $TAG on the SHA"
  if [ "$TAG_DONE" = 1 ]; then
    verify_tag >/dev/null 2>&1 || stop "tag $TAG is on origin but does not verify against .gitsigners"
    say "  already on origin and verified; skipping"; return 0
  fi
  if [ -n "$(g rev-parse --verify --quiet "refs/tags/$TAG" || true)" ]; then
    say "  local tag exists on the SHA (an earlier run stopped before the push)"
  else
    act "git -C $(q "$REPO") -c gpg.format=ssh -c user.signingkey=$(q "$SIGNING_KEY") tag -s $TAG -m $(q "Tockmox $VER") $SHA"
  fi
  if [ "$GO" = 1 ]; then
    verify_tag 2>&1 | sed 's/^/  /'
    [ "${PIPESTATUS[0]}" = 0 ] || stop "git verify-tag $TAG failed against .gitsigners; the tag is NOT pushed"
  else
    say "  then: git -C $REPO verify-tag $TAG (against .gitsigners at the SHA) before the push"
  fi
  act "git -C $(q "$REPO") push origin refs/tags/$TAG"
  if [ "$GO" = 1 ]; then
    got=$(remote_tag_sha)
    [ "$got" = "$SHA" ] || stop "origin's $TAG points at '$got', not $SHA"
    TAG_DONE=1; say "  $TAG on origin at $SHA, signature verified"
  fi
}

# ---------------------------------------------------------------- 5. sign the report, checksums
ci_builds_assets() { g cat-file -e "$SHA:.github/workflows/release-assets.yaml" 2>/dev/null; }
write_images() { act "mkdir -p $(q "$DIST_DIR") && git -C $(q "$REPO") show $SHA:images.txt > $(q "$DIST_DIR/images.txt")"; }

sign_and_sum() {
  say "5/8 sign the gate report, archive and SHA256SUMS"
  grep -q "${SHA:0:12}" "$GATE_REPORT" || stop "$GATE_REPORT does not name $SHA; a report that names another commit must not be signed for this one"
  if [ -f "$GATE_REPORT.sig" ]; then
    ssh-keygen -Y verify -f "$SIGNERS" -I "$PRINCIPAL" -n file -s "$GATE_REPORT.sig" < "$GATE_REPORT" >/dev/null 2>&1 \
      || stop "$GATE_REPORT.sig exists and does not verify; move it aside (never overwrite a signature silently)"
    say "  $GATE_REPORT.sig already verifies; skipping"
  else
    act "ssh-keygen -Y sign -f $(q "$SIGNING_KEY") -n file $(q "$GATE_REPORT")"
    if [ "$GO" = 1 ]; then
      ssh-keygen -Y verify -f "$SIGNERS" -I "$PRINCIPAL" -n file -s "$GATE_REPORT.sig" < "$GATE_REPORT" >/dev/null \
        || stop "the fresh $GATE_REPORT.sig does not verify"
      say "  signed and verified (namespace file, principal $PRINCIPAL)"
    fi
  fi
  if ci_builds_assets; then
    say "  archive and SHA256SUMS: built from the tag by release-assets.yaml once the Release is published; not built here"
    return 0
  fi
  if [ -f "$ARCHIVE" ] && [ -f "$DIST_DIR/SHA256SUMS" ] && (cd "$DIST_DIR" && $SHA256 -c SHA256SUMS >/dev/null 2>&1); then
    say "  $ARCHIVE and SHA256SUMS already present and verified; skipping"
    return 0
  fi
  # RELEASING.md "Checksums": git archive from the tag, deterministic for a given git
  act "mkdir -p $(q "$DIST_DIR") && git -C $(q "$REPO") archive --format=tar.gz --prefix=tockmox-${VER}/ -o $(q "$ARCHIVE") $TAG"
  act "(cd $(q "$DIST_DIR") && $SHA256 tockmox-${VER}.tar.gz > SHA256SUMS)"
  if [ "$GO" = 1 ]; then
    (cd "$DIST_DIR" && $SHA256 -c SHA256SUMS >/dev/null) || stop "SHA256SUMS does not verify"
    say "  $(cat "$DIST_DIR/SHA256SUMS")"
  fi
}

# ---------------------------------------------------------------- 6. the Release
publish() {
  say "6/8 GitHub Release $TAG (--verify-tag; attachments per RELEASING.md)"
  if ci_builds_assets; then ASSETS=("$GATE_REPORT" "$GATE_REPORT.sig" "$DIST_DIR/images.txt")
  else ASSETS=("$ARCHIVE" "$DIST_DIR/SHA256SUMS" "$GATE_REPORT" "$GATE_REPORT.sig" "$DIST_DIR/images.txt"); fi
  if gh release view "$TAG" --repo "$GH_REPO" >/dev/null 2>&1; then
    names=$(gh release view "$TAG" --repo "$GH_REPO" --json assets \
      | python3 -I -c 'import json,sys; print("\n".join(a["name"] for a in json.load(sys.stdin)["assets"]))')
    missing=""
    for a in "${ASSETS[@]}"; do printf '%s\n' "$names" | grep -x "$(basename "$a")" >/dev/null || missing="$missing $(q "$a")"; done
    if [ -z "$missing" ]; then say "  Release exists with every asset; skipping"; return 0; fi
    say "  Release exists; uploading what it lacks:$missing"
    case "$missing" in *images.txt*) write_images ;; esac
    act "gh release upload $TAG --repo $GH_REPO$missing"
    return 0
  fi
  extra=""; [ -z "$ANNOUNCE" ] || extra=" --discussion-category $(q "$ANNOUNCE")"
  case "$TAG" in *-rc*) extra="$extra --prerelease" ;; esac
  files=""; for a in "${ASSETS[@]}"; do files="$files $(q "$a")"; done
  write_images
  act "gh release create $TAG --repo $GH_REPO --title $(q "Tockmox $VER") --notes-file $(q "$RELEASE_NOTES") --verify-tag$extra$files"
  if [ "$GO" = 1 ]; then
    gh release view "$TAG" --repo "$GH_REPO" >/dev/null || stop "gh release view $TAG fails after create"
    say "  published: $(gh release view "$TAG" --repo "$GH_REPO" --json url | jfield url)"
  fi
  if ci_builds_assets; then
    say "  release-assets.yaml attaches tockmox-$VER.tar.gz, SHA256SUMS and the provenance in a minute or two; step 7 waits for them"
  fi
}

# ---------------------------------------------------------------- 7. read the Release back
# What was published, not what was meant to be: every asset is downloaded from the Release and
# checked. Read-only (a scratch directory), so report-only runs it too when the Release exists.
published_assets() { # the names the Release holds now, one per line
  gh release view "$TAG" --repo "$GH_REPO" --json assets \
    | python3 -I -c 'import json,sys; print("\n".join(a["name"] for a in json.load(sys.stdin)["assets"]))'
}
unverified() { stop "post-publish: $* The Release $TAG is published and NOT verified; do not announce it. Fix the asset on the Release (RELEASING.md, Checksums) and rerun with the same spec."; }

verify_published() {
  say "7/8 read the Release back: checksums, archive, signature, images.txt$(ci_builds_assets && echo ', provenance')"
  if ! gh release view "$TAG" --repo "$GH_REPO" >/dev/null 2>&1; then
    [ "$GO" = 1 ] && unverified "gh release view $TAG fails."
    say "  would wait up to ${ASSETS_WAIT}s for every asset, download them and verify them"
    return 0
  fi
  WANT="$(basename "$GATE_REPORT") $(basename "$GATE_REPORT").sig images.txt tockmox-$VER.tar.gz SHA256SUMS"
  ci_builds_assets && WANT="$WANT tockmox-$VER.tar.gz.intoto.jsonl"
  waited=0
  while :; do
    names=$(published_assets) || unverified "cannot list the Release's assets."
    missing=""
    for a in $WANT; do printf '%s\n' "$names" | grep -Fx -- "$a" >/dev/null || missing="$missing $a"; done
    [ -n "$missing" ] || break
    if [ "$GO" = 0 ]; then say "  the Release lacks:$missing; --go uploads or waits for them, then verifies every asset"; return 0; fi
    [ "$waited" -lt "$ASSETS_WAIT" ] || unverified "after ${waited}s the Release still lacks:$missing.$(ci_builds_assets && echo ' Read the release-assets run on the Actions tab.')"
    say "  waiting for:$missing (${waited}s of ${ASSETS_WAIT}s)"
    sleep "$ASSETS_POLL"; waited=$((waited + ASSETS_POLL))
  done
  say "  every asset is on the Release: $WANT"
  PUB=$(mktemp -d) || stop "mktemp failed"
  gh release download "$TAG" --repo "$GH_REPO" --dir "$PUB" --pattern '*' >/dev/null 2>&1 || unverified "gh release download failed."
  for a in $WANT; do [ -s "$PUB/$a" ] || unverified "$a did not download, or is empty."; done
  ARC="tockmox-$VER.tar.gz"

  # SHA256SUMS: names exactly the archive, and verifies it
  [ "$(awk '{print $2}' "$PUB/SHA256SUMS" | sed 's/^\*//')" = "$ARC" ] \
    || unverified "SHA256SUMS on the Release does not list exactly $ARC: $(tr '\n' ' ' < "$PUB/SHA256SUMS")"
  (cd "$PUB" && $SHA256 -c SHA256SUMS >/dev/null 2>&1) || unverified "SHA256SUMS on the Release does not verify $ARC."
  say "  SHA256SUMS verifies $ARC: $(awk '{print $1}' "$PUB/SHA256SUMS")"
  if ! ci_builds_assets && [ -f "$DIST_DIR/SHA256SUMS" ]; then
    cmp -s "$PUB/SHA256SUMS" "$DIST_DIR/SHA256SUMS" || unverified "SHA256SUMS on the Release differs from the one built here ($DIST_DIR/SHA256SUMS)."
    say "  ... and it is the SHA256SUMS built here"
  fi

  # the archive is git archive of the SHA: the commit id git writes into it, then every file
  arc_commit=$(gzip -dc "$PUB/$ARC" | git get-tar-commit-id 2>/dev/null || true)
  [ "$arc_commit" = "$SHA" ] || unverified "$ARC says it was archived from ${arc_commit:-<no commit id>}, not $SHA."
  mkdir -p "$PUB/x-release" "$PUB/x-tag"
  tar -xzf "$PUB/$ARC" -C "$PUB/x-release" || unverified "$ARC does not extract."
  g archive --format=tar --prefix="tockmox-$VER/" "$SHA" | tar -xf - -C "$PUB/x-tag" || stop "git archive $SHA failed here"
  arc_diff=$(diff -rq "$PUB/x-release" "$PUB/x-tag" 2>&1) || unverified "$ARC is not the tree of $SHA:
$(printf '%s\n' "$arc_diff" | head -5)"
  say "  $ARC is git archive of $SHA (commit id and every file)"

  # the gate report and its signature as attached, and images.txt as attached
  ssh-keygen -Y verify -f "$SIGNERS" -I "$PRINCIPAL" -n file -s "$PUB/$(basename "$GATE_REPORT").sig" < "$PUB/$(basename "$GATE_REPORT")" >/dev/null 2>&1 \
    || unverified "the attached $(basename "$GATE_REPORT").sig does not verify the attached report against .gitsigners."
  say "  the attached gate report's signature verifies (principal $PRINCIPAL)"
  g show "$SHA:images.txt" | cmp -s - "$PUB/images.txt" || unverified "the attached images.txt is not the one at $SHA."
  say "  the attached images.txt is the tag's"

  # the provenance, from the bundle on the Release
  if ci_builds_assets; then
    prov=$(gh attestation verify "$PUB/$ARC" --bundle "$PUB/$ARC.intoto.jsonl" --repo "$GH_REPO" 2>&1) \
      || unverified "gh attestation verify refuses $ARC with the attached bundle: $(printf '%s\n' "$prov" | tail -3 | tr '\n' ' ')"
    say "  provenance verifies: gh attestation verify $ARC --bundle $ARC.intoto.jsonl --repo $GH_REPO"
  fi
  rm -rf "$PUB"
  say "  PUBLISHED AND VERIFIED $TAG"
}

# ---------------------------------------------------------------- 7. the log line
log_line() {
  MINS=$(( ( $(date +%s) - T0 + 59 ) / 60 ))
  mode=report; [ "$GO" = 1 ] && mode=go
  line="$(date '+%Y-%m-%d %H:%M') $TAG $SHA $mode ${MINS}min ${ACTIONS}actions"
  say "8/8 log: $line"
  if [ "$GO" = 1 ]; then printf '%s\n' "$line" >> "$TRAIN_LOG"; say "  appended to $TRAIN_LOG"
  else say "  would append to $TRAIN_LOG"; fi
}

run_main() {
  GO=0; ACTIONS=0; T0=$(date +%s)
  SPEC_ARG=""
  for a in "$@"; do
    case "$a" in
      --go) GO=1 ;;
      -h|--help) usage ;;
      --*) stop "unknown option $a" ;;
      *) SPEC_ARG="$a" ;;
    esac
  done
  [ -n "$SPEC_ARG" ] || usage
  load_spec "$SPEC_ARG"
  if [ "$GO" = 1 ]; then say "MODE: --go. Every command below runs."
  else say "MODE: report only. Checks run; every mutation is printed as 'would run' and skipped. Add --go to execute."; fi
  verify
  merge_template_pin
  fast_forward
  tag_and_push
  sign_and_sum
  publish
  verify_published
  log_line
  if [ "$GO" = 1 ]; then say "DONE. $TAG is cut: $ACTIONS actions in $MINS min."
  else say "REPORT DONE: $ACTIONS actions would run. Nothing was changed."; fi
}

# ---------------------------------------------------------------- selftest
# Throwaway repos under /tmp/pt-morning. No network: `gh` is stubbed with an exported
# shell function (gh_stub, below) that answers exactly the calls this script makes,
# and SITE_TEMPLATE_URL points the template clone at a local bare repo. The selftest
# says so on its first line. git, ssh-keygen, python3 and the checksum tool are real.
PT="/tmp/pt-morning"

gh_stub() {  # state lives in $PT_STATE (the fixture directory)
  case "$1 $2" in
    "run list")
      printf '[{"name":"ci","status":"completed","conclusion":"success","event":"pull_request","url":"stub://ci"},'
      printf '{"name":"policy-gate","status":"completed","conclusion":"success","event":"pull_request","url":"stub://policy-gate"}'
      [ ! -f "$PT_STATE/extra-runs" ] || cat "$PT_STATE/extra-runs"
      printf ']\n' ;;
    "pr view")
      st=$(cat "$PT_STATE/pr-state"); hd=$(git -C "$PT_STATE/template.git" rev-parse refs/heads/pin)
      printf '{"state":"%s","headRefOid":"%s","baseRefName":"main","title":"Pin to Tockmox v0.8.2"}\n' "$st" "$hd" ;;
    "pr checks") return 0 ;;
    "pr merge")
      echo "merge" >> "$PT_STATE/gh-calls"
      git -C "$PT_STATE/template.git" update-ref refs/heads/main refs/heads/pin
      echo MERGED > "$PT_STATE/pr-state" ;;
    "api repos/"*"/contents/README.md?ref="*)
      ref="${2#*ref=}"
      git -C "$PT_STATE/template.git" show "$ref:README.md" | python3 -I -c 'import base64,sys; print(base64.b64encode(sys.stdin.read().encode()).decode())' ;;
    "release view")
      [ -f "$PT_STATE/release.json" ] || return 1
      # release-assets.yaml, played: on the Nth look after the Release exists it attaches its three
      # files, built as the workflow builds them (ci-badarch: from another commit; ci-badsum: a wrong sum)
      if [ -f "$PT_STATE/ci-attach" ]; then
        n=$(($(cat "$PT_STATE/ci-attach") - 1)); echo "$n" > "$PT_STATE/ci-attach"
        if [ "$n" -le 0 ]; then
          rm -f "$PT_STATE/ci-attach"; ref=v0.8.2; [ ! -f "$PT_STATE/ci-badarch" ] || ref=main
          git -C "$PT_STATE/origin.git" archive --format=tar.gz --prefix=tockmox-0.8.2/ -o "$PT_STATE/published/tockmox-0.8.2.tar.gz" "$ref"
          (cd "$PT_STATE/published" && { if command -v sha256sum >/dev/null 2>&1; then sha256sum tockmox-0.8.2.tar.gz; else shasum -a 256 tockmox-0.8.2.tar.gz; fi; } > SHA256SUMS)
          [ ! -f "$PT_STATE/ci-badsum" ] || printf '%064d  tockmox-0.8.2.tar.gz\n' 0 > "$PT_STATE/published/SHA256SUMS"
          echo '{"stub":"bundle"}' > "$PT_STATE/published/tockmox-0.8.2.tar.gz.intoto.jsonl"
          python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); d["assets"]+=[{"name":n} for n in sys.argv[2:]]; json.dump(d,open(sys.argv[1],"w"))' \
            "$PT_STATE/release.json" tockmox-0.8.2.tar.gz SHA256SUMS tockmox-0.8.2.tar.gz.intoto.jsonl
        fi
      fi
      cat "$PT_STATE/release.json" ;;
    "release create")
      echo "release create $*" >> "$PT_STATE/gh-calls"
      names=""; prev=""; mkdir -p "$PT_STATE/published"
      for a in "$@"; do
        case "$prev" in --repo|--title|--notes-file|--discussion-category) prev="$a"; continue ;; esac
        case "$a" in /*) names="$names{\"name\":\"$(basename "$a")\"},"; cp "$a" "$PT_STATE/published/" ;; esac
        prev="$a"
      done
      # tamper: what lands on the Release is another commit's archive, with a SHA256SUMS that matches it
      if [ -f "$PT_STATE/tamper" ]; then
        git -C "$PT_STATE/origin.git" archive --format=tar.gz --prefix=tockmox-0.8.2/ -o "$PT_STATE/published/tockmox-0.8.2.tar.gz" main
        (cd "$PT_STATE/published" && { if command -v sha256sum >/dev/null 2>&1; then sha256sum tockmox-0.8.2.tar.gz; else shasum -a 256 tockmox-0.8.2.tar.gz; fi; } > SHA256SUMS)
      fi
      printf '{"url":"stub://release/%s","assets":[%s]}\n' "$3" "${names%,}" > "$PT_STATE/release.json" ;;
    "release upload")
      echo "release upload $*" >> "$PT_STATE/gh-calls"
      for a in "$@"; do case "$a" in /*) cp "$a" "$PT_STATE/published/"
        python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); d["assets"].append({"name":sys.argv[2]}); json.dump(d,open(sys.argv[1],"w"))' "$PT_STATE/release.json" "$(basename "$a")" ;; esac; done ;;
    "release download")
      dir=""; prev=""
      for a in "$@"; do [ "$prev" = --dir ] && dir="$a"; prev="$a"; done
      [ -n "$dir" ] && cp "$PT_STATE"/published/* "$dir/" ;;
    "attestation verify")
      [ -s "$3" ] && [ ! -f "$PT_STATE/prov-bad" ] || { echo "stub: verification failed for $3" >&2; return 1; } ;;
    *) echo "gh-stub: unhandled: gh $*" >&2; return 1 ;;
  esac
}

st_commit() { git -C "$1" -c commit.gpgsign=false -c user.name=t -c user.email=t@example.com commit -q --allow-empty -m "$2"; }

# The lab stage's records repo: $d/stage.git and its clone $d/stage, holding the record for run sel-run as the
# stage lands it (one commit, that file only, a Submitted-by line). Variants spoil one thing each.
st_stage() { # DIR VARIANT WITNESS-SHA
  sd="$1"; sv="$2"; swsha="$3"
  git init -q --bare "$sd/stage.git"; git -C "$sd/stage.git" symbolic-ref HEAD refs/heads/main
  ss="$sd/sseed"; git init -q "$ss"; git -C "$ss" symbolic-ref HEAD refs/heads/main
  echo "# lab records" > "$ss/README.md"; git -C "$ss" add -A; st_commit "$ss" "seed"
  shead="READY"; sout='"outcome":"READY",'; srun=sel-run
  case "$sv" in
    notready)  shead="NOT READY"; sout='"outcome":"NOT READY",' ;;
    nooutcome) sout='' ;;
    wverdict)  shead="NOT READY" ;;
    wrunname)  srun=other-run ;;
  esac
  sblock="{\"schema\":\"tockmox.lab-witness/v1\",\"run\":\"$srun\",$sout\"head_sha\":\"$swsha\"}"
  mkdir -p "$ss/qa/stage-runs"
  {
    printf '# lab-stage sel-run: %s\n\n**Verdict: %s.**\n\n' "$shead" "$shead"
    # shellcheck disable=SC2016  # the backticks are a markdown fence, not a command
    if [ "$sv" != wnoblock ]; then printf '```json lab-witness\n%s\n```\n' "$sblock"; fi
    # shellcheck disable=SC2016
    if [ "$sv" = wtwoblocks ]; then printf '```json lab-witness\n%s\n```\n' "$sblock"; fi
  } > "$ss/qa/stage-runs/sel-run.md"
  if [ "$sv" != wnorecord ]; then
    if [ "$sv" = wextra ]; then echo "x" > "$ss/other.txt"; fi
    git -C "$ss" add -A
    ssub="ci/lab-stage"; if [ "$sv" = wsubmitter ]; then ssub="someone/else"; fi
    git -C "$ss" -c commit.gpgsign=false -c user.name=t -c user.email=t@example.com commit -q -m "lab-stage sel-run: $shead" -m "Submitted-by: $ssub"
    if [ "$sv" = wedited ]; then echo "edited" >> "$ss/qa/stage-runs/sel-run.md"; git -C "$ss" add -A; st_commit "$ss" "edit the record"; fi
  fi
  git -C "$ss" push -q "$sd/stage.git" refs/heads/main
  git clone -q "$sd/stage.git" "$sd/stage"
}

st_fixture() { # NAME VARIANT -> builds $PT/NAME with origin.git, repo, template.git, stage.git, spec
  d="$PT/$1"; v="$2"; mkdir -p "$d"
  git init -q --bare "$d/origin.git"; git -C "$d/origin.git" symbolic-ref HEAD refs/heads/main
  seed="$d/seed"; git init -q "$seed"; git -C "$seed" symbolic-ref HEAD refs/heads/main
  mkdir -p "$seed/docs/deployment" "$seed/tools"
  printf '%s %s\n' "maintainer@example.com" "$(cut -d' ' -f1,2 < "$PT/key.pub")" > "$seed/.gitsigners"
  echo "security" > "$seed/SECURITY.md"
  printf 'verify\n\n<!-- tockmox:footer:begin -->\n<sub>Tockmox v0.8.1</sub>\n<!-- tockmox:footer:end -->\n' > "$seed/docs/deployment/verify.md"
  echo "# changelog" > "$seed/CHANGELOG.md"
  [ "$v" = noimages ] || printf 'docker.io/library/alpine:3.24\nghcr.io/example/app:1.0\n' > "$seed/images.txt"
  ci=0; case "$v" in ciassets|cinever|cibad*) ci=1 ;; esac   # a 0.9 line: CI builds the assets and runs check-all
  if [ "$ci" = 1 ]; then mkdir -p "$seed/.github/workflows"; echo "name: release-assets" > "$seed/.github/workflows/release-assets.yaml"; fi
  if [ "$ci" = 1 ] || [ "$v" = cawfnorun ]; then mkdir -p "$seed/.github/workflows"; echo "name: check-all" > "$seed/.github/workflows/check-all.yaml"; fi
  # a stand-in for tools/site-pin-at-tag.sh with the same interface (TAG --dir DIR)
  cat > "$seed/tools/site-pin-at-tag.sh" <<'EOS'
#!/usr/bin/env bash
t="$1"; d="$3"; grep -q "Pinned to \*\*$t\*\*" "$d/README.md" && echo "site-pin stand-in: OK, the template pins $t" || { echo "site-pin stand-in: not pinned to $t"; exit 1; }
EOS
  git -C "$seed" add -A; st_commit "$seed" "A: base"
  git -C "$seed" branch -q release-0.8
  git -C "$seed" checkout -q -b train/0.8.2
  echo "- fix" >> "$seed/CHANGELOG.md"
  [ "$v" = forbidden ] && printf 'verify, changed\n' >> "$seed/docs/deployment/verify.md"
  [ "$v" = footer ] && sed -i.bak 's/Tockmox v0.8.1/Tockmox v0.8.2/' "$seed/docs/deployment/verify.md" && rm -f "$seed/docs/deployment/verify.md.bak"
  git -C "$seed" add -A; st_commit "$seed" "B: the candidate"
  B=$(git -C "$seed" rev-parse HEAD)
  if [ "$v" = nonff ]; then
    git -C "$seed" checkout -q release-0.8; echo "hotfix" > "$seed/HOTFIX"; git -C "$seed" add -A; st_commit "$seed" "C: landed on release after the train"
  fi
  if [ "$v" = tagexists ]; then git -C "$seed" -c tag.gpgSign=false tag v0.8.2 release-0.8; fi
  git -C "$seed" push -q "$d/origin.git" refs/heads/main refs/heads/release-0.8 refs/heads/train/0.8.2 'refs/tags/*'
  git clone -q "$d/origin.git" "$d/repo"
  git -C "$d/repo" config user.name "selftest"; git -C "$d/repo" config user.email "maintainer@example.com"
  # the site template: main pins the previous release, branch pin pins TAG
  tseed="$d/tseed"; git init -q "$tseed"; git -C "$tseed" symbolic-ref HEAD refs/heads/main
  mkdir -p "$tseed/bootstrap/applications"
  printf 'spec:\n  sources:\n  - targetRevision: v0.8.1\n' > "$tseed/bootstrap/applications/a.yaml"
  printf '# Site\n\nPinned to **v0.8.1**.\n' > "$tseed/README.md"
  git -C "$tseed" add -A; st_commit "$tseed" "pin v0.8.1"
  git -C "$tseed" checkout -q -b pin
  printf 'spec:\n  sources:\n  - targetRevision: v0.8.2\n' > "$tseed/bootstrap/applications/a.yaml"
  pin_tag="v0.8.2"; [ "$v" != rcok ] || pin_tag="v0.8.2-rc1"
  printf '# Site\n\nPinned to **%s**.\n' "$pin_tag" > "$tseed/README.md"
  git -C "$tseed" add -A; st_commit "$tseed" "pin $pin_tag"
  git init -q --bare "$d/template.git"; git -C "$d/template.git" symbolic-ref HEAD refs/heads/main
  git -C "$tseed" push -q "$d/template.git" refs/heads/main refs/heads/pin
  echo OPEN > "$d/pr-state"
  wsha="$B"; [ "$v" = witness ] && wsha="0000000000000000000000000000000000000000"
  st_stage "$d" "$v" "$wsha"
  wit_line=""
  if [ "$v" = whand ]; then printf '{"head_sha":"%s","outcome":"READY"}\n' "$wsha" > "$d/run.json"; wit_line="WITNESS=\"$d/run.json\""; fi
  printf '# Gate report v0.8.2\n\nCommit %s.\n\nWhat was NOT tested: everything, this is a selftest.\n' "$B" > "$d/GATE-REPORT-v0.8.2.md"
  # check-all evidence: on a 0.9 line a green check-all run on the SHA, on release-0.8 the results
  # of tools/check-all.sh --strict and the .meta.json beside them (variants spoil one thing each)
  if [ "$ci" = 1 ]; then
    printf ',{"name":"check-all","status":"completed","conclusion":"success","event":"pull_request","url":"stub://check-all"}' > "$d/extra-runs"
  fi
  ca_sha="$B"; ca_clean=true; ca_skip=0; ca_exit=0; ca_cf=""; st2=pass; st2rc=0
  case "$v" in
    casha)   ca_sha="0000000000000000000000000000000000000000" ;;
    cadirty) ca_clean=false ;;
    caskip)  ca_skip=1; ca_exit=2; st2=skip; st2rc=2 ;;
    capart)  ca_cf="origin/release-0.8" ;;
  esac
  printf 'ord\tkey\tstatus\trc\tseconds\tname\n1\ttools/a.sh\tpass\t0\t1\tgate a\n2\ttools/b.sh\t%s\t%s\t1\tgate b\n' "$st2" "$st2rc" > "$d/check-all-results.tsv"
  printf '{"head_sha":"%s","clean":%s,"dirty_paths":%s,"strict":true,"changed_from":"%s","shard":"","passed":%s,"failed":0,"skipped":%s,"unselected":0,"othershard":0,"exit":%s}\n' \
    "$ca_sha" "$ca_clean" "$([ "$ca_clean" = true ] && echo 0 || echo 1)" "$ca_cf" "$((2 - ca_skip))" "$ca_skip" "$ca_exit" > "$d/check-all-results.meta.json"
  ca_line="CHECK_ALL_RESULTS=\"$d/check-all-results.tsv\""
  case "$v" in canone|cawfnorun) ca_line="" ;; esac
  [ "$ci" = 0 ] || ca_line=""
  case "$v" in ciassets|cibadsum|cibadarch|cibadprov) echo 5 > "$d/ci-attach" ;; esac
  case "$v" in cibadsum) touch "$d/ci-badsum" ;; cibadarch) touch "$d/ci-badarch" ;; cibadprov) touch "$d/prov-bad" ;; tamper) touch "$d/tamper" ;; esac
  printf 'Release notes for the selftest.\n' > "$d/notes.md"
  spec_tag="v0.8.2"   # badtag*: a TAG this script must refuse before anything else (vX.Y.Z or vX.Y.Z-rcN only)
  case "$v" in rcok) spec_tag="v0.8.2-rc1" ;; badtagrc) spec_tag="v0.8.2-rc" ;; badtagrcword) spec_tag="v0.8.2-beta1" ;; badtagnov) spec_tag="0.8.2" ;; badtagpart) spec_tag="v0.8" ;; esac
  cat > "$d/spec" <<EOF
REPO="$d/repo"
GH_REPO="example/tockmox"
TEMPLATE_REPO="example/tockmox-site-template"
REL_BRANCH="release-0.8"
TRAIN_BRANCH="train/0.8.2"
TAG="$spec_tag"
WITNESS_RUN="sel-run"
STAGE_REPORTS="$d/stage"
STAGE_SUBMITTER="ci/lab-stage"
$wit_line
TEMPLATE_PIN_PR="7"
GATE_REPORT="$d/GATE-REPORT-v0.8.2.md"
SIGNING_KEY="$PT/key"
RELEASE_NOTES="$d/notes.md"
DIST_DIR="$d/dist"
TRAIN_LOG="$d/train-log.txt"
ASSETS_WAIT=3
ASSETS_POLL=1
$ca_line
EOF
}

st_run() { # NAME [--go] -> runs the script on $PT/NAME/spec; output in $PT/NAME/out, rc in $PT/NAME/rc
  d="$PT/$1"; shift
  rc=0
  PT_STATE="$d" SITE_TEMPLATE_URL="$d/template.git" bash "$SELF" "$d/spec" "$@" > "$d/out" 2>&1 || rc=$?
  echo "$rc" > "$d/rc"
}

st_probe() { # LABEL NAME WANT-RC GREP-PATTERN
  st_rc=$(cat "$PT/$2/rc")
  if [ "$st_rc" = "$3" ] && grep -q -- "$4" "$PT/$2/out"; then
    echo "  ok  $1: exit $st_rc, output has '$4'"
  else
    echo "  SELFTEST FAIL: $1 wanted exit $3 with '$4', got exit $st_rc"; sed 's/^/        /' "$PT/$2/out" | tail -15; FAILS=1
  fi
}

st_assert() { # LABEL COMMAND...
  st_l="$1"; shift
  if "$@"; then echo "  ok  $st_l"; else echo "  SELFTEST FAIL: $st_l"; FAILS=1; fi
}

selftest_main() {
  FAILS=0
  echo "selftest: train-morning in $PT (gh is a stubbed shell function, no network; git, ssh-keygen, python3 are real)"
  rm -rf "$PT"; mkdir -p "$PT/tmp"
  export TMPDIR="$PT/tmp"   # hermetic: every mktemp of the runs under test lands here
  export GIT_CONFIG_GLOBAL=/dev/null   # hermetic: a global signing config must not reach the throwaway repos
  ssh-keygen -q -t ed25519 -N '' -C maintainer@example.com -f "$PT/key"
  # shellcheck disable=SC2329  # invoked by the child script through the exported function
  gh() { gh_stub "$@"; }
  export -f gh

  echo "selftest: refusals"
  st_fixture badtagrc badtagrc;     st_run badtagrc;    st_probe "an rc tag without its number" badtagrc 1 "TAG 'v0.8.2-rc' is not vX.Y.Z"
  st_fixture badtagrcword badtagrcword; st_run badtagrcword; st_probe "a pre-release word other than rc" badtagrcword 1 "TAG 'v0.8.2-beta1' is not vX.Y.Z"
  st_fixture badtagnov badtagnov;   st_run badtagnov;   st_probe "a tag without its leading v" badtagnov 1 "TAG '0.8.2' is not vX.Y.Z"
  st_fixture badtagpart badtagpart; st_run badtagpart;  st_probe "a tag with two parts" badtagpart 1 "TAG 'v0.8' is not vX.Y.Z"
  st_fixture witness witness;     st_run witness;     st_probe "witness head_sha differs from origin/train" witness 1 "witness mismatch"
  st_fixture notready notready;   st_run notready;    st_probe "witness outcome is NOT READY" notready 1 "outcome=NOT READY"
  st_fixture nooutcome nooutcome; st_run nooutcome;   st_probe "witness has no outcome field" nooutcome 1 "outcome=<none>"

  echo "selftest: the witness is the lab stage's own record, read by run name"
  st_fixture whand whand;           st_run whand;       st_probe "a spec that names a hand-made WITNESS file" whand 1 "a witness file made outside the lab"
  st_fixture wnorecord wnorecord;   st_run wnorecord;   st_probe "no record for the run on origin" wnorecord 1 "no lab record for run sel-run"
  st_fixture wedited wedited;       st_run wedited;     st_probe "the record was edited after the stage wrote it" wedited 1 "has 2 commits"
  st_fixture wextra wextra;         st_run wextra;      st_probe "the record's commit also changes another file" wextra 1 "also changes other files"
  st_fixture wsubmitter wsubmitter; st_run wsubmitter;  st_probe "the record was not landed by the stage" wsubmitter 1 "does not name ci/lab-stage"
  st_fixture wnoblock wnoblock;     st_run wnoblock;    st_probe "the record holds no witness block" wnoblock 1 "holds 0 lab-witness blocks"
  st_fixture wtwoblocks wtwoblocks; st_run wtwoblocks;  st_probe "the record holds two witness blocks" wtwoblocks 1 "holds 2 lab-witness blocks"
  st_fixture wrunname wrunname;     st_run wrunname;    st_probe "the witness names another run" wrunname 1 "names run 'other-run'"
  st_fixture wverdict wverdict;     st_run wverdict;    st_probe "the witness outcome disagrees with the record's heading" wverdict 1 "while its heading says NOT READY"
  st_fixture nonff nonff;         st_run nonff;       st_probe "release branch moved past the train (not fast-forwardable)" nonff 1 "not fast-forwardable"
  st_fixture forbidden forbidden; st_run forbidden;   st_probe "candidate touches docs/deployment/verify.md" forbidden 1 "may not change"
  st_fixture footer footer;       st_run footer;      st_probe "a footer-stamp-only change to verify.md (the version bump) is allowed" footer 0 "footer stamp only, allowed: docs/deployment/verify.md"
  st_fixture tagexists tagexists; st_run tagexists;   st_probe "tag v0.8.2 already on origin at another commit" tagexists 1 "already exists on origin"
  st_fixture wrongkey good; ssh-keygen -q -t ed25519 -N '' -f "$PT/otherkey"
  sed -i.bak "s|SIGNING_KEY=.*|SIGNING_KEY=\"$PT/otherkey\"|" "$PT/wrongkey/spec"; st_run wrongkey
  st_probe "signing key is not the .gitsigners key" wrongkey 1 "not the key .gitsigners vouches for"
  st_fixture noimages noimages; st_run noimages;    st_probe "the candidate has no images.txt" noimages 1 "has no images.txt"

  echo "selftest: check-all evidence (a SKIP is not green)"
  st_fixture canone canone;       st_run canone;      st_probe "release-0.8 line, no CHECK_ALL_RESULTS in the spec" canone 1 "no check-all evidence"
  st_fixture caskip caskip;       st_run caskip;      st_probe "a check-all results file with a skipped gate" caskip 1 "did not pass, and a skip is not green"
  st_fixture casha casha;         st_run casha;       st_probe "check-all results from another commit" casha 1 "it ran on 0000000000000000000000000000000000000000"
  st_fixture cadirty cadirty;     st_run cadirty;     st_probe "check-all results from a dirty checkout" cadirty 1 "checkout was not clean"
  st_fixture capart capart;       st_run capart;      st_probe "check-all results of a --changed-from run" capart 1 "not a full run"
  st_fixture cawfnorun cawfnorun; st_run cawfnorun;   st_probe "a tree with check-all.yaml and no check-all run on the SHA" cawfnorun 1 "no check-all run on"
  for n in badtagrc badtagrcword badtagnov badtagpart witness notready nooutcome whand wnorecord wedited wextra wsubmitter wnoblock wtwoblocks wrunname wverdict nonff forbidden tagexists wrongkey noimages canone caskip casha cadirty capart cawfnorun; do
    st_assert "$n: nothing merged, pushed or signed" bash -c "[ ! -f $PT/$n/gh-calls ] && [ \"\$(cat $PT/$n/pr-state)\" = OPEN ] && [ ! -f $PT/$n/GATE-REPORT-v0.8.2.md.sig ]"
  done

  echo "selftest: report-only prints without acting"
  st_fixture good good; A=$(git -C "$PT/good/origin.git" rev-parse refs/heads/release-0.8); B=$(git -C "$PT/good/origin.git" rev-parse refs/heads/train/0.8.2)
  st_run good
  st_probe "report-only exits 0" good 0 "REPORT DONE: 9 actions would run"
  st_probe "it reads the witness from the stage's record by run name" good 0 "lab record: qa/stage-runs/sel-run.md on origin/main, written once by ci/lab-stage"
  st_probe "it reads the check-all results as evidence" good 0 "check-all: 2 gates passed on $B, clean checkout"
  st_probe "it says it would read the Release back" good 0 "would wait up to 3s for every asset"
  st_probe "it prints the fast-forward push" good 0 "would run: \$ git -C .*push origin $B:refs/heads/release-0.8"
  st_probe "it prints the signed tag" good 0 "would run: .*tag -s v0.8.2"
  st_probe "it prints the release with --verify-tag" good 0 "would run: \$ gh release create v0.8.2 .*--verify-tag"
  st_assert "a final's Release is not marked a pre-release" bash -c "! grep 'gh release create v0.8.2 ' $PT/good/out | grep -q -e --prerelease"
  st_assert "origin/release-0.8 untouched" test "$(git -C "$PT/good/origin.git" rev-parse refs/heads/release-0.8)" = "$A"
  st_assert "no tag on origin" bash -c "! git -C $PT/good/origin.git rev-parse -q --verify refs/tags/v0.8.2 >/dev/null"
  st_assert "template PR not merged" test "$(cat "$PT/good/pr-state")" = OPEN
  st_assert "no .sig, no dist, no log line" bash -c "[ ! -f $PT/good/GATE-REPORT-v0.8.2.md.sig ] && [ ! -d $PT/good/dist ] && [ ! -f $PT/good/train-log.txt ]"

  echo "selftest: --go against the throwaway origin (gh stubbed), then a second --go that skips everything"
  st_run good --go
  st_probe "--go exits 0" good 0 "DONE. v0.8.2 is cut: 9 actions"
  st_probe "it read the Release back before DONE" good 0 "PUBLISHED AND VERIFIED v0.8.2"
  st_probe "... SHA256SUMS from the Release is the one built here" good 0 "and it is the SHA256SUMS built here"
  st_probe "... the archive is git archive of the SHA" good 0 "tockmox-0.8.2.tar.gz is git archive of $B"
  st_assert "VERIFIED comes before DONE" bash -c "[ \$(grep -n 'PUBLISHED AND VERIFIED' $PT/good/out | cut -d: -f1) -lt \$(grep -n 'DONE. v0.8.2' $PT/good/out | cut -d: -f1) ]"
  st_assert "origin/release-0.8 fast-forwarded to the candidate" test "$(git -C "$PT/good/origin.git" rev-parse refs/heads/release-0.8)" = "$B"
  st_assert "tag v0.8.2 on origin at the candidate" test "$(git -C "$PT/good/origin.git" rev-parse 'refs/tags/v0.8.2^{commit}')" = "$B"
  st_assert "tag verifies against .gitsigners" bash -c "git -C $PT/good/repo -c gpg.format=ssh -c gpg.ssh.allowedSignersFile=$PT/good/repo/.gitsigners verify-tag v0.8.2 >/dev/null 2>&1"
  st_assert "template PR merged and template main pins v0.8.2" bash -c "[ \"\$(cat $PT/good/pr-state)\" = MERGED ] && git -C $PT/good/template.git show main:README.md | grep -q 'Pinned to \*\*v0.8.2\*\*'"
  st_assert "gate report signature verifies (namespace file)" bash -c "ssh-keygen -Y verify -f $PT/good/repo/.gitsigners -I maintainer@example.com -n file -s $PT/good/GATE-REPORT-v0.8.2.md.sig < $PT/good/GATE-REPORT-v0.8.2.md >/dev/null 2>&1"
  st_assert "SHA256SUMS verifies the archive" bash -c "cd $PT/good/dist && $(sha256_tool) -c SHA256SUMS >/dev/null 2>&1 && tar tzf tockmox-0.8.2.tar.gz | grep -q '^tockmox-0.8.2/CHANGELOG.md'"
  st_assert "release created with --verify-tag and the five attachments" bash -c "grep -q -- '--verify-tag' $PT/good/gh-calls && python3 -I -c 'import json,sys; a=sorted(x[\"name\"] for x in json.load(open(sys.argv[1]))[\"assets\"]); sys.exit(0 if a==[\"GATE-REPORT-v0.8.2.md\",\"GATE-REPORT-v0.8.2.md.sig\",\"SHA256SUMS\",\"images.txt\",\"tockmox-0.8.2.tar.gz\"] else 1)' $PT/good/release.json"
  st_assert "the attached images.txt is the tag's own" bash -c "git -C $PT/good/repo show v0.8.2:images.txt | cmp -s - $PT/good/dist/images.txt"
  st_assert "order: merge first, release last" bash -c "[ \"\$(sed -n 1p $PT/good/gh-calls)\" = merge ] && [ \"\$(tail -1 $PT/good/gh-calls | cut -c1-14)\" = 'release create' ]"
  st_assert "one log line with minutes and the action count" bash -c "[ \$(wc -l < $PT/good/train-log.txt) -eq 1 ] && grep -q ' go [0-9]*min 9actions' $PT/good/train-log.txt"
  st_run good --go
  st_probe "second --go skips every step" good 0 "DONE. v0.8.2 is cut: 0 actions"
  st_probe "... and still reads the Release back" good 0 "PUBLISHED AND VERIFIED v0.8.2"
  st_assert "second run appended its own log line" test "$(wc -l < "$PT/good/train-log.txt")" -eq 2
  st_run good
  st_probe "report-only on a published Release verifies it for real (it only reads)" good 0 "PUBLISHED AND VERIFIED v0.8.2"

  echo "selftest: an rc tag (vX.Y.Z-rcN) is cut through this script, as a pre-release"
  st_fixture rcok rcok;           st_run rcok
  st_probe "report-only accepts v0.8.2-rc1" rcok 0 "REPORT DONE: 9 actions would run"
  st_probe "the re-pin PR is checked against the rc tag" rcok 0 "PR head pins v0.8.2-rc1"
  st_probe "it prints the signed rc tag" rcok 0 "would run: .*tag -s v0.8.2-rc1 "
  st_probe "the rc Release is a pre-release" rcok 0 "would run: \$ gh release create v0.8.2-rc1 .*--prerelease"

  echo "selftest: after publish, an archive that is not what was built stops the run before DONE"
  st_fixture tamper tamper
  st_run tamper --go
  st_probe "release-0.8: another commit's archive with a matching SHA256SUMS on the Release" tamper 1 "differs from the one built here"
  st_assert "tamper: no DONE and no log line" bash -c "! grep -q 'DONE. v0.8.2' $PT/tamper/out && [ ! -f $PT/tamper/train-log.txt ]"

  echo "selftest: a line whose tree has release-assets.yaml leaves the archive and SHA256SUMS to CI"
  st_fixture ciassets ciassets
  st_run ciassets
  st_probe "report-only: two fewer actions (no archive, no SHA256SUMS)" ciassets 0 "REPORT DONE: 7 actions would run"
  st_probe "it says CI builds them" ciassets 0 "built from the tag by release-assets.yaml"
  st_run ciassets --go
  st_probe "check-all.yaml in the tree makes check-all required, and its run is the evidence" ciassets 0 "check-all: success on"
  st_probe "--go exits 0 with seven actions" ciassets 0 "DONE. v0.8.2 is cut: 7 actions"
  st_probe "it waits for the workflow's assets" ciassets 0 "waiting for: tockmox-0.8.2.tar.gz SHA256SUMS tockmox-0.8.2.tar.gz.intoto.jsonl"
  st_probe "it verifies the provenance from the attached bundle" ciassets 0 "provenance verifies: gh attestation verify tockmox-0.8.2.tar.gz --bundle"
  st_probe "it verifies the CI-built archive is git archive of the SHA" ciassets 0 "tockmox-0.8.2.tar.gz is git archive of"
  st_probe "and says so before DONE" ciassets 0 "PUBLISHED AND VERIFIED v0.8.2"
  st_assert "no archive or SHA256SUMS built locally" bash -c "[ ! -e $PT/ciassets/dist/tockmox-0.8.2.tar.gz ] && [ ! -e $PT/ciassets/dist/SHA256SUMS ]"
  st_assert "release created with the gate report, its signature and images.txt only" bash -c "grep '^release create' $PT/ciassets/gh-calls | grep -q 'GATE-REPORT-v0.8.2.md.sig' && ! grep '^release create' $PT/ciassets/gh-calls | grep -q -e 'tar.gz' -e SHA256SUMS"
  st_run ciassets --go
  st_probe "second --go skips every step" ciassets 0 "DONE. v0.8.2 is cut: 0 actions"

  echo "selftest: after publish on a 0.9 line, each way the Release can be wrong stops the run before DONE"
  st_fixture cinever cinever;     st_run cinever --go;    st_probe "the workflow never attaches its files" cinever 1 "still lacks: tockmox-0.8.2.tar.gz SHA256SUMS tockmox-0.8.2.tar.gz.intoto.jsonl"
  st_fixture cibadsum cibadsum;   st_run cibadsum --go;   st_probe "SHA256SUMS on the Release does not verify the archive" cibadsum 1 "does not verify tockmox-0.8.2.tar.gz"
  st_fixture cibadarch cibadarch; st_run cibadarch --go;  st_probe "the archive is another commit's, with a SHA256SUMS that matches it" cibadarch 1 "says it was archived from"
  st_fixture cibadprov cibadprov; st_run cibadprov --go;  st_probe "the provenance does not verify" cibadprov 1 "gh attestation verify refuses"
  for n in cinever cibadsum cibadarch cibadprov; do
    st_assert "$n: NOT verified is said, no DONE, no log line" bash -c "grep -q 'NOT verified; do not announce it' $PT/$n/out && ! grep -q 'DONE. v0.8.2' $PT/$n/out && [ ! -f $PT/$n/train-log.txt ]"
  done

  if [ "$FAILS" = 0 ]; then echo "train-morning --selftest: PASSED"; exit 0; fi
  echo "train-morning --selftest: FAILED"; exit 1
}

# ---------------------------------------------------------------- dispatch
case "${1:-}" in
  --selftest) selftest_main ;;
  "") usage ;;
  *) run_main "$@" ;;
esac
