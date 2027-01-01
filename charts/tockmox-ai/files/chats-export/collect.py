# ---- chats export: runs after console_db.py, in one program ----
# SPDX-License-Identifier: Apache-2.0
"""The part of the chats export that runs inside the console's pod.

templates/chats-export.yaml sends console_db.py and this file down one stdin, so the copy of
the database is made and checked by the same code as the copy an upgrade takes. It writes one
tar archive to standard output and every message to standard error.

The paths in the archive are the paths in the console's data directory. The database copy is
under pre-upgrade/, with its record and the script that restores it, so what a bundle holds is
restored the way docs/operations/backup-restore.md already restores such a copy.

manifest.json is written last and names every file with its size and SHA-256. An archive that
was cut short has no manifest, and seal refuses it. knownChat names one chat and its hash; the
weekly restore check reads that chat back.
"""
import io
import tarfile
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time

WORK = "chats-export-work"
CREATED = re.compile(r"^\d{8}T\d{6}Z$")


class Hashed:
    """A file that is hashed while it is read."""

    def __init__(self, f):
        self.f, self.h = f, hashlib.sha256()

    def read(self, n=-1):
        block = self.f.read(n)
        self.h.update(block)
        return block


def uploads(data):
    """Every ordinary file under uploads/, by its path in the data directory."""
    for folder, _, names in os.walk(os.path.join(data, "uploads")):
        for name in sorted(names):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and not os.path.islink(path):
                yield os.path.relpath(path, data)


def collect(out, version, created, limit, console_db_source):
    os.umask(0o077)
    url, kind = os.environ.get("DATABASE_URL", ""), os.environ.get("DATABASE_TYPE", "")
    if (url and not url.startswith("sqlite:///")) or (not url and kind not in ("", "sqlite")):
        stop("the console does not keep its chats in a file on its volume, so there is nothing here to export. Back that database up, and set modelGateway.chatsExport.enabled: false.")
    if os.environ.get("STORAGE_PROVIDER", "") not in ("", "local"):
        stop("the console keeps uploaded files outside its volume, so a bundle would lack them. Back that store up, and set modelGateway.chatsExport.enabled: false.")
    if not CREATED.match(created):
        stop("the time of this run is not in the expected form.")
    data = os.path.realpath(os.environ.get("DATA_DIR") or "/app/backend/data")
    path = database_path(data)
    if not os.path.isfile(path):
        stop("there is no database file where the console keeps one (%s)." % path)

    work = os.path.join(data, WORK)
    shutil.rmtree(work, ignore_errors=True)
    size = sum(os.path.getsize(path + s) for s in ("",) + SIDE if os.path.exists(path + s))
    total = size + sum(os.path.getsize(os.path.join(data, p)) for p in uploads(data))
    if total > limit:
        stop("the database and the uploaded files are %d MiB, and one bundle holds at most %d MiB. Nothing was exported." % (total >> 20, limit >> 20))
    free = shutil.disk_usage(data).free
    if free < size + MARGIN:
        stop("the copy needs %d MiB free on the console's volume and there are %d MiB." % ((size + MARGIN) >> 20, free >> 20))

    os.makedirs(work)
    try:
        copy = os.path.join(work, "copy.db")
        revision, accounts = checked_copy(path, copy)
        connection = sqlite3.connect("file:%s?mode=ro&immutable=1" % copy, uri=True)
        try:
            chats = connection.execute("SELECT count(*) FROM chat").fetchone()[0]
            known = known_chat(connection)
        finally:
            connection.close()
        safe = re.sub(r"[^a-z0-9._-]", "-", version.lower())
        name = "console-%s-%s-%s.db" % (safe, revision, created.replace("T", "").replace("Z", ""))
        if not NAME.match(name):
            stop("the console's version or schema gives a file name the restore would refuse (%s)." % name)
        record = {"database": os.path.relpath(path, data), "from": version, "to": "export", "revision": revision,
                  "accounts": accounts, "sha256": digest(copy)}
        files = {}
        with tarfile.open(fileobj=out, mode="w|") as tar:
            def add(member, f, size):
                info = tarfile.TarInfo(member)
                info.size, info.mode, info.mtime = size, 0o600, int(time.time())
                reader = Hashed(f)
                tar.addfile(info, reader)
                files[member] = {"sha256": reader.h.hexdigest(), "bytes": size}

            for member, text in ((FOLDER + "/" + name + ".json", json.dumps(record, indent=1)),
                                 (FOLDER + "/console_db.py", console_db_source)):
                add(member, io.BytesIO(text.encode()), len(text.encode()))
            with open(copy, "rb") as f:
                add(FOLDER + "/" + name, f, os.path.getsize(copy))
            for member in uploads(data):
                try:
                    f = open(os.path.join(data, member), "rb")
                except FileNotFoundError:
                    continue  # deleted by a user while this ran
                with f:
                    add(member, f, os.fstat(f.fileno()).st_size)
            manifest = {"format": "tockmox-bundle v1", "kind": "chats", "created": created,
                        "contents": {"consoleVersion": version, "schema": revision, "accounts": accounts, "chats": chats,
                                     "uploads": len(files) - 3},
                        "database": name, "knownChat": known, "files": files}
            text = json.dumps(manifest, indent=1).encode()
            info = tarfile.TarInfo("manifest.json")
            info.size, info.mode, info.mtime = len(text), 0o600, int(time.time())
            tar.addfile(info, io.BytesIO(text))
        out.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("chats export: copied %d chats, %d accounts and %d uploaded files (console %s, schema %s)."
          % (chats, accounts, len(files) - 3, version, revision))


if __name__ == "chats_export":
    out, sys.stdout = sys.stdout.buffer, sys.stderr
    try:
        collect(out, sys.argv[1], sys.argv[2], int(sys.argv[3]), globals()["SOURCE"].split("# ---- chats export:")[0])
    except (OSError, ValueError, KeyError, IndexError, sqlite3.Error, tarfile.TarError) as error:
        stop("%s: %s" % (type(error).__name__, error))
