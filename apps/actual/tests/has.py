# SPDX-License-Identifier: Apache-2.0
# Is there a row named MARKER in any SQLite file under the folder given? Exit 0 yes, 1 no.
import os
import pathlib
import sqlite3
import sys

marker = os.environ["MARKER"]
for path in pathlib.Path(sys.argv[1]).rglob("*.sqlite"):
    db = sqlite3.connect(path)
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        quoted = '"%s"' % table.replace('"', '""')
        if any(column[1] == "name" for column in db.execute("PRAGMA table_info(%s)" % quoted)):
            if db.execute("SELECT 1 FROM %s WHERE name = ?" % quoted, (marker,)).fetchone():
                sys.exit(0)
    db.close()
sys.exit(1)
