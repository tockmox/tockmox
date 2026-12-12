#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Emit the shields.io endpoint JSON for the executed-docs coverage badge.

    python3 tools/executed-docs-badge.py            print the JSON
    python3 tools/executed-docs-badge.py --check F  exit 1 unless file F holds exactly that JSON
    python3 tools/executed-docs-badge.py --selftest prove the parser trips

The number is READ from tests/executed-docs/INVENTORY.md section E ("Every page
with a bash block, one row each") and is never typed anywhere. covered is the
count of pages whose status is EXECUTED or PARTIAL, that is, pages with at least
one block executed by a test; total is every page in the table. EXCEPTION and
OPEN pages are in the denominator and not in the numerator. The unit is PAGES,
not blocks: INVENTORY.md says a block-level figure is not claimed, and a badge
must not claim more than the file it reads.

The publishing step is .github/workflows/executed-docs-badge.yaml, which runs
this on main and writes the result to the `badges` branch. The README badge
reads that file through shields.io's endpoint route.
"""
import json
import re
import sys

INVENTORY = "tests/executed-docs/INVENTORY.md"
COVERED = ("EXECUTED", "PARTIAL")
STATUS = re.compile(r"\*\*(EXECUTED|PARTIAL|EXCEPTION|OPEN)\*\*")


def tally(text):
    """Return (covered, total) from section E's page table."""
    in_e = False
    covered = total = 0
    for line in text.split("\n"):
        if line.startswith("## E. "):
            in_e = True
            continue
        if in_e and line.strip() == "---":
            break
        if not in_e:
            continue
        if not line.startswith("|"):
            # The page table is the first table; E1 and later tables use the
            # same first column for other things and are not pages' statuses.
            if total:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        # A page row: first cell is a backticked path, third is the status.
        if len(cells) < 3 or not cells[0].startswith("`"):
            continue
        m = STATUS.search(cells[2])
        if not m:
            raise SystemExit(f"executed-docs-badge: row without a status: {cells[0]}")
        total += 1
        covered += m.group(1) in COVERED
    if total == 0:
        # An empty read must not render as "0/0 covered" and look like a number.
        raise SystemExit("executed-docs-badge: no page rows found in section E")
    return covered, total


def endpoint(covered, total):
    pct = covered / total
    return {
        "schemaVersion": 1,
        "label": "executed docs",
        "message": f"{covered}/{total} pages",
        "color": "brightgreen" if pct >= 0.9 else "yellow" if pct >= 0.5 else "orange",
    }


def render(path=INVENTORY):
    with open(path, encoding="utf-8") as f:
        return json.dumps(endpoint(*tally(f.read())), indent=2) + "\n"


def selftest():
    sample = (
        "## E. Pages\n\n| Page | Bash blocks | Status | Why |\n|---|---|---|---|\n"
        "| `a.md` | 3 | **EXECUTED** | x |\n| `b.md` | 3 | **PARTIAL** | x |\n"
        "| `c.md` | 3 | **OPEN** | x |\n| `d.md` | 3 | **EXCEPTION** | x |\n\n---\n"
        "| `e.md` | 3 | **EXECUTED** | after the section, not counted |\n"
    )
    ok = True
    if tally(sample) != (2, 4):
        print("  FAIL tally of the sample is not 2/4")
        ok = False
    else:
        print("  ok   covered counts EXECUTED and PARTIAL, total counts every row")
    for bad in ("no section here\n", "## E. x\n| `a.md` | 1 | nothing |\n"):
        try:
            tally(bad)
            print("  FAIL an unreadable inventory was accepted")
            ok = False
        except SystemExit:
            print("  ok   an unreadable inventory is refused")
    return 0 if ok else 1


def main(argv):
    if argv[1:2] == ["--selftest"]:
        return selftest()
    want = render()
    if argv[1:2] == ["--check"] and len(argv) == 3:
        try:
            have = open(argv[2], encoding="utf-8").read()
        except OSError as e:
            print(f"executed-docs-badge: cannot read {argv[2]}: {e.strerror}")
            return 1
        if have != want:
            print(f"executed-docs-badge: {argv[2]} differs from a fresh run")
            return 1
        return 0
    if len(argv) != 1:
        print(__doc__)
        return 2
    sys.stdout.write(want)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
