# SPDX-License-Identifier: Apache-2.0
"""Seal an export bundle in the cluster, and open one again.

seal    The export's second step (templates/chats-export.yaml). It reads each archive IN/*.tar
        that the first step made, checks every file against the manifest inside it, compresses
        it, and makes one bundle for each destination, with a manifest to go beside it.
check   The weekly restore check. It restores the newest bundle of the shipped store into an
        empty directory, with the script a person's restore uses, and reads the chat that the
        bundle names.
Imported by install/restore-chats.py, which opens a bundle on a workstation.

ENCRYPTION IS THE age PROGRAM'S WORK, not this file's. Only a public key is ever given to it,
so nothing in the cluster can open an encrypted bundle.

THE TWO DESTINATIONS (folders under OUT, and send.sh stores what is in each)
  offsite  chats/chats-<time>.tar.gz.age. A new name every night; nothing there is replaced.
  shipped  chats/chats-day-<n>.tar.gz, n from 0 to SHIPPED_KEEP - 1. Each night takes the next
           name and replaces the bundle that had it, so the store holds that many days and no more.
A bundle that cannot be made leaves <name>.FAILED with the reason. send.sh stores the others, and
then fails the job with that reason.
"""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

FORMAT = "tockmox-bundle v1"
# Each kind of bundle and the folder it goes to in a store.
KINDS = {"chats": "chats", "gateway": "databases", "signin": "databases"}


def stop(message):
    print("export: " + message, file=sys.stderr)
    sys.exit(1)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def opened(stream, folder=None):
    """Check an archive against the manifest at its end, and write its files under `folder` if given."""
    seen, manifest = {}, None
    with tarfile.open(fileobj=stream, mode="r|*") as tar:
        for member in tar:
            if manifest is not None or not member.isreg() or member.name in seen:
                raise ValueError("the archive is not laid out as a bundle")
            if member.name == "manifest.json":
                manifest = json.loads(tar.extractfile(member).read())
                continue
            parts = member.name.split("/")
            if any(p in ("", ".", "..") for p in parts):
                raise ValueError("the archive holds an unexpected path")
            h, target = hashlib.sha256(), None
            if folder:
                path = os.path.join(folder, member.name)
                os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
                target = open(path, "wb")
            try:
                f = tar.extractfile(member)
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
                    if target:
                        target.write(block)
            finally:
                if target:
                    target.close()
            seen[member.name] = {"sha256": h.hexdigest(), "bytes": member.size}
    if manifest is None:
        raise ValueError("the archive was cut short: it has no manifest")
    if manifest.get("format") != FORMAT or manifest.get("kind") not in KINDS:
        raise ValueError("the bundle is in a format this version does not read")
    if manifest["files"] != seen:
        raise ValueError("a file in the archive is not the one its manifest names")
    if manifest["kind"] == "chats":
        if any(not name.startswith(("pre-upgrade/", "uploads/")) for name in seen):
            raise ValueError("the archive holds an unexpected path")
        if "pre-upgrade/" + manifest["database"] not in seen:
            raise ValueError("the archive has no copy of the database")
    return manifest


def open_bundle(bundle, manifest, identity=None, folder=None):
    """Check a bundle and the manifest beside it, on disk, and return the manifest inside."""
    with open(manifest) as f:
        beside = json.load(f)
    if os.path.getsize(bundle) != beside["bytes"] or digest(bundle) != beside["sha256"]:
        raise ValueError("the bundle is not the file its manifest names. Fetch both again, or use an older pair.")
    if beside["encryption"] != "age":
        with open(bundle, "rb") as f:
            inner = opened(f, folder)
    else:
        if not identity:
            raise ValueError("this bundle is encrypted. Give the private key file with --identity. Its public key is %s." % beside["agePublicKey"])
        try:
            age = subprocess.Popen(["age", "-d", "-i", identity, bundle], stdout=subprocess.PIPE)
        except FileNotFoundError:
            raise ValueError("age is not installed, and this bundle is encrypted with it.") from None
        try:
            inner = opened(age.stdout, folder)
            age.stdout.read()
        except (OSError, EOFError, ValueError, tarfile.TarError):
            age.stdout.close()
            if age.wait() != 0:
                raise ValueError("age could not open the bundle with this key. Its public key should be %s." % beside["agePublicKey"]) from None
            raise
        if age.wait() != 0:
            raise ValueError("age did not reach the end of the bundle.")
    if any(inner[k] != beside[k] for k in ("kind", "created", "contents")):
        raise ValueError("the manifest beside the bundle does not describe what is in it.")
    return inner


def encrypt(source, target, key):
    """Run age, and say in a sentence why it could not."""
    if not shutil.which("age"):
        raise ValueError("this Tockmox UI image has no age program, so the off-site bundle cannot be encrypted and was not made. "
                         "Use the image of this release, or, if tockmoxUi.image names your own build, build it again from this release.")
    run = subprocess.run(["age", "-r", key, "-o", target, source], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if run.returncode != 0 or not os.path.isfile(target):
        raise ValueError("age failed (exit %d), so there is no off-site bundle: %s" % (run.returncode, " ".join(run.stderr.split())[:300]))


def beside_it(folder, stem, path, manifest, encryption, key=""):
    """Write the manifest that goes beside a bundle. It is not encrypted, so it holds counts and no names."""
    beside = {k: manifest[k] for k in ("format", "kind", "created", "contents")}
    beside.update(bundle=os.path.basename(path), bytes=os.path.getsize(path), sha256=digest(path), encryption=encryption)
    if key:
        beside["agePublicKey"] = key
    with open(os.path.join(folder, stem + ".manifest.json"), "w") as f:
        json.dump(beside, f, indent=1)
        f.write("\n")
    print("export: made %s, %d MiB (%s)." % (beside["bundle"], beside["bytes"] >> 20, {
        "age": "encrypted to the site's age public key",
        "destination": "NOT encrypted here: the site states that the destination is",
        "none": "for the store in this cluster, not encrypted"}[encryption]))


def failed(folder, stem, why):
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        if name.startswith(stem + "."):
            os.remove(os.path.join(folder, name))
    with open(os.path.join(folder, stem + ".FAILED"), "w") as f:
        f.write("%s\n" % why)
    print("export: %s" % why, file=sys.stderr)


def seal_one(archive, out, protection, key, keep, most):
    try:
        with open(archive, "rb") as f:
            manifest = opened(f)
    except tarfile.ReadError:
        raise ValueError("the archive was cut short") from None
    plain = archive + ".gz"
    with open(archive, "rb") as source, open(plain, "wb") as f:
        with gzip.GzipFile(filename="", fileobj=f, mode="wb", compresslevel=6, mtime=0) as z:
            shutil.copyfileobj(source, z, 1 << 20)
    os.remove(archive)

    kind, created = manifest["kind"], manifest["created"]
    if protection:
        folder, stem = os.path.join(out, "offsite", KINDS[kind]), "%s-%s" % (kind, created)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, stem + ".tar.gz" + (".age" if protection == "age" else ""))
        try:
            if protection == "age":
                encrypt(plain, path, key)
            else:
                os.link(plain, path)
            beside_it(folder, stem, path, manifest, protection, key)
        except (OSError, ValueError) as error:
            failed(folder, stem, error)
    if keep:
        day = int(datetime.strptime(created, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()) // 86400
        folder, stem = os.path.join(out, "shipped", KINDS[kind]), "%s-day-%02d" % (kind, day % keep)
        os.makedirs(folder, exist_ok=True)
        path, size = os.path.join(folder, stem + ".tar.gz"), os.path.getsize(plain)
        if size > most:
            failed(folder, stem, "the bundle is %d MiB, and the store in this cluster takes at most %d MiB a night so that %d of them "
                   "do not fill it. Give the store more room, then raise modelGateway.chatsExport.shippedStore.maxBundleMiB."
                   % (size >> 20, most >> 20, keep))
        else:
            os.link(plain, path)
            beside_it(folder, stem, path, manifest, "none")
    os.remove(plain)


def seal(archives, out, protection, key, keep, most):
    # The chart decides (tockmox-ai.chatsExport.protection). This only refuses to guess.
    if protection not in ("", "age", "destination") or (protection == "age") != bool(key) or not (protection or keep):
        stop("no age public key, and no statement that the destination is encrypted. Nothing was written.")
    names = sorted(n for n in os.listdir(archives) if n.endswith(".tar"))
    bad = []
    for name in names:
        try:
            seal_one(os.path.join(archives, name), out, protection, key, keep, most)
        except (OSError, EOFError, ValueError, KeyError, tarfile.TarError) as error:
            bad.append(name)
            failed(out, name[:-4], "%s: %s" % (name[:-4], error))
    if len(bad) == len(names):
        stop("no archive was good, so there is nothing to store.")


def check(bundle, beside, folder, scripts):
    """Restore a bundle of chats into an empty directory and read the chat it names."""
    import sqlite3
    sys.path.insert(0, scripts)
    sys.dont_write_bytecode = True
    import console_db
    data = os.path.join(folder, "data")
    os.makedirs(data)
    inner = open_bundle(bundle, beside, folder=data)
    # The restore a person would run, with the script of this release: what a store holds must
    # not choose the code that runs here.
    shutil.copyfile(os.path.join(scripts, "console_db.py"), os.path.join(data, "pre-upgrade", "console_db.py"))
    run = subprocess.run([sys.executable, os.path.join(data, "pre-upgrade", "console_db.py"), "restore", inner["database"]],
                         capture_output=True, text=True)
    if run.returncode != 0:
        raise ValueError("the restore failed: " + (run.stdout + run.stderr).strip())
    connection = sqlite3.connect("file:%s?mode=ro" % os.path.join(data, "webui.db"), uri=True)
    try:
        chats = connection.execute("SELECT count(*) FROM chat").fetchone()[0]
        accounts = connection.execute('SELECT count(*) FROM "user"').fetchone()[0]
        known = console_db.known_chat(connection)
    finally:
        connection.close()
    if (chats, accounts) != (inner["contents"]["chats"], inner["contents"]["accounts"]):
        raise ValueError("the restored database holds %d chats and %d accounts, and the bundle names %d and %d"
                         % (chats, accounts, inner["contents"]["chats"], inner["contents"]["accounts"]))
    if known != inner["knownChat"]:
        raise ValueError("the chat that the bundle names does not read back as it was")
    print("restore check: PASS. The bundle of %s restores: %d chats, %d accounts, %d uploaded files. %s"
          % (inner["created"], chats, accounts, inner["contents"]["uploads"],
             "The known chat reads back the same." if known else "There was no chat to read yet."))


if __name__ == "__main__":
    try:
        if len(sys.argv) == 4 and sys.argv[1] == "seal":
            seal(sys.argv[2], sys.argv[3], os.environ.get("PROTECTION", ""), os.environ.get("AGE_PUBLIC_KEY", ""),
                 int(os.environ.get("SHIPPED_KEEP") or 0), int(os.environ.get("SHIPPED_MAX_BYTES") or 0))
        elif len(sys.argv) == 5 and sys.argv[1] == "check":
            check(sys.argv[2], sys.argv[3], sys.argv[4], os.path.dirname(os.path.realpath(__file__)))
        else:
            stop("usage: seal IN OUT | check BUNDLE MANIFEST FOLDER")
    except (OSError, EOFError, ValueError, KeyError, tarfile.TarError) as error:
        stop("%s" % error)
