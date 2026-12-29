# SPDX-License-Identifier: Apache-2.0
"""Back up and restore Open WebUI's default database, a SQLite file on its volume.

backup   The pre-upgrade hook (templates/upgrade-backup.yaml) runs this inside the console's
         running pod. It copies the database with SQLite's own online backup, which is one
         consistent state even while the console writes, then opens the COPY and checks it.
         Any doubt exits 1, and the hook stops the upgrade.
restore  The console's copy-app-data init container runs this, before the console starts:
         docs/operations/backup-restore.md, "Restore the console's database". It checks the
         copy first, sets the current database aside instead of deleting it, and does nothing
         on a later start of the pod.

templates/chats-export.yaml uses the same checked copy for the nightly bundle.

Standard library only: it runs on the console image of the version being replaced.
It never prints DATABASE_URL, which can hold a password.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time

FOLDER = "pre-upgrade"
SIDE = ("-wal", "-shm", "-journal")
NAME = re.compile(r"^console-(?P<version>[a-z0-9._-]+?)-(?P<revision>[0-9a-z_]+)-(?P<stamp>\d{14})\.db$")
MARGIN = 64 * 1024 * 1024


def stop(message):
    print("console database: " + message)
    sys.exit(1)


def sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def describe(connection):
    """The schema revision and the table names: what a copy has to share with its source."""
    revision = connection.execute("SELECT version_num FROM alembic_version").fetchall()
    if len(revision) != 1:
        raise sqlite3.DatabaseError("alembic_version holds %d rows, not one" % len(revision))
    tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return revision[0][0], tables


def inspect(path):
    """Open a copy read-only, check every page and index, and read it."""
    connection = sqlite3.connect("file:%s?mode=ro&immutable=1" % path, uri=True)
    try:
        answer = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if answer != "ok":
            raise sqlite3.DatabaseError("integrity_check: " + answer)
        revision, tables = describe(connection)
        accounts = connection.execute('SELECT count(*) FROM "user"').fetchone()[0]
        return revision, tables, accounts
    finally:
        connection.close()


def known_chat(connection):
    """One chat, the oldest row, and a hash of everything in it; None while there is no chat."""
    row = connection.execute("SELECT * FROM chat ORDER BY rowid LIMIT 1").fetchone()
    if row is None:
        return None
    return {"id": str(row[0]), "sha256": hashlib.sha256(json.dumps([str(v) for v in row]).encode()).hexdigest()}


def database_path(data):
    """The file the console uses, resolved as open_webui/env.py resolves it."""
    url = os.environ.get("DATABASE_URL", "")
    kind = os.environ.get("DATABASE_TYPE", "")
    if not url and kind and kind != "sqlite":
        url = kind + "://"
    if not url:
        return os.path.join(data, "webui.db")
    if url.startswith("sqlite:///"):
        path = os.path.realpath(url[len("sqlite:///"):].split("?")[0])
        if os.path.commonpath([path, data]) != data:
            stop("the database file is outside the data directory, so a copy beside it could not be restored. Back it up yourself, then set modelGateway.upgradeBackup.openWebuiFile.enabled: false.")
        return path
    stop("the console does not use a plain SQLite file (it uses %s). On CloudNativePG, name its Cluster in modelGateway.upgradeBackup.openWebuiClusterName; for any other database, back it up yourself, then set modelGateway.upgradeBackup.openWebuiFile.enabled: false." % url.split(":")[0])


def prune(folder, keep):
    """Keep the newest copy of each version and schema, for the newest `keep` of them."""
    copies = sorted((m for m in map(NAME.match, os.listdir(folder)) if m), key=lambda m: m["stamp"], reverse=True)
    seen = []
    for m in copies:
        group = (m["version"], m["revision"])
        if group not in seen and len(seen) < keep:
            seen.append(group)
            continue
        for path in (m.string, m.string + ".json", m.string + ".restored"):
            if os.path.exists(os.path.join(folder, path)):
                os.remove(os.path.join(folder, path))
        print("console database: removed the older copy " + m.string)


def checked_copy(path, partial):
    """Copy the live database to `partial` as one consistent state, then open the copy and check it."""
    source = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=30)
    try:
        revision, tables = describe(source)
        copy = sqlite3.connect(partial)
        try:
            source.backup(copy)
            # One file, no write-ahead log beside it: what is checked is all there is to restore.
            copy.execute("PRAGMA journal_mode=DELETE")
        finally:
            copy.close()
    finally:
        source.close()

    got_revision, got_tables, accounts = inspect(partial)
    if (got_revision, got_tables) != (revision, tables):
        stop("the copy does not match the database it was taken from (schema %s, want %s)." % (got_revision, revision))
    sync(partial)
    return revision, accounts


def backup(running, wanted, keep, source_text):
    os.umask(0o077)
    data = os.path.realpath(os.environ.get("DATA_DIR") or "/app/backend/data")
    path = database_path(data)
    if not os.path.isfile(path):
        stop("there is no database file where the console keeps one (%s)." % path)
    folder = os.path.join(data, FOLDER)
    os.makedirs(folder, exist_ok=True)
    for left in os.listdir(folder):
        if left.startswith("console-") and ".partial" in left:
            os.remove(os.path.join(folder, left))

    need = sum(os.path.getsize(path + s) for s in ("",) + SIDE if os.path.exists(path + s)) + MARGIN
    free = shutil.disk_usage(folder).free
    if free < need:
        stop("the copy needs %d MiB free on the console's volume and there are %d MiB. Grow the volume, or remove old copies from %s." % (need >> 20, free >> 20, folder))

    partial = os.path.join(folder, "console-copy.partial")
    revision, accounts = checked_copy(path, partial)
    safe = re.sub(r"[^a-z0-9._-]", "-", running.lower())
    name = "console-%s-%s-%s.db" % (safe, revision, time.strftime("%Y%m%d%H%M%S", time.gmtime()))
    record = {"database": os.path.relpath(path, data), "from": running, "to": wanted, "revision": revision,
              "accounts": accounts, "sha256": digest(partial)}
    with open(os.path.join(folder, name + ".json"), "w") as f:
        json.dump(record, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    with open(os.path.join(folder, "console_db.py"), "w") as f:
        f.write(source_text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(partial, os.path.join(folder, name))
    sync(folder)
    prune(folder, keep)
    print("console database: copy %s is complete and readable (schema %s, %d accounts, %d MiB)."
          % (name, revision, accounts, os.path.getsize(os.path.join(folder, name)) >> 20))


def restore(name):
    os.umask(0o077)
    folder = os.path.dirname(os.path.realpath(__file__))
    data = os.path.dirname(folder)
    copy = os.path.join(folder, name)
    marker = copy + ".restored"
    if os.path.exists(marker):
        print("console database: %s was already restored; nothing to do." % name)
        return
    if not NAME.match(name) or not os.path.isfile(copy) or not os.path.isfile(copy + ".json"):
        have = sorted(n for n in os.listdir(folder) if NAME.match(n))
        stop("%r is not a copy on this volume. The database has not been touched. The copies here: %s." % (name, ", ".join(have) or "none"))
    with open(copy + ".json") as f:
        record = json.load(f)
    if digest(copy) != record["sha256"]:
        stop("%s is not the file that was checked when it was taken. The database has not been touched." % name)
    revision, _, accounts = inspect(copy)
    target = os.path.realpath(os.path.join(data, record["database"]))
    if os.path.commonpath([target, data]) != data:
        stop("%s names a database outside the data directory. Nothing has been touched." % name)

    free = shutil.disk_usage(folder).free
    if free < os.path.getsize(copy) + MARGIN:
        stop("the restore needs %d MiB free on the console's volume and there are %d MiB. The database has not been touched." % ((os.path.getsize(copy) + MARGIN) >> 20, free >> 20))
    ready = target + ".restoring"
    shutil.copyfile(copy, ready)
    sync(ready)
    if digest(ready) != record["sha256"]:
        stop("the restored file differs from its copy. The database has not been touched.")

    # The write-ahead log belongs to the database being replaced; left behind, SQLite would
    # apply it to the restored one. All of it moves aside together, before the new file lands.
    aside = os.path.join(folder, "replaced-" + time.strftime("%Y%m%d%H%M%S", time.gmtime()))
    os.makedirs(aside)
    for s in SIDE + ("",):
        if os.path.exists(target + s):
            os.replace(target + s, os.path.join(aside, os.path.basename(target) + s))
    os.replace(ready, target)
    sync(os.path.dirname(target))
    with open(marker, "w") as f:
        f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ\n", time.gmtime()))
    sync(folder)
    print("console database: restored %s (schema %s, %d accounts). The database it replaced is in %s."
          % (name, revision, accounts, os.path.relpath(aside, data)))


def main(arguments, source_text):
    try:
        if len(arguments) == 4 and arguments[0] == "backup":
            backup(arguments[1], arguments[2], max(1, int(arguments[3])), source_text)
        elif len(arguments) == 2 and arguments[0] == "restore":
            restore(arguments[1])
        else:
            stop("usage: backup RUNNING WANTED KEEP | restore COPY")
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        stop("%s: %s" % (type(error).__name__, error))


if __name__ == "__main__":
    main(sys.argv[1:], globals().get("SOURCE", ""))
