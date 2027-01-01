#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. Groups R1-R21: install/forge-restore.sh, reached as
# `tockmox-install.sh --restore-from ...` and `tockmox-install.sh repair-forge`.
#
# HERMETIC. Every case but R20 and R21 is a refusal, or a dry run, and each one comes before
# any contact with a cluster: the assertion that matters is that the shims' call log
# holds no kubectl or helm call at all. R20 goes on to the repair's compare of Argo
# CD's Applications, with bootstrap-forge stood in for: what it checks is the
# script's own reading of those Applications, not the forge install. The copy and the kit are REAL: a site
# repository committed and bundled with git, its SHA-256 written the way the off-site
# job writes it, and a kit encrypted with openssl the way bootstrap-forge writes it,
# carrying a sealing key backup encrypted the way bootstrap-secrets writes one. The
# path that installs and seeds a forge was run on a lab cluster; a
# shim that answered a forge would only prove that the shim agrees with the script.

RS="$WORK/restore"; mkdir -p "$RS"
# run.sh puts a failing `git` stub first on PATH for the generator's tests; these cases
# need the real one (the copy is a real bundle), so they take the stub back off.
RS_PATH="${PATH//$STUB:/}"
RS_URL="http://tockmox-forge-http.tockmox-forge.svc.cluster.local:3000/tockmox/site.git"
RS_SEAL_MARKER="# tockmox-sealed-secrets-key-backup v1"
RS_KIT_MARKER="# tockmox-recovery-kit v1"

rs_enc() { "$REAL_OPENSSL" enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass "file:$1"; }
rs_sha() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

# rs_case NAME [external] [AGE_EPOCH] -> $D with inputs/{pass,wrongpass}, a bundle and its .sha256, and a kit
rs_case() {
  D="$RS/$1"; rm -rf "$D"; mkdir -p "$D/state" "$D/tmp" "$D/inputs" "$D/out" "$D/kits" "$D/media"
  cp -R "$SITE_C/tockmox-site" "$D/site"
  if [ "${2:-built-in}" = built-in ]; then
    grep -rl PLACEHOLDER_SITE_REPO_URL "$D/site" | while IFS= read -r f; do
      sed "s|PLACEHOLDER_SITE_REPO_URL|$RS_URL|g" "$f" > "$f.tmp" && mv "$f.tmp" "$f"
    done
  fi
  when="${3:-$(date +%s)}"
  ( export PATH="$RS_PATH"; cd "$D/site" && git init -q -b main && git add -A \
      && GIT_AUTHOR_DATE="@$when +0000" GIT_COMMITTER_DATE="@$when +0000" \
         git -c user.name=t -c user.email=t@example.invalid commit -q -m "test site" )
  PATH="$RS_PATH" git -C "$D/site" bundle create "$D/media/site.bundle" HEAD refs/heads/main >/dev/null 2>&1
  printf '%s  site.bundle\n' "$(rs_sha "$D/media/site.bundle")" > "$D/media/site.bundle.sha256"
  printf 'KITPASS-%s\n' "$1" > "$D/inputs/pass"
  printf 'NOT-THE-PASS\n' > "$D/inputs/wrongpass"
  printf '%s\napiVersion: v1\nkind: Secret\n' "$RS_SEAL_MARKER" | rs_enc "$D/inputs/pass" > "$D/inputs/seal.enc"
  { printf '%s\ncreated: 20261102T000000Z\nsite: tockmox-site\nrepository: %s\n' "$RS_KIT_MARKER" "$RS_URL"
    printf '=== app.ini\n[security]\nSECRET_KEY = x\n=== forge-admin\ntockmox-admin\npw\n'
    printf '=== sealed-secrets.key.enc (base64)\n'; base64 < "$D/inputs/seal.enc"
    printf '=== end\n'; } | rs_enc "$D/inputs/pass" > "$D/kits/old.kit"
  : > "$D/state/calls.log"
}
RS_STATUS=0
rs_run() {
  set +e
  ( cd "$D" && env PATH="$SHIMS:$RS_PATH" FAKE_STATE="$D/state" REAL_OPENSSL="$REAL_OPENSSL" \
      TMPDIR="$D/tmp" NO_COLOR=1 bash "$INSTALLER" "$@" ) >"$D/out/stdout" 2>"$D/out/stderr"
  RS_STATUS=$?
  set -e
}
rs_err() { cat "$D/out/stderr"; }
rs_cluster_calls() { grep -cE '^(kubectl|helm) ' "$D/state/calls.log" || true; }
RS_KIT=(--kit kits/old.kit --passphrase-file inputs/pass --kit-out kits/new.kit)

# R1. A rebuild needs the kit: it carries the sealing key every SealedSecret needs.
rs_case r1
rs_run --restore-from file:media/site.bundle --kit-out kits/new.kit --passphrase-file inputs/pass --dry-run
assert_artifact "R1 a rebuild without --kit is refused, naming the sealing key" \
  "echo $RS_STATUS; rs_err | grep -c -- '--kit FILE is required'" "$(printf '1\n1')"

# R2. A copy carried in on media is checked against its SHA-256: a changed byte stops it.
rs_case r2
printf 'x' >> "$D/media/site.bundle"
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --dry-run
assert_artifact "R2 a tampered file copy is refused on its SHA-256" \
  "echo $RS_STATUS; rs_err | grep -c 'corrupt or was changed. Nothing was installed'" "$(printf '1\n1')"
assert_artifact "R2 ... before any kubectl or helm call" "rs_cluster_calls" "0"

# R3. A corrupt bundle whose checksum was recomputed still fails git's own check.
rs_case r3
# Cut off its last 100 bytes: the header survives (so `git bundle verify` alone would
# pass, measured) and the pack's objects and trailer do not.
head -c "$(( $(wc -c < "$D/media/site.bundle") - 100 ))" "$D/media/site.bundle" > "$D/media/cut.bundle"
printf '%s  site.bundle\n' "$(rs_sha "$D/media/cut.bundle")" > "$D/media/cut.bundle.sha256"
rs_run --restore-from file:media/cut.bundle "${RS_KIT[@]}" --dry-run
assert_artifact "R3 a cut-short bundle is refused (git reads every object, not only the header)" \
  "echo $RS_STATUS; rs_err | grep -c 'git does not accept the copy as a bundle'" "$(printf '1\n1')"

# R4. A copy with no checksum beside it, and none given, is not trusted.
rs_case r4; rm -f "$D/media/site.bundle.sha256"
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --dry-run
assert_artifact "R4 a file copy with no checksum is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'not trusted unchecked'" "$(printf '1\n1')"

# R5. The wrong passphrase stops the run before anything is installed.
rs_case r5
rs_run --restore-from file:media/site.bundle --kit kits/old.kit --passphrase-file inputs/wrongpass --kit-out kits/new.kit --dry-run
assert_artifact "R5 a wrong kit passphrase is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'the kit did not open whole'" "$(printf '1\n1')"
assert_artifact "R5 ... before any kubectl or helm call, and no new kit" \
  "rs_cluster_calls; [ -e '$D/kits/new.kit' ] && echo kit || echo no-kit" "$(printf '0\nno-kit')"

# R6. The kit opens but its sealing key backup does not open with the key given.
rs_case r6
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --key-passphrase-file inputs/wrongpass --dry-run
assert_artifact "R6 a sealing key backup that does not open is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'sealing key backup does not open'" "$(printf '1\n1')"

# R7. A copy of a site generated for another forge is not a built-in-forge site.
rs_case r7 external
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --dry-run
assert_artifact "R7 a copy that does not name the built-in forge is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'does not name the built-in forge'" "$(printf '1\n1')"

# R8. A good copy and kit: the dry run checks both, names the copy's age, writes nothing.
rs_case r8
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R8 a dry run checks the copy and the kit and plans the rebuild" \
  "echo $RS_STATUS; grep -c 'file copy matches its SHA-256' '$D/out/stdout'; grep -c 'kit opened' '$D/out/stdout'; grep -c 'Plan (dry run, nothing changed)' '$D/out/stdout'" \
  "$(printf '0\n1\n1\n1')"
assert_artifact "R8 ... names the copy's age and says what is not restored" \
  "grep -c \"the copy's main: .* min old\" '$D/out/stdout'; grep -c 'the review history is not restored' '$D/out/stdout'" "$(printf '1\n1')"
assert_artifact "R8 ... with no kubectl or helm call and no new kit" \
  "rs_cluster_calls; [ -e '$D/kits/new.kit' ] && echo kit || echo no-kit" "$(printf '0\nno-kit')"

# R9. An old copy is named with its age and called out.
rs_case r9 built-in "$(( $(date +%s) - 3 * 86400 ))"
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R9 a three-day-old copy is named with its age and called out" \
  "echo $RS_STATUS; grep -c '(3 days old;' '$D/out/stdout'; grep -c 'older than --max-age-hours 24' '$D/out/stdout' '$D/out/stderr' | awk -F: '{s+=\$2} END {print s}'" \
  "$(printf '0\n1\n1')"

# R10. --site-out is never written over: it may be the operator's working copy.
rs_case r10; mkdir -p "$D/restored"
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R10 an existing --site-out is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'already exists'" "$(printf '1\n1')"

# R11. repair-forge needs no old kit, but always writes a new one.
rs_case r11
rs_run repair-forge --restore-from file:media/site.bundle --passphrase-file inputs/pass --no-sealing-key-backup --dry-run
assert_artifact "R11 repair-forge without --kit-out is refused (the new forge has new secrets)" \
  "echo $RS_STATUS; rs_err | grep -c -- '--kit-out FILE is required'" "$(printf '1\n1')"
rs_case r11b
rs_run repair-forge --restore-from file:media/site.bundle --kit-out kits/new.kit --passphrase-file inputs/pass --no-sealing-key-backup --dry-run
assert_artifact "R11 repair-forge's dry run plans a forge-only reinstall, touching no cluster" \
  "echo $RS_STATUS; grep -c 'nothing else is touched' '$D/out/stdout'; rs_cluster_calls" "$(printf '0\n1\n0')"

# R11c. A repair removes the old forge before it calls bootstrap-forge, so a sealing-key
# backup that is not bootstrap-secrets' encrypted export must be refused HERE, before
# any cluster contact, not by bootstrap-forge after the old forge is gone.
rs_case r11c
printf 'apiVersion: v1\nitems:\n- data:\n    tls.key: AAAA\n' > "$D/inputs/seal-yaml"
rs_run repair-forge --restore-from file:media/site.bundle --kit-out kits/new.kit --passphrase-file inputs/pass --sealing-key-backup inputs/seal-yaml
assert_artifact "R11c repair-forge refuses a plain YAML key export before touching the cluster" \
  "echo $RS_STATUS; rs_err | grep -c 'is not bootstrap-secrets. encrypted key export'; rs_cluster_calls" "$(printf '1\n1\n0')"
# R11d. The same check on a passphrase-sealed export, with the tr of macOS (mac_tr, F6c).
rs_case r11d; mac_tr
RS_PATH="$D/bin:$RS_PATH" rs_run repair-forge --restore-from file:media/site.bundle --kit-out kits/new.kit --passphrase-file inputs/pass --sealing-key-backup inputs/seal-bytes --dry-run
assert_artifact "R11d a passphrase-sealed export passes repair-forge's check with the tr of macOS" \
  "echo $RS_STATUS; rs_err | grep -cE 'Illegal byte|encrypted key export' || true" "$(printf '0\n0')"

# R12. --restore-from offsite with no destination named has nowhere to read from.
rs_case r12
rs_run --restore-from offsite "${RS_KIT[@]}" --dry-run
assert_artifact "R12 --restore-from offsite without a destination is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'needs the destination the off-site job wrote to'" "$(printf '1\n1')"


# R13. The new kit never overwrites a kit: not an existing file, not the one being restored from.
rs_case r13; : > "$D/kits/new.kit"
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --dry-run
assert_artifact "R13 an existing --kit-out is refused (it may be the only kit)" \
  "echo $RS_STATUS; rs_err | grep -c 'Refusing to overwrite a recovery kit'" "$(printf '1\n1')"
rs_case r13b
rs_run --restore-from file:media/site.bundle --kit kits/old.kit --passphrase-file inputs/pass --kit-out kits/old.kit --dry-run
assert_artifact "R13 --kit-out naming the kit being restored from is refused" \
  "echo $RS_STATUS; rs_err | grep -c -E 'already exists|names the kit this run is restoring from'" "$(printf '1\n1')"


# R14-R19: the forge dump that brings the review history back. A small, real v1
# dump (one pull request with a review, a review comment and a comment), packed and summed
# the way the off-site job writes it, carried in beside the copy with --dump.
# rs_dump [REPOSITORY] [PULL-REQUESTS-COUNT] -> $D/media/dump.tar.gz and its .sha256
rs_dump() {
  local x="$D/dumpsrc"; rm -rf "$x"; mkdir -p "$x"
  printf 'format tockmox-forge-dump v1\nrepository %s\ncreated 20261108T020000Z\nforge-main 0000000\npull-requests %s\nreviews 1\nreview-comments 1\nissue-comments 1\n' \
    "${1:-tockmox/site}" "${2:-1}" > "$x/MANIFEST"
  printf '[{"number":1,"title":"change 1","body":"why","state":"closed","merged":true,"merged_at":"2026-11-07T00:00:00Z","created_at":"2026-11-06T00:00:00Z","user":{"login":"dev"}}]' > "$x/pulls-1.json"
  printf '[{"id":10,"user":{"login":"approver"},"state":"APPROVED","body":"ok","submitted_at":"2026-11-06T01:00:00Z"}]' > "$x/reviews-1-1.json"
  printf '[{"id":20,"path":"a.yaml","line":1,"user":{"login":"approver"},"body":"nit","created_at":"2026-11-06T01:00:00Z"}]' > "$x/review-comments-1-10.json"
  printf '[{"id":30,"issue_url":"http://forge/api/v1/repos/tockmox/site/issues/1","user":{"login":"dev"},"body":"thanks","created_at":"2026-11-06T02:00:00Z"}]' > "$x/issue-comments-1.json"
  tar -C "$x" -czf "$D/media/dump.tar.gz" .
  printf '%s  dump.tar.gz\n' "$(rs_sha "$D/media/dump.tar.gz")" > "$D/media/dump.tar.gz.sha256"
}

# R14. A good dump: the dry run checks it, names what it holds and its age, plans the restore.
rs_case r14; rs_dump
rs_run --restore-from file:media/site.bundle --dump media/dump.tar.gz "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R14 a good dump is checked, named and planned" \
  "echo $RS_STATUS; grep -c 'forge dump: 20261108T020000Z of tockmox/site: 1 pull requests, 1 reviews, 1 review comments, 1 issue comments (.* old)' '$D/out/stdout'; grep -c 'restore the review history from the forge dump as closed issues' '$D/out/stdout'" \
  "$(printf '0\n1\n1')"
assert_artifact "R14 ... with no kubectl or helm call" "rs_cluster_calls" "0"

# R15. A dump that does not match its checksum is refused, like a copy that does not.
rs_case r15; rs_dump; printf 'x' >> "$D/media/dump.tar.gz"
rs_run --restore-from file:media/site.bundle --dump media/dump.tar.gz "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R15 a changed dump is refused before any cluster contact" \
  "echo $RS_STATUS; rs_err | grep -c \"the forge dump's SHA-256 is .*Nothing was installed\"; rs_cluster_calls" "$(printf '1\n1\n0')"

# R16. No dump given: a warning, not a refusal, and the dry run still plans the rebuild.
rs_case r16
rs_run --restore-from file:media/site.bundle "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R16 no dump warns that the review history is not restored, and the dry run passes" \
  "echo $RS_STATUS; grep -c 'no forge dump at the media (no --dump given): the review history is not restored' '$D/out/stdout'; grep -c 'restore the review history' '$D/out/stdout'" \
  "$(printf '0\n1\n0')"

# R17. A dump of another site's repository is refused.
rs_case r17; rs_dump other/site
rs_run --restore-from file:media/site.bundle --dump media/dump.tar.gz "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R17 a dump of another repository is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'the forge dump is of other/site, not tockmox/site'" "$(printf '1\n1')"

# R18. --no-review-history reads no dump and says so; it cannot be given with --dump.
rs_case r18
rs_run --restore-from file:media/site.bundle --no-review-history "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R18 --no-review-history says the review history is not restored" \
  "echo $RS_STATUS; grep -c 'review history: not restored (--no-review-history)' '$D/out/stdout'" "$(printf '0\n1')"
rs_case r18b; rs_dump
rs_run --restore-from file:media/site.bundle --dump media/dump.tar.gz --no-review-history "${RS_KIT[@]}" --dry-run
assert_artifact "R18 --dump with --no-review-history is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'do not go together'" "$(printf '1\n1')"

# R19. A dump whose MANIFEST counts do not match what it holds is refused (cut short or changed).
rs_case r19; rs_dump tockmox/site 2
rs_run --restore-from file:media/site.bundle --dump media/dump.tar.gz "${RS_KIT[@]}" --site-out ./restored --dry-run
assert_artifact "R19 a dump that does not read whole is refused" \
  "echo $RS_STATUS; rs_err | grep -c 'the forge dump does not read whole: MANIFEST says pull-requests 2, but 1 were read'" "$(printf '1\n1')"

# R20. The repair stage itself, reached hermetically. The route is a copy of install/
# whose bootstrap-forge.sh is a stand-in that only records its call (installing and
# seeding a real forge was run on a lab cluster, as above); the shims answer Argo CD's
# Applications. The case is the compare after the forge is back: one read of an
# Application caught mid-sync (Progressing) is not a change, so repair reads again
# SETTLE_S later and reports only what differs on both reads.
rs_repair_route() {  # -> $D/inst: install/ with a bootstrap-forge.sh that records its call
  rm -rf "$D/inst"; cp -R "$(dirname "$INSTALLER")" "$D/inst"
  cat > "$D/inst/bootstrap-forge.sh" <<'STAND_IN'
#!/usr/bin/env bash
printf 'bootstrap-forge %s\n' "$*" >> "$FAKE_STATE/calls.log"
STAND_IN
  mkdir -p "$D/state/cluster/ns"; : > "$D/state/cluster/ns/argocd"
}
RS_REPAIR=(repair-forge --restore-from file:media/site.bundle --kit-out kits/new.kit --passphrase-file inputs/pass
  --no-sealing-key-backup --no-review-history --context lab-test --yes-context lab-test --yes-server https://192.0.2.10:6443)
rs_out() { cat "$D/out/stdout" "$D/out/stderr"; }
rs_case r20; rs_repair_route; echo flicker > "$D/state/apps-mode"
INSTALLER="$D/inst/tockmox-install.sh" TOCKMOX_TEST_POLL_S=0 rs_run "${RS_REPAIR[@]}"
assert_artifact "R20 the repair route reaches the compare: the forge is seeded and the repair ends done" \
  "echo $RS_STATUS; grep -c '^bootstrap-forge ' '$D/state/calls.log'; rs_out | grep -c 'the forge was repaired from the copy at'" \
  "$(printf '0\n1\n1')"
assert_artifact "R20 an Application Progressing on one read, then Synced and Healthy, is read again and reported as no change" \
  "cat '$D/state/apps-reads'; rs_out | grep -c 'read the same revision and health as before'; rs_out | grep -c 'differs from before the repair' || true" \
  "$(printf '3\n1\n0')"
rs_case r20b; rs_repair_route; echo flip > "$D/state/apps-mode"
INSTALLER="$D/inst/tockmox-install.sh" TOCKMOX_TEST_POLL_S=0 rs_run "${RS_REPAIR[@]}"
assert_artifact "R20 an Application that differs on both reads is still reported, as it reads now" \
  "echo $RS_STATUS; cat '$D/state/apps-reads'; rs_out | grep -c 'differs from before the repair'; rs_out | grep -c '^ *> tockmox-ai Synced Progressing\$'" \
  "$(printf '0\n3\n1\n1')"

# R21. A repair deletes the forge's whole volume and seeds only tockmox/site, so it must not take
# another repository with it unasked. The shims answer the forge's release, its volume claim and
# what is on it; each case reads what was uninstalled or deleted from the call log.
rs_forge() {  # PHASE [REPOSITORY...]: a forge whose volume reads PHASE and holds these; none given: it cannot be asked
  local phase="$1" r; shift
  rs_repair_route; echo settle > "$D/state/apps-mode"; printf '%s' "$phase" > "$D/state/forge-pvc"
  [ $# -gt 0 ] || return 0
  printf 1 > "$D/state/forge-ready"
  PATH="$RS_PATH" git -C "$D/site" rev-parse HEAD > "$D/state/forge-main"
  for r in "$@"; do printf '/data/git/gitea-repositories/%s.git\n' "$r"; done > "$D/state/forge-repos"
}
rs_repair() { INSTALLER="$D/inst/tockmox-install.sh" TOCKMOX_TEST_POLL_S=0 rs_run "${RS_REPAIR[@]}" "$@"; }
# exit code, then how many: helm uninstalls, claim deletions, new forges seeded
rs_done() { echo "$RS_STATUS"; for w in '^helm .*uninstall' '^kubectl .*delete pvc' '^bootstrap-forge '; do grep -cE -- "$w" "$D/state/calls.log" || true; done; }
RS_KEPT="$(printf '1\n0\n0\n0')"; RS_REPAIRED="$(printf '0\n1\n1\n1')"

rs_case r21; rs_forge Bound tockmox/site ana/notes ana/notes.wiki; rs_repair --force
assert_artifact "R21 --force on a forge that holds other repositories deletes nothing" "rs_done" "$RS_KEPT"
assert_artifact "R21 ... names each of them, not the site's own, and names the flag" \
  "rs_err | grep -cE '^ +(ana/notes|ana/notes[.]wiki)\$'; rs_err | grep -cE '^ +tockmox/site\$' || true; rs_err | grep -c 'Nothing has been changed yet'; rs_err | grep -c -- '--delete-other-repos'" "$(printf '2\n0\n1\n1')"
rs_case r21b; rs_forge Bound tockmox/site ana/notes; rs_repair --force --delete-other-repos
assert_artifact "R21 with --delete-other-repos the repair goes on, and says what it deletes" \
  "rs_done; rs_out | grep -cE '^ +ana/notes\$'" "$(printf '%s\n1' "$RS_REPAIRED")"
rs_case r21c; rs_forge Bound tockmox/site tockmox/charts; rs_repair --force
assert_artifact "R21 the charts repository of a disconnected site is one of them: a repair does not put it back" \
  "rs_done; rs_err | grep -cE '^ +tockmox/charts\$'; rs_err | grep -c 'airgap.md'" "$(printf '%s\n1\n1' "$RS_KEPT")"
rs_case r21d; rs_forge Bound tockmox/site; rs_repair --force
assert_artifact "R21 a forge that holds only the site's repository is repaired as before" "rs_done" "$RS_REPAIRED"
rs_case r21e; rs_forge Bound; rs_repair --force
assert_artifact "R21 a forge that cannot be asked: --force alone deletes nothing, and says so and what would be lost" \
  "rs_done; rs_err | grep -c 'Nothing has been changed yet'; rs_err | grep -c 'They could not be listed'" "$(printf '%s\n1\n1' "$RS_KEPT")"
# The command it prints is the way on, as printed: run it, from the same directory.
RS_NEXT="$(rs_err | sed -n 's/^ *\(bash .*tockmox-install[.]sh repair-forge .*--delete-other-repos.*\)$/\1/p')"
: > "$D/state/calls.log"; RS_STATUS=0
( cd "$D" && env PATH="$SHIMS:$RS_PATH" FAKE_STATE="$D/state" REAL_OPENSSL="$REAL_OPENSSL" TMPDIR="$D/tmp" NO_COLOR=1 \
    TOCKMOX_TEST_POLL_S=0 bash -c "$RS_NEXT" ) >"$D/out/stdout" 2>"$D/out/stderr" || RS_STATUS=$?
assert_artifact "R21 ... and the command it prints, pasted as it stands, repairs the forge" "rs_done" "$RS_REPAIRED"
rs_case r21f; rs_forge Bound; rs_repair --force --delete-other-repos
assert_artifact "R21 ... and both flags are the way on for a forge that is dead" "rs_done" "$RS_REPAIRED"
rs_case r21g; rs_forge Bound; rs_repair --delete-other-repos
assert_artifact "R21 ... --delete-other-repos does not stand in for --force" "rs_done" "$RS_KEPT"
rs_case r21h; rs_forge Lost; rs_repair
assert_artifact "R21 a volume that is already lost needs neither flag" "rs_done" "$RS_REPAIRED"
rs_case r21i; rs_forge error; rs_repair --force
assert_artifact "R21 a volume whose state cannot be read is not taken for one that is gone" "rs_done" "$RS_KEPT"
# Behind the copy: the forge still answers, so a repair without --force stops here as well.
rs_behind() {  # REPOSITORY...: a forge that answers, and a copy one commit ahead of it
  rs_forge Bound "$@"
  PATH="$RS_PATH" git -C "$D/site" -c user.name=t -c user.email=t@example.invalid commit -q --allow-empty -m newer
  PATH="$RS_PATH" git -C "$D/site" bundle create "$D/media/site.bundle" HEAD refs/heads/main >/dev/null 2>&1
  printf '%s  site.bundle\n' "$(rs_sha "$D/media/site.bundle")" > "$D/media/site.bundle.sha256"
}
rs_case r21j; rs_behind tockmox/site; rs_repair
assert_artifact "R21 a forge behind the copy is not replaced without --force, and the refusal says what a repair would lose" \
  "rs_done; rs_err | grep -c 'is older than the copy'; rs_err | grep -c 'Nothing has been changed yet'; rs_err | grep -cE -- ' --force\$'" "$(printf '%s\n1\n1\n1' "$RS_KEPT")"
rs_case r21k; rs_behind tockmox/site; rs_repair --force
assert_artifact "R21 ... and with --force it is repaired" "rs_done" "$RS_REPAIRED"
rs_case r21l; rs_behind tockmox/site ana/notes; rs_repair --force
assert_artifact "R21 ... and --force there still does not take another repository with it" "rs_done" "$RS_KEPT"
# R22. The signing probe, before the bucket is read. A stand-in curl answers --help as a curl with
# --aws-sigv4 does, sends the header on the probe or not, and answers 400 to the read. The probe's
# request reaches a loopback listener of the script's own.
rs_curl_standin() {  # FILE HEADER-LINE: a curl stand-in; the probe's request carries HEADER-LINE, or none if it is empty
  mkdir -p "$(dirname "$1")"
  cat > "$1" <<EOS
#!/usr/bin/env bash
[[ "\$1" == --help ]] && { echo "     --aws-sigv4 <provider1[:provider2[:region[:service]]]>"; exit 0; }
[[ "\$1" == --version ]] && { echo "curl 8.5.0 (stand-in)"; exit 0; }
cat >/dev/null
[[ " \$* " == *" -w "* ]] && { printf 400; exit 0; }
url="\${*: -1}"; port="\${url#http://127.0.0.1:}"; port="\${port%%/*}"
printf 'GET /probe HTTP/1.1\r\nHost: 127.0.0.1\r\n$2Connection: close\r\n\r\n' > "/dev/tcp/127.0.0.1/\$port"
EOS
  chmod +x "$1"
}
RS_BUCKET_ARGS=(--restore-from offsite --offsite-s3-endpoint https://s3.example.invalid \
  --offsite-s3-bucket copies --offsite-s3-credentials inputs/s3)
rs_case r22a; rs_curl_standin "$D/nosig/curl" ""
printf 'ACCESS-ID\nSECRET-KEY\n' > "$D/inputs/s3"
RS_PATH="$D/nosig:$RS_PATH" rs_run "${RS_BUCKET_ARGS[@]}" "${RS_KIT[@]}" --dry-run
assert_artifact "R22 a curl that sends no X-Amz-Content-Sha256 header stops before the bucket, and says a newer curl does" \
  "echo $RS_STATUS; rs_err | grep -ci 'a newer curl does'; rs_err | grep -c -- '--restore-from file:PATH'; rs_err | grep -c 'HTTP 400'; rs_cluster_calls" "$(printf '1\n1\n1\n0\n0')"
rs_case r22b; rs_curl_standin "$D/sig/curl" 'X-Amz-Content-Sha256: UNSIGNED-PAYLOAD\r\n'
printf 'ACCESS-ID\nSECRET-KEY\n' > "$D/inputs/s3"
RS_PATH="$D/sig:$RS_PATH" rs_run "${RS_BUCKET_ARGS[@]}" "${RS_KIT[@]}" --dry-run
assert_artifact "R22 a curl that sends the header goes on to the bucket, and an HTTP 400 there names an older curl as a cause" \
  "echo $RS_STATUS; rs_err | grep -c 'failed: HTTP 400'; rs_err | grep -ci 'an older curl'; rs_err | grep -c -- '--restore-from file:PATH'; rs_cluster_calls" "$(printf '1\n1\n1\n1\n0')"
rs_case r22c; rs_curl_standin "$D/sig/curl" 'X-Amz-Content-Sha256: UNSIGNED-PAYLOAD\r\n'
mkdir -p "$D/nopy"; printf '#!/bin/sh\nexit 1\n' > "$D/nopy/python3"; chmod +x "$D/nopy/python3"
printf 'ACCESS-ID\nSECRET-KEY\n' > "$D/inputs/s3"
RS_PATH="$D/nopy:$D/sig:$RS_PATH" rs_run "${RS_BUCKET_ARGS[@]}" "${RS_KIT[@]}" --dry-run
assert_artifact "R22 a listener that cannot start is one line, and the run goes on to the bucket" \
  "echo $RS_STATUS; rs_err | grep -c 'could not start a local listener'; rs_err | grep -c 'failed: HTTP 400'" "$(printf '1\n1\n1')"
