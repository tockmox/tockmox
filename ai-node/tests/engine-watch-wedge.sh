#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Tests of the wedge check in bin/tockmox-ai-node-engine-watch, with a fake curl and a fake launchctl
# (no macOS, no engine, no root): an engine whose /health answers 200 but never completes a request is
# restarted after two strikes; a generation-thread RuntimeError in the engine log is a strike; an
# engine that is serving is never probed; a lone strike on a working engine clears.
#
#   ai-node/tests/engine-watch-wedge.sh
#
# Plain bash; exit 0 all passed, 1 a failure.
# shellcheck disable=SC2015  # "A && ok || bad" is the harness idiom; ok never fails
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
WATCH="$HERE/../bin/tockmox-ai-node-engine-watch"

pass=0; fail=0
ok()  { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
bad() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
eq() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1" "want [$3], got [$2]"; fi; }

[ -x "$WATCH" ] || { bad "the engine watch is installed in bin/ and executable"; echo "engine-watch-wedge: $pass passed, $fail failed"; exit 1; }

W="$(mktemp -d)"
trap 'rm -rf "$W"' EXIT
ROOT="$W/root"; FAKE="$W/fake"; LABEL=com.example.ai-node.mlx-lm-8080
mkdir -p "$ROOT/etc/engine-watch.d" "$ROOT/textfile" "$ROOT/log" "$FAKE"
printf 'AI_NODE_ID=example-mac\n' > "$ROOT/etc/facts.env"
printf '%s\t8080\t/health\n' "$LABEL" > "$ROOT/etc/engine-watch.d/mlx-lm.tsv"
: > "$ROOT/log/mlx-lm-8080.log"

# curl: /health answers 200; a completion (a call with -d) answers the code in $FAKE/probe, or times out
# (000, exit 28) when that file is absent: the hung engine. Every completion call is recorded.
cat > "$FAKE/curl" <<'SH'
#!/bin/bash
url="${*: -1}"
case " $* " in
  *" -d "*)
    printf '%s\n' "$url" >> "$FAKE_DIR/probe.log"
    if [ -f "$FAKE_DIR/probe" ]; then printf '%s' "$(cat "$FAKE_DIR/probe")"; else printf '000'; exit 28; fi ;;
  *) printf '200' ;;
esac
SH
cat > "$FAKE/launchctl" <<'SH'
#!/bin/bash
printf '%s\n' "$*" >> "$FAKE_DIR/launchctl.log"
exit 0
SH
chmod +x "$FAKE/curl" "$FAKE/launchctl"

run() { FAKE_DIR="$FAKE" PATH="$FAKE:$PATH" TOCKMOX_ROOT="$ROOT" TOCKMOX_LAUNCHCTL="$FAKE/launchctl" TOCKMOX_ENGINE_WATCH_IDLE_MINUTES=5 bash "$WATCH" >> "$W/watch.log" 2>&1; }
kicks() { if [ -f "$FAKE/launchctl.log" ]; then grep -c "kickstart -k system/$LABEL\$" "$FAKE/launchctl.log"; else echo 0; fi; }
probes() { if [ -f "$FAKE/probe.log" ]; then grep -c . "$FAKE/probe.log"; else echo 0; fi; }
# Pretend the engine completed its last request 10 minutes ago.
idle() { printf '%s\n' $(( $(date +%s) - 600 )) > "$ROOT/var/engine-watch/$LABEL.active"; }
served() { printf '127.0.0.1 - - [01/Jan/2026 00:00:00] "POST /v1/chat/completions HTTP/1.1" 200 -\n' >> "$ROOT/log/mlx-lm-8080.log"; }

echo "engine watch, wedged engine"
run
eq "a first look at a fresh engine probes nothing" "$(probes)" 0

idle; run
eq "an idle engine is probed once with a one-token completion" "$(probes)" 1
grep -q '^http://127.0.0.1:8080/v1/chat/completions$' "$FAKE/probe.log" && ok "the probe asks the completions path on 127.0.0.1" || bad "the probe asks the completions path on 127.0.0.1"
eq "one failed probe restarts nothing" "$(kicks)" 0
run
eq "the second failed probe restarts the hung engine" "$(kicks)" 1
grep -q "restarted $LABEL: a one-token completion did not finish" "$W/watch.log" \
  && ok "the restart is logged with its reason" || bad "the restart is logged with its reason" "$(tail -3 "$W/watch.log")"
run
eq "the restart gives the engine time: no probe right after" "$(kicks)" 1

echo "engine watch, log signature"
rm -f "$FAKE/launchctl.log" "$FAKE/probe.log"; printf '200' > "$FAKE/probe"
printf 'Exception in thread Thread-1:\nRuntimeError: [metal::malloc] Resource limit (499000) exceeded\n' >> "$ROOT/log/mlx-lm-8080.log"
run
eq "a RuntimeError line is one strike, not a restart" "$(kicks)" 0
eq "... and the suspect engine is probed at once" "$(probes)" 1
run
eq "a working engine's lone strike clears without a restart" "$(kicks)" 0
rm -f "$FAKE/probe"
printf 'RuntimeError: again\n' >> "$ROOT/log/mlx-lm-8080.log"
run; run
eq "a RuntimeError line and then a failed probe restart the engine" "$(kicks)" 1

echo "engine watch, instance that asks for an API key"
rm -f "$FAKE/launchctl.log" "$FAKE/probe.log"; printf '401' > "$FAKE/probe"
idle; run; idle; run; idle; run
eq "a probe answered 401 is asked" "$(probes)" 3
eq "... and is not a strike: no restart" "$(kicks)" 0

echo "engine watch, serving engine"
rm -f "$FAKE/launchctl.log" "$FAKE/probe.log"
idle; served; run; idle; served; run; idle; served; run
eq "an engine completing requests is never probed, however stale its timer" "$(probes)" 0
eq "... and never restarted" "$(kicks)" 0

echo "engine-watch-wedge: $pass passed, $fail failed"
[ "$fail" = 0 ]
