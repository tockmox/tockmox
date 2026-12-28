#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Break the swap window one way at a time and show that its tests notice (about ten minutes; opt in).

    python3 ai-node/tests/unit/swap_mutations.py

Each row is one way the live engine could stay away past the deadline, or a stopped engine could be touched: the
line that prevents it, that line broken, and the tests that must then fail. Exit 0 when every one is caught.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "..", "..", "bin")
S, R = "tockmox-ai-node-swap", "tockmox-ai-node-swap-rescue"

# Both places where the state is put on disk before an engine is stopped.
UNSAVED = [('save_state || { log "the state cannot be written; nothing was stopped"; phase booked; return; }', ":"),
           ("  save_state || { S_phase=draining; close_now disk; return; }\n", "")]

# name, script, [(the line, broken)], test. A protection that is there twice is broken twice.
ROWS = [
    ("the test engine crashes", S, [('loaded "$S_candLabel" || { WHY=candidate-died; return; }', ":"),
                                    ('[ -z "$S_pid" ] || [ "$e" = "$S_pid" ] ||', "true ||"),
                                    ('[ "$S_diedStrikes" -lt "$S_strikes" ] ||', "true ||")], "ClosesByItself.test_the_candidate_crashes"),
    ("the test engine never answers", S, "WHY=load-failed; return;", ":;", "ClosesByItself.test_the_candidate_never_answers_or_never_loads"),
    ("the deadline is not looked at", S, '{ [ "$t" -ge "$S_closeBy" ] ||', "{ false ||", "ClosesByItself.test_deadline"),
    ("the swap job dies between stopping and noting it", S, UNSAVED, "DiesAnywhere.test_the_job_is_killed"),
    ("the swap job is gone, and the engine watch trusts it", R, '-lt "$MAX_AGE" ]', "-lt 999999 ]", "SecondNet.test_the_engine_watch_alone"),
    ("the swap job is gone, and the converge finds no rescue", R, '  --rescue) ;;', '  --rescue) exit 0 ;;', "SecondNet.test_the_converge_alone"),
    ("the swap job runs on past the deadline", R, '&& [ "$now" -lt "$hold" ]', "", "SecondNet.test_a_job_that_runs_and_never_closes_is_overruled_at_the_deadline"),
    ("a restart is not noticed", S, '[ "$(boot_id)" = "$S_bootId" ] || { WHY=rebooted; return; }', ":", "Restarts.test_a_restart_at_any_phase"),
    ("the clock goes back", S, '[ "$t" -ge $((PREV_TICK - 30)) ] || { WHY=clock; return; }', ":", "Clocks.test_the_clock_goes_back"),
    ("the clock goes back and the rescue trusts the future", R, '[ "$tick" -le $((now + 30)) ]', "true", "Clocks.test_the_clock_goes_back_and_the_job_is_dead"),
    ("the clock slips back a little every minute", S, '$((S_ticks * 60)) -gt', "0 -gt", "Clocks.test_a_clock_that_keeps_slipping_back_buys_no_time"),
    ("the clock is set and the engine waits for a mark (job)", S, 'firewalled || "$PF_LOAD" --mark || log', "firewalled || log",
     "Clocks.test_the_clock_is_set_and_the_boot_id_moves_with_it"),
    ("the clock is set and the engine waits for a mark (rescue)", R, '|| "$PF_LOAD" --mark >&2', "|| :",
     "Clocks.test_the_clock_is_set_and_the_boot_id_moves_with_it"),
    ("a clock that just jumped is believed", S, '[ "$S_steady" -ge "$STEADY_TICKS" ]', "true", "Clocks.test_a_clock_that_jumps_into_the_opening_does_not_open_it_at_once"),
    ("a change arrives in the middle", S, 'cmp -s "$CFG/window.json" "$DIR/live.json" || { WHY=withdrawn; return; }', ":",
     "ClosesByItself.test_the_booking_left_git_or_changed_or_does_not_read"),
    ("a change takes the engine away in the middle", S, 'if [ ! -r "$LAUNCHD_DIR/$l.plist" ] && ! wanted "$l"; then', "if false; then",
     "Broken.test_a_change_that_no_longer_wants_the_engine_does_not_hang_the_window"),
    ("the disk is full while the window is open", S, "  save_state || { close_now disk; return; }\n  [ \"$S_phase\" = loading ] || return", "  save_state\n  [ \"$S_phase\" = loading ] || return",
     "Broken.test_the_disk_fills_up"),
    ("the disk is full at the opening", S, UNSAVED,
     "Broken.test_the_disk_fills_up"),
    ("half a state file is believed (job)", S, [('[ "$(tail -n 1 "$STATE" 2>/dev/null)" = "}" ] || return 2', "true"),
                                                ("*) return 2 ;; esac; done ;;", "*) ;; esac; done ;;")],
     "Broken.test_the_state_file_is_damaged_or_gone"),
    ("half a state file is believed (rescue)", R, [('[ "$(tail -n 1 "$STATE" 2>/dev/null)" = "}" ] || phase=""', ":"),
                                                   ("*) phase=\"\" ;; esac; done ;;", "*) ;; esac; done ;;")],
     "Broken.test_the_state_file_is_damaged_or_gone"),
    ("a lost state file means no window", S, 'if [ "$rc" != 0 ] && [ -e "$DIR/candidate.plist" ]; then', "if false; then", "Broken.test_the_state_file_is_damaged_or_gone"),
    ("memory runs short", S, '|| { WHY=memory; return; }', "|| :", "ClosesByItself.test_memory_over_a_limit_or_unreadable_three_times"),
    ("memory that cannot be read counts as fine", S, '  m="$(memory)" || m="101 0 0 0"\n  # shell', '  m="$(memory)" || m="0 0 0 0"\n  # shell',
     "ClosesByItself.test_memory_over_a_limit_or_unreadable_three_times"),
    ("a neighbour is sick", S, '|| { WHY=neighbour; return; }', "|| :", "ClosesByItself.test_a_neighbour_that_is_sick"),
    ("the live engine does not load at the first try", S, [('    put_back "$l" || all=0', '    put_back "$l"'),
                                                             ("      all=0; continue\n", "      continue\n")],
     "Broken.test_the_live_engine_does_not_start_again_at_first"),
    ("a window closes without an answer from the live engine", S, '    all=0\n    if [ $((t - S_kickedAt))', '    :\n    if [ $((t - S_kickedAt))',
     "Broken.test_the_live_engine_loads_and_hangs"),
    ("a live engine that hangs is waited for without end", S, '"$LAUNCHCTL" kickstart -k "system/$l"', ": ", "Broken.test_the_live_engine_loads_and_hangs"),
    ("a slow live engine is restarted before it is up", S, "patience=$((patience * 2)); ", "", "Broken.test_a_slow_live_engine_is_given_longer_each_time"),
    ("the live engine's file is damaged", S, '"$LAUNCHCTL" bootstrap system "$DIR/keep/$l.plist"', ": ", "Broken.test_the_live_engines_file_is_damaged_during_the_window"),
    ("a candidate that will not go is waited for without end", S, '[ "$S_stuck" -ge 3 ] ||', "false ||", "Broken.test_a_candidate_that_will_not_go_does_not_keep_the_engine_out"),
    ("both models are loaded at once", S, 'if ! gone "$S_candLabel" 30; then', "if false; then", "Ordinary.test_a_window_from_booking_to_restored"),
    ("a candidate starts without room", S, '&& [ $(($2 + S_guardMiB)) -le $(($3 * S_usedPercent / 100)) ]', "", "ClosesByItself.test_the_candidate_does_not_start_without_room"),
    ("an id opens twice", S, '  if used "$W_id"; then', "  if false; then", "Ordinary.test_an_id_opens_once_even_when_the_state_is_lost"),
    ("an engine in use is stopped", S, 'grep -F ":$1->" >/dev/null', "false", "Ordinary.test_an_engine_in_use_is_not_stopped_and_the_next_opening_is_tried"),
    ("the converge starts an engine a window has stopped", R, '    [ "$live" = 1 ] || exit 0', "    exit 0", "SecondNet.test_during_a_live_window_neither_touches_anything"),
    ("the listener outlives the firewall", S, 'firewalled || { WHY=firewall; return; }', ":", "ClosesByItself.test_the_firewall_mark_is_gone"),
]


def main(argv):
    missed = 0
    for name, script, *how, test in ROWS:
        pairs = how[0] if len(how) == 1 else [tuple(how)]
        if argv and not any(a in name for a in argv):
            continue
        d = tempfile.mkdtemp()
        try:
            for f in (S, R):
                shutil.copy(os.path.join(BIN, f), d)
            with open(os.path.join(d, script), encoding="utf-8") as f:
                text = f.read()
            stale = [old for old, _new in pairs if text.count(old) != 1]
            if stale:
                print("  STALE   %s: not there exactly once: %s" % (name, stale))
                missed += 1
                continue
            for old, new in pairs:
                text = text.replace(old, new)
            with open(os.path.join(d, script), "w", encoding="utf-8") as f:
                f.write(text)
            p = subprocess.run([sys.executable, "-B", "-m", "unittest", "test_swap." + test], cwd=HERE, capture_output=True, text=True,
                               env={**os.environ, "TOCKMOX_SWAP_BIN": d, "TOCKMOX_SWAP_SWEEP": "4"})
            red = p.returncode != 0 and "FAILED" in p.stderr
            missed += not red
            print("  %s %s" % ("ok     " if red else "MISSED ", name), flush=True)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    print("swap_mutations: %s" % ("every one is caught" if not missed else "%d not caught" % missed))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
