#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# A WRITTEN UPGRADE RECORD MUST PROVE THE UPGRADE CONVERGED AND KEPT ITS DATA.
#
#   ./tools/check-upgrade-record.sh <record-file>
#
# Exit 0 when the record passes; exit 1 when any check fails, or when the file is
# missing or not given. It reads only the file it is given.
#
# THE RECORD FORMAT, in plain words. One statement per line. A line that is blank,
# or starts with #, is ignored. Any other line must start with one of these words:
#
#   from <version>                  the version the upgrade started from
#   to <version>                    the version the upgrade ended on
#                                   (both needed, and they must differ)
#   layers <n>                      how many layers the upgrade touched
#                                   (a whole number above zero, equal to the layer
#                                   lines below)
#   layer <name> <health>           one layer, and its health after the version
#                                   change; the only passing health is Healthy
#   data <db|chat> <before|after> <text>
#                                   a row describing the data, taken before the
#                                   upgrade and again after it. Both the database
#                                   and chat need a before row and an after row.
#                                   The text is free; the checker checks it is
#                                   there, not what it says.
#   deviation <defect|documented> <text>
#                                   anything that did not go to plan. A defect is
#                                   a fault; a documented step is one the record
#                                   explains. Any other marker is an unmarked
#                                   deviation, and it fails the record.
#
# Any other line fails the record, because a line the checker does not understand
# cannot be checked.
#
# WHAT IT ASSERTS:
#   1. from and to are given, non-empty, and differ.
#   2. layers is a whole number above zero, and it equals the number of layer lines.
#   3. every layer's health is exactly Healthy.
#   4. the database and chat each have a before data row and an after data row.
#   5. every deviation carries the defect or documented marker, and has text.
#   6. no line is left unrecognized.
#
# WHAT IT DOES NOT PROVE: that the record is true. A record can say Healthy and
# be wrong; the checker can only hold the written claims to the shape the upgrade
# record has to take. Whether the data really matches is for the person who
# wrote the row, and whether the layers really are healthy is for the run that
# measured them.

set -uo pipefail
# A record line is data, not a pattern: no glob expansion when a line is split into words.
set -f

if [ "$#" -ne 1 ]; then
  echo "FAIL usage: check-upgrade-record.sh <record-file>"
  exit 1
fi
RECORD="$1"
if [ ! -f "$RECORD" ]; then
  echo "FAIL the record file is missing: $RECORD"
  exit 1
fi

fails=0
bad() {
  echo "FAIL $*"
  fails=$((fails + 1))
}
good() {
  echo "  ok $*"
}

FROM=""
TO=""
LAYERS_DECLARED=""
LAYER_LINES=0
DB_BEFORE=0
DB_AFTER=0
CHAT_BEFORE=0
CHAT_AFTER=0
DEVIATIONS=0

while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    ""|\#*) continue ;;
  esac
  kw="${line%% *}"
  rest=""
  if [ "$kw" != "$line" ]; then
    rest="${line#* }"
  fi
  case "$kw" in
    from)
      FROM="$rest"
      ;;
    to)
      TO="$rest"
      ;;
    layers)
      LAYERS_DECLARED="$rest"
      ;;
    layer)
      read -ra words <<< "$rest"
      LAYER_LINES=$((LAYER_LINES + 1))
      if [ -z "${words[0]:-}" ] || [ -z "${words[1]:-}" ]; then
        bad "layer line needs a name and a health: [$line]"
      elif [ "${words[1]}" != "Healthy" ]; then
        bad "layer ${words[0]} is ${words[1]} after the version change, not Healthy"
      fi
      ;;
    data)
      read -ra words <<< "$rest"
      text="${words[2]:-}"
      if [ -z "$text" ]; then
        bad "data line has no text: [$line]"
      fi
      case "${words[0]}:${words[1]}" in
        db:before) DB_BEFORE=1 ;;
        db:after) DB_AFTER=1 ;;
        chat:before) CHAT_BEFORE=1 ;;
        chat:after) CHAT_AFTER=1 ;;
        *) bad "data line names no known store and phase (db|chat, before|after): [$line]" ;;
      esac
      ;;
    deviation)
      read -ra words <<< "$rest"
      DEVIATIONS=$((DEVIATIONS + 1))
      case "${words[0]:-}" in
        defect|documented)
          if [ -z "${words[1]:-}" ]; then
            bad "deviation has no text: [$line]"
          fi
          ;;
        *)
          bad "unmarked deviation, not a defect or a documented step: [$line]"
          ;;
      esac
      ;;
    *)
      bad "unrecognized line: [$line]"
      ;;
  esac
done < "$RECORD"

if [ -z "$FROM" ] || [ -z "$TO" ]; then
  bad "the record needs both from and to"
elif [ "$FROM" = "$TO" ]; then
  bad "from and to are both $FROM; the upgrade did not change the version"
else
  good "upgrade from $FROM to $TO"
fi

case "$LAYERS_DECLARED" in
  ""|*[!0-9]*)
    bad "layers must be declared as a whole number, got [$LAYERS_DECLARED]"
    ;;
  *)
    if [ "$LAYERS_DECLARED" -eq 0 ]; then
      bad "layers is 0; a record that reports on no layer proves nothing"
    elif [ "$LAYERS_DECLARED" -ne "$LAYER_LINES" ]; then
      bad "layers declares $LAYERS_DECLARED but the record has $LAYER_LINES layer lines"
    else
      good "$LAYER_LINES layers, each reported"
    fi
    ;;
esac

if [ "$DB_BEFORE" -eq 1 ] && [ "$DB_AFTER" -eq 1 ]; then
  good "database has a before and an after data row"
else
  bad "database needs a before and an after data row"
fi
if [ "$CHAT_BEFORE" -eq 1 ] && [ "$CHAT_AFTER" -eq 1 ]; then
  good "chat has a before and an after data row"
else
  bad "chat needs a before and an after data row"
fi

if [ "$DEVIATIONS" -eq 0 ]; then
  good "no deviation to mark"
fi

if [ "$fails" -ne 0 ]; then
  echo "FAIL the upgrade record does not prove convergence and kept data ($fails problem(s))"
  exit 1
fi
echo "  ok the upgrade record proves convergence and kept data"
exit 0
