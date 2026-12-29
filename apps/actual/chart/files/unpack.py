# SPDX-License-Identifier: Apache-2.0
"""Puts the fetched archive into the data volume and checks every database. No archive: nothing to do."""
import os
import pathlib
import sqlite3
import sys
import tarfile
from contextlib import closing

DATA = pathlib.Path(os.environ.get("DATA", "/data"))
WORK = pathlib.Path(os.environ.get("WORK", "/tmp"))


def main():
    archive = WORK / "data.tar.gz"
    if not archive.exists():
        return
    backup = (WORK / "backup").read_text().strip()
    part = DATA / ".restoring"
    part.write_text(backup + "\n")
    with tarfile.open(archive) as tar:
        # "data" refuses absolute paths, paths that climb out, links that leave the folder and device files.
        tar.extractall(DATA, filter="data")
    databases = 0
    for path in sorted(DATA.rglob("*")):
        if path.is_file() and path.suffix in (".sqlite", ".db"):
            with closing(sqlite3.connect(path)) as db:
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    sys.exit("STOP: the integrity check of %s failed" % path.relative_to(DATA))
            databases += 1
    if not databases:
        sys.exit("STOP: the backup holds no database")
    part.rename(DATA / ".restored")
    print("OK: restored backup %s, %d database(s)" % (backup, databases))


if __name__ == "__main__":
    main()
