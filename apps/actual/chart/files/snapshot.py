# SPDX-License-Identifier: Apache-2.0
"""One archive of everything under /data. Each database is made with SQLite's own online backup, which is
safe while Actual writes, and the copy is checked. Writes data.tar.gz, stamp and databases into /tmp."""
import datetime
import os
import pathlib
import shutil
import sqlite3
import sys
import tarfile
from contextlib import closing

DATA = pathlib.Path(os.environ.get("DATA", "/data"))
WORK = pathlib.Path(os.environ.get("WORK", "/tmp"))
DATABASES = (".sqlite", ".db")
# A database's side files (the copy holds what they held), and the two marks a restore leaves.
SIDE = ("-wal", "-shm", "-journal")
MARKS = (".restored", ".restoring")


def main():
    out = WORK / "snapshot"
    out.mkdir()
    databases = 0
    for path in sorted(DATA.rglob("*")):
        # An empty folder too: Actual expects the one for budgets, also before there is a budget.
        if path.is_dir():
            (out / path.relative_to(DATA)).mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.name.endswith(SIDE) or path.name in MARKS:
            continue
        target = out / path.relative_to(DATA)
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix in DATABASES:
            with closing(sqlite3.connect(path, timeout=60)) as live, closing(sqlite3.connect(target)) as copy:
                live.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    sys.exit("STOP: the integrity check of %s failed" % path.relative_to(DATA))
            databases += 1
        else:
            shutil.copy2(path, target)
    if not databases:
        sys.exit("STOP: there is no database in the volume. The last backup stays the newest one.")
    with tarfile.open(WORK / "data.tar.gz", "w:gz") as archive:
        archive.add(out, arcname=".")
    (WORK / "stamp").write_text(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ\n"))
    (WORK / "databases").write_text("%d\n" % databases)


if __name__ == "__main__":
    main()
