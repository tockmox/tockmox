# SPDX-License-Identifier: Apache-2.0
"""tests/chats-export/run.sh runs this; its header says what is real here and what is not."""
import hashlib
import http.server
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest

import yaml

ROOT = os.getcwd()
RESTORE = os.path.join(ROOT, "install", "restore-chats.py")
NAME, CHECK = "tockmox-chats-export", "tockmox-chats-restore-check"
SCRIPTS = os.path.join(ROOT, "charts/tockmox-ai/files/chats-export")
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
STORE = {"endpoint": "https://s3.example.com", "bucket": "site-backups", "credentialsSecret": "chats-export-s3"}


def key_pair(folder, name):
    """A throwaway pair: the public key, and the path of the private one."""
    path = os.path.join(folder, name)
    subprocess.run(["age-keygen", "-o", path], check=True, capture_output=True)
    return subprocess.run(["age-keygen", "-y", path], check=True, capture_output=True, text=True).stdout.strip(), path


# ---- the chart ---------------------------------------------------------------------------------
def render(export, *more):
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as f:
        yaml.safe_dump({"modelGateway": {"chatsExport": export}}, f)
        f.flush()
        r = subprocess.run(["helm", "template", "t", "charts/tockmox-ai", "-f", "ci/values.yaml", "-f", f.name, *more],
                           capture_output=True, text=True)
    return r.returncode, r.stderr, [d for d in yaml.safe_load_all(r.stdout) if d] if r.returncode == 0 else []


def named(docs, kind, name=NAME):
    return [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]


# ---- a console's volume, a kubectl and a store --------------------------------------------------
def console(folder, chats, uploads):
    data = os.path.join(folder, "data")
    os.makedirs(os.path.join(data, "uploads"))
    db = sqlite3.connect(os.path.join(data, "webui.db"))
    db.executescript('PRAGMA journal_mode=WAL; CREATE TABLE alembic_version(version_num TEXT); CREATE TABLE "user"(id TEXT, email TEXT);'
                     "CREATE TABLE chat(id INTEGER PRIMARY KEY, title TEXT); INSERT INTO alembic_version VALUES('0123456789ab');"
                     "INSERT INTO \"user\" VALUES('1', 'ada@example.com');")
    db.executemany("INSERT INTO chat(title) VALUES(?)", [(t,) for t in chats])
    db.commit()
    for name, body in uploads.items():
        with open(os.path.join(data, "uploads", name), "wb") as f:
            f.write(body)
    return data, db  # left open, so the newest rows are only in the write-ahead log


KUBECTL = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
a = sys.argv[1:]
image = "ghcr.io/open-webui/open-webui:" + os.environ["FAKE_VERSION"] + "@sha256:" + "0" * 64
if "get" in a:
    print(json.dumps({"spec": {"containers": [{"name": "open-webui", "image": image}]}}) if a[-1] == "json" else image, end="")
    sys.exit()
env = dict(os.environ, DATA_DIR=os.environ["FAKE_DATA"])
r = subprocess.run([sys.executable] + a[a.index("--") + 2:], env=env, stdout=subprocess.PIPE if os.environ.get("FAKE_CUT") else None)
if os.environ.get("FAKE_CUT"):  # the stream is lost, and the exec still says 0
    sys.stdout.buffer.write(r.stdout[:-int(os.environ["FAKE_CUT"])]); sys.exit(0)
sys.exit(r.returncode)
'''


class Store(http.server.BaseHTTPRequestHandler):
    objects, puts, fault = {}, [], None

    def answer(self, code, body=b""):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        who = "INSIDE" if self.path.startswith("/tockmox-backups/") else "WRITER"
        if not self.headers.get("Authorization", "").startswith("AWS4-HMAC-SHA256 Credential=%s/" % who) or Store.fault in ("refuse", who):
            return self.answer(403)
        Store.puts.append(self.path)
        Store.objects[self.path] = body[:-1] if Store.fault == "short" else body
        self.answer(200)

    def do_GET(self):
        self.answer(200, Store.objects[self.path]) if self.path in Store.objects else self.answer(404)

    def log_message(self, *_):
        pass

# A new pod's first calls: refused until the job has waited twice, as when the network rules reach it late.
LATE = '''#!/bin/sh
[ -e %(waited)s2 ] || { echo "connection refused" >&2; exit 7; }
exec %(real)s "$@"
'''
WAIT = '''#!/bin/sh
if [ -e %(waited)s1 ]; then : > %(waited)s2; else : > %(waited)s1; fi
'''


def late(folder, *programs):
    """A folder for the front of PATH where these programs are refused at first, and sleep takes no time."""
    os.makedirs(folder)
    waited = os.path.join(folder, "waited")
    for name, text in [("sleep", WAIT % {"waited": waited})] + [(os.path.basename(p), LATE % {"waited": waited, "real": p}) for p in programs]:
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)
        os.chmod(os.path.join(folder, name), 0o755)
    return folder


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.public, self.private = key_pair(self.tmp, "site.key")
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Store)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        Store.objects, Store.puts, Store.fault = {}, [], None
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for name, text in [("kubectl", KUBECTL)]:
            with open(os.path.join(self.bin, name), "w") as f:
                f.write(text)
            os.chmod(os.path.join(self.bin, name), 0o755)
        self.body = os.urandom(300000)
        os.makedirs(os.path.join(self.tmp, "a"))
        self.data, self.db = console(os.path.join(self.tmp, "a"), ["first chat", "a chat we know"], {"1_notes.txt": b"notes", "2_photo.bin": self.body})
        self.addCleanup(self.db.close)
        self.env = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], FAKE_VERSION="v0.14.3", FAKE_DATA=self.data)

    def render_on(self, offsite=True, encryption=None, **more):
        export = dict(more)
        if offsite:
            export.update(destination=dict(STORE, prefix="site-a"), encryption=encryption or {"agePublicKey": self.public})
        code, error, docs = render(export)
        self.assertEqual(code, 0, error)
        return docs

    def job(self, encryption=None, offsite=True, cronjob=NAME, more=None, **env):
        """Run the rendered job's containers in order; stop at the first that fails, as a pod does."""
        docs = self.render_on(offsite, encryption, **(more or {}))
        scripts, work = os.path.join(self.tmp, "scripts"), os.path.join(self.tmp, "work")
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        os.makedirs(scripts, exist_ok=True)
        for name, text in named(docs, "ConfigMap")[0]["data"].items():
            with open(os.path.join(scripts, name), "w") as f:
                f.write(text)
        pod = named(docs, "CronJob", cronjob)[0]["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        here = "http://127.0.0.1:%d" % self.server.server_port
        self.log = ""
        for c in pod["initContainers"] + pod["containers"]:
            own = {e["name"]: e["value"] for e in c.get("env", []) if "value" in e}
            own = {k: v.replace("/scripts", scripts).replace("/work", work) if k in ("SCRIPTS", "WORK") else v for k, v in own.items()}
            for e in c.get("env", []):
                if "valueFrom" in e:
                    own[e["name"]] = "made-up" if "SECRET" in e["name"] else "INSIDE" if e["name"].startswith("SHIPPED") else "WRITER"
            own.update({k: here for k in own if k.endswith("_ENDPOINT")})
            command = [p.replace("/scripts", scripts).replace("/work", work) for p in c["command"]]
            r = subprocess.run(command, env=dict(self.env, **dict(own, **env)), capture_output=True, text=True)
            self.log += r.stdout + r.stderr
            if r.returncode:
                return c["name"]
        return "ok"

    def check(self, **env):
        return self.job(offsite=False, cronjob=CHECK, **env)

    def fetched(self, bucket="/site-backups/"):
        paths = {}
        for key, body in Store.objects.items():
            if key.startswith(bucket):
                kind = "manifest" if key.endswith(".manifest.json") else "bundle"
                paths[kind] = os.path.join(self.tmp, os.path.basename(key))
                with open(paths[kind], "wb") as f:
                    f.write(body)
        return paths

    def restore(self, paths, *more, identity=True, **env):
        r = subprocess.run([sys.executable, RESTORE, "--bundle", paths["bundle"], "--manifest", paths["manifest"],
                            *(["--identity", self.private] if identity else []), *more], env=dict(self.env, **env), capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    # ---- the whole way round
    def test_round_trip_to_an_empty_console(self):
        self.assertEqual(self.job(), "ok", self.log)
        self.assertIn("2 chats, 1 accounts and 2 uploaded files", self.log)
        self.assertEqual([p.rsplit("/", 1)[0] for p in Store.puts], ["/tockmox-backups/chats"] * 2 + ["/site-backups/site-a/chats"] * 2)
        self.assertTrue(Store.puts[0].endswith(".tar.gz") and Store.puts[1].endswith(".manifest.json"), Store.puts)
        self.assertTrue(Store.puts[2].endswith(".tar.gz.age") and Store.puts[3].endswith(".manifest.json"), Store.puts)
        self.assertFalse(os.path.exists(os.path.join(self.data, "chats-export-work")), "left its work on the console's volume")
        for body in [b for k, b in Store.objects.items() if k.startswith("/site-backups/")]:
            for word in (b"a chat we know", b"ada@example.com", b"notes.txt"):
                self.assertNotIn(word, body)
        paths = self.fetched()
        with open(paths["bundle"], "rb") as f:
            self.assertTrue(f.read(22).startswith(b"age-encryption.org/v1\n"))

        code, said = self.restore(paths, "--check")
        self.assertEqual(code, 0, said)
        self.assertIn("2 chats, 1 accounts, 2 uploaded files", said)

        os.makedirs(os.path.join(self.tmp, "b"))
        new, db = console(os.path.join(self.tmp, "b"), [], {})
        db.close()
        for _ in range(2):  # a second run places nothing twice
            code, said = self.restore(paths, "--context", "lab", "--yes", FAKE_DATA=new)
            self.assertEqual(code, 0, said)
        self.assertIn("placed 1 of 5 files", said)
        db = sqlite3.connect(os.path.join(new, "webui.db"))
        self.assertEqual(db.execute("SELECT count(*) FROM chat").fetchone()[0], 0, "the live database changed before the commit")
        db.close()
        # What the console's init container runs once the printed block is committed.
        copy = said.split('args: ["restore", "')[1].split('"')[0]
        r = subprocess.run([sys.executable, os.path.join(new, "pre-upgrade", "console_db.py"), "restore", copy], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        db = sqlite3.connect(os.path.join(new, "webui.db"))
        self.addCleanup(db.close)
        self.assertEqual([t for (t,) in db.execute("SELECT title FROM chat ORDER BY id")], ["first chat", "a chat we know"])
        self.assertEqual(db.execute('SELECT email FROM "user"').fetchall(), [("ada@example.com",)])
        with open(os.path.join(new, "uploads", "2_photo.bin"), "rb") as f:
            self.assertEqual(f.read(), self.body)

    def test_a_destination_the_site_calls_encrypted(self):
        self.assertEqual(self.job({"destinationIsEncrypted": True}), "ok", self.log)
        self.assertIn("NOT encrypted here", self.log)
        code, said = self.restore(self.fetched(), "--check", identity=False)
        self.assertEqual(code, 0, said)

    # ---- the copy in this cluster, and the weekly check of it
    def test_the_shipped_store_by_default(self):
        self.assertEqual(self.job(offsite=False), "ok", self.log)
        self.assertEqual([p.rsplit("/", 1)[0] for p in Store.puts], ["/tockmox-backups/chats"] * 2)
        self.assertEqual(self.check(), "ok", self.log)
        self.assertIn("restore check: PASS", self.log)
        self.assertIn("2 chats, 1 accounts, 2 uploaded files. The known chat reads back the same.", self.log)
        code, said = self.restore(self.fetched("/tockmox-backups/"), "--check", identity=False)
        self.assertEqual(code, 0, said)

    def test_a_console_with_no_chat_yet(self):
        self.db.execute("DELETE FROM chat")
        self.db.commit()
        self.assertEqual(self.job(offsite=False), "ok", self.log)
        self.assertEqual(self.check(), "ok", self.log)
        self.assertIn("There was no chat to read yet", self.log)

    def make(self, created, folder, **env):
        """seal, for a night of our choosing."""
        archives, out = os.path.join(self.tmp, "in"), os.path.join(self.tmp, folder)
        shutil.rmtree(archives, ignore_errors=True)
        os.makedirs(archives)
        with tarfile.open(os.path.join(archives, "gateway.tar"), "w") as tar:
            files = {"gateway.dump": {"sha256": hashlib.sha256(b"x").hexdigest(), "bytes": 1}}
            text = json.dumps({"format": "tockmox-bundle v1", "kind": "gateway", "created": created, "contents": {"tables": 1}, "files": files}).encode()
            for name, body in (("gateway.dump", b"x"), ("manifest.json", text)):
                info = tarfile.TarInfo(name)
                info.size = len(body)
                tar.addfile(info, io.BytesIO(body))
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "bundle.py"), "seal", archives, out], env=dict(self.env, **env), capture_output=True, text=True)

    def test_a_set_number_of_days_stays(self):
        names = []
        for day in range(1, 11):
            r = self.make("202612%02dT081500Z" % day, "night-%d" % day, SHIPPED_KEEP="7", SHIPPED_MAX_BYTES="1000000")
            self.assertEqual(r.returncode, 0, r.stderr)
            names += [n for n in os.listdir(os.path.join(self.tmp, "night-%d" % day, "shipped", "databases")) if n.endswith(".gz")]
        self.assertEqual(len(set(names)), 7, names)
        self.assertEqual(names[0], names[7], "day 8 does not take the place of day 1")
        self.assertEqual(len(set(names[3:10])), 7)

    def test_the_check_takes_the_newest_night(self):
        self.assertEqual(self.job(offsite=False), "ok", self.log)
        newest = [k for k in Store.objects if k.endswith(".json")][0]
        old = json.loads(Store.objects[newest])
        old["created"] = "20200101T000000Z"
        for day in range(7):
            key = "/tockmox-backups/chats/chats-day-%02d.manifest.json" % day
            Store.objects.setdefault(key, (json.dumps(old, indent=1) + "\n").encode())
        self.assertEqual(self.check(), "ok", self.log)
        self.assertIn("fetched " + os.path.basename(newest).split(".")[0], self.log)

    def test_the_check_goes_red_on_a_broken_backup(self):
        self.assertEqual(self.check(), "fetch", self.log)
        self.assertIn("holds no bundle of chats", self.log)
        self.assertEqual(self.job(offsite=False), "ok", self.log)
        good, bundle = dict(Store.objects), [k for k in Store.objects if k.endswith(".gz")][0]
        beside = bundle.replace(".tar.gz", ".manifest.json")

        Store.objects[bundle] = good[bundle][:-9]
        self.assertEqual(self.check(), "check", self.log)
        self.assertIn("not the file its manifest names", self.log)
        del Store.objects[bundle]
        self.assertEqual(self.check(), "fetch", self.log)
        self.assertIn("answered 404", self.log)

        # A bundle that is whole, and says that its known chat was something else.
        files = {}
        with tarfile.open(fileobj=io.BytesIO(good[bundle])) as tar:
            for m in tar:
                files[m.name] = tar.extractfile(m).read()
        inner = json.loads(files["manifest.json"])
        for change, words in ((lambda i: i["knownChat"].update(sha256="0" * 64), "does not read back as it was"),
                              (lambda i: i["contents"].update(chats=3), "holds 2 chats and 1 accounts, and the bundle names 3")):
            wrong = json.loads(json.dumps(inner))
            change(wrong)
            files["manifest.json"], made = json.dumps(wrong).encode(), io.BytesIO()
            with tarfile.open(fileobj=made, mode="w:gz") as tar:
                for name in sorted(files, key="manifest.json".__eq__):
                    info = tarfile.TarInfo(name)
                    info.size = len(files[name])
                    tar.addfile(info, io.BytesIO(files[name]))
            Store.objects[bundle] = made.getvalue()
            Store.objects[beside] = (json.dumps(dict(json.loads(good[beside]), contents=wrong["contents"], bytes=len(made.getvalue()),
                                                     sha256=hashlib.sha256(made.getvalue()).hexdigest()), indent=1) + "\n").encode()
            self.assertEqual(self.check(), "check", self.log)
            self.assertIn(words, self.log)

    def test_a_network_that_opens_late(self):
        first = late(os.path.join(self.tmp, "late-export"), os.path.join(self.bin, "kubectl"))
        self.assertEqual(self.job(offsite=False, PATH=first + ":" + self.env["PATH"]), "ok", self.log)
        first = late(os.path.join(self.tmp, "late-check"), shutil.which("curl"))
        self.assertEqual(self.check(PATH=first + ":" + self.env["PATH"]), "ok", self.log)
        self.server.shutdown()
        self.server.server_close()
        self.assertEqual(self.check(REACH_TRIES="1"), "fetch", self.log)
        self.assertIn("cannot reach the store", self.log)

    def test_one_failed_destination_does_not_stop_the_other(self):
        for fault, stored in (("INSIDE", "/site-backups/"), ("WRITER", "/tockmox-backups/")):
            Store.objects, Store.puts, Store.fault = {}, [], fault
            self.assertEqual(self.job(), "send", self.log)
            self.assertIn("could not store", self.log)
            self.assertEqual({p[:p.index("/", 1) + 1] for p in Store.puts}, {stored})
            self.assertEqual(len(Store.puts), 2)

    def test_too_large_for_the_shipped_store(self):
        self.assertEqual(self.job(SHIPPED_MAX_BYTES="1000"), "send", self.log)
        self.assertIn("shippedStore.maxBundleMiB", self.log)
        self.assertEqual({p[:14] for p in Store.puts}, {"/site-backups/"})

    def only_shipped(self, words, **k):
        """The off-site bundle cannot be made: the copy in the cluster is, and the job fails and says why."""
        self.assertEqual(self.job(**k), "send", self.log)
        self.assertIn(words, self.log)
        self.assertEqual({p[:17] for p in Store.puts}, {"/tockmox-backups/"})
        return self.log

    def test_an_image_without_age(self):
        bare = os.path.join(self.tmp, "bare")
        os.makedirs(bare)
        for tool in ("sh", "curl", "cat", "sed", "cut", "date", "mkdir", "basename", "dirname", "sha256sum", "helm", "python3"):
            os.symlink(shutil.which(tool), os.path.join(bare, tool))
        self.only_shipped("has no age program", PATH=self.bin + ":" + bare)

    def test_age_fails(self):
        with open(os.path.join(self.bin, "age"), "w") as f:
            f.write("#!/bin/sh\nfor a; do if [ \"$p\" = -o ]; then echo half > \"$a\"; fi; p=$a; done\necho 'age: error: no space' >&2\nexit 3\n")
        os.chmod(os.path.join(self.bin, "age"), 0o755)
        self.only_shipped("age failed (exit 3), so there is no off-site bundle: age: error: no space")

    def test_a_mistyped_key(self):
        wrong = self.public[:20] + ("q" if self.public[20] != "q" else "p") + self.public[21:]
        self.only_shipped("age failed", encryption={"agePublicKey": wrong})

    # ---- what must stop the job, with nothing that reads as a finished bundle
    def stops(self, where, words, *a, **k):
        self.assertEqual(self.job(*a, **k), where, self.log)
        self.assertIn(words, self.log)
        self.assertFalse([p for p in Store.puts if p.endswith(".manifest.json")], "a manifest was stored")
        self.assertFalse(os.path.exists(os.path.join(self.data, "chats-export-work")))

    def test_stops_when_the_stream_is_cut(self):
        for lost in ("12000", "100000", "310000"):
            self.stops("seal", "cut short", FAKE_CUT=lost)

    def test_the_archive_is_checked_file_by_file(self):
        """An archive that is a whole tar file and is still not a whole bundle."""
        import bundle
        copy = b"a database"
        good = {"format": "tockmox-bundle v1", "kind": "chats", "database": "c.db",
                "files": {"pre-upgrade/c.db": {"sha256": hashlib.sha256(copy).hexdigest(), "bytes": len(copy)}}}
        whole = [("pre-upgrade/c.db", copy), ("manifest.json", json.dumps(good).encode())]
        for words, members in ((None, whole), ("it has no manifest", whole[:1]),
                               ("not the one its manifest names", [("pre-upgrade/c.db", b"A database"), whole[1]]),
                               ("not the one its manifest names", [whole[0], ("uploads/more", b"x"), whole[1]]),
                               ("unexpected path", [("uploads/../../x", b"x")] + whole),
                               ("not laid out", whole + [("uploads/after", b"x")])):
            made = io.BytesIO()
            with tarfile.open(fileobj=made, mode="w") as tar:
                for name, body in members:
                    info = tarfile.TarInfo(name)
                    info.size = len(body)
                    tar.addfile(info, io.BytesIO(body))
            made.seek(0)
            if words is None:
                self.assertEqual(bundle.opened(made), good)
                continue
            with self.assertRaises(ValueError) as refused:
                bundle.opened(made)
            self.assertIn(words, str(refused.exception))

    def test_stops_on_no_protection_even_if_the_chart_were_wrong(self):
        self.stops("seal", "Nothing was written", PROTECTION="", AGE_PUBLIC_KEY="", SHIPPED_KEEP="")

    def test_stops_when_the_store_refuses(self):
        Store.fault = "refuse"
        self.stops("send", "could not store")

    def test_stops_when_the_store_keeps_something_else(self):
        Store.fault = "short"
        self.stops("send", "does not read back")

    def test_stops_when_it_is_too_large(self):
        self.stops("collect", "Nothing was exported", LIMIT_BYTES="1000")

    def test_stops_when_the_database_is_elsewhere(self):
        self.stops("collect", "nothing here to export", DATABASE_URL="postgresql://u:hidden@db/x")
        self.assertNotIn("hidden", self.log)

    def test_stops_when_the_uploads_are_elsewhere(self):
        self.stops("collect", "outside its volume", STORAGE_PROVIDER="s3")

    def test_stops_on_a_damaged_database(self):
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.db.close()
        with open(os.path.join(self.data, "webui.db"), "r+b") as f:
            f.seek(4096 * 2)
            f.write(b"\xff" * 4096)
        self.stops("collect", "Error")

    # ---- what a restore must refuse
    def test_restore_refuses(self):
        self.assertEqual(self.job(), "ok", self.log)
        paths = self.fetched()
        self.assertIn("encrypted. Give the private key", self.restore(paths, "--check", identity=False)[1])
        right, (_, self.private) = self.private, key_pair(self.tmp, "other.key")
        code, said = self.restore(paths, "--check")
        self.assertEqual((code, "could not open the bundle with this key" in said), (1, True), said)
        self.private = right
        code, said = self.restore(paths, "--context", "lab", "--yes", FAKE_VERSION="v0.13.9")
        self.assertEqual((code, "cannot read a newer one's database" in said), (1, True), said)
        os.makedirs(os.path.join(self.tmp, "c"))
        new, db = console(os.path.join(self.tmp, "c"), ["kept"], {"1_notes.txt": b"other notes"})
        db.close()
        code, said = self.restore(paths, "--context", "lab", "--yes", FAKE_DATA=new)
        self.assertEqual((code, "different file at uploads/1_notes.txt" in said), (1, True), said)
        self.assertEqual(os.listdir(os.path.join(new, "uploads")), ["1_notes.txt"])
        self.assertFalse(os.path.exists(os.path.join(new, "pre-upgrade")))
        with open(paths["bundle"], "r+b") as f:
            f.seek(-5, 2)
            f.write(b"wrong")
        self.assertIn("not the file its manifest names", self.restore(paths, "--check")[1])


class Render(unittest.TestCase):
    KEY = "age1" + "q" * 58  # a placeholder of the right shape, and nobody's key: these tests render and never encrypt

    def on(self, encryption=None, **destination):
        return {"enabled": True, "encryption": {"agePublicKey": self.KEY} if encryption is None else encryption, "destination": dict(STORE, **destination)}

    ALL = ["ConfigMap", "CronJob", "NetworkPolicy", "PrometheusRule", "Role", "RoleBinding", "ServiceAccount"]

    def kinds(self, export, *more, name=NAME):
        code, error, docs = render(export, *more)
        self.assertEqual(code, 0, error)
        return sorted(d["kind"] for d in docs if d["metadata"]["name"] == name)

    def test_follows_the_backups(self):
        self.assertEqual(self.kinds({}), self.ALL)
        self.assertEqual(self.kinds({}, name=CHECK), ["CronJob", "NetworkPolicy", "PrometheusRule", "ServiceAccount"])
        self.assertEqual(self.kinds({"enabled": False}), [])
        self.assertEqual(self.kinds({}, "--set", "capabilities.dataProtection.enabled=false"), [])
        self.assertEqual(self.kinds({}, "--set", "capabilities.observability.enabled=false"), [k for k in self.ALL if k != "PrometheusRule"])
        self.assertEqual(self.kinds({"restoreCheck": {"enabled": False}}, name=CHECK), [])

    def test_the_databases_target_is_the_chats_target(self):
        docs = render({}, "--set", "modelGateway.database.backup.objectStore.endpoint=http://store.backups.svc:9000",
                      "--set", "modelGateway.database.backup.objectStore.bucket=other")[2]
        env = {e["name"]: e.get("value") for e in named(docs, "CronJob")[0]["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["env"]}
        self.assertEqual((env["TARGETS"], env["SHIPPED_ENDPOINT"], env["SHIPPED_BUCKET"]), ("shipped", "http://store.backups.svc:9000", "other"))
        out = named(docs, "NetworkPolicy")[0]["spec"]["egress"][-1]
        self.assertEqual((out["to"][0]["namespaceSelector"]["matchLabels"], out["ports"][0]["port"]), ({"kubernetes.io/metadata.name": "backups"}, 9000))

    def test_says_so_when_it_cannot_run(self):
        """Backups are on and the chats' one cannot run: an alert, never a silent gap, and never a refused upgrade."""
        away = ("--set", "modelGateway.database.backup.objectStore.endpoint=https://s3.example.com")
        for words, more in (("outside this cluster", away),
                            ("does not know", ("--set", "modelGateway.database.backup.objectStoreName=mine", "--set", "modelGateway.database.backup.objectStore.create=false")),
                            ("Tockmox UI's image", ("--set", "tockmoxUi.enabled=false", "--set", "tockmoxUi.image=", "--set", "tockmoxUi.imageRepository=")),
                            ("without a volume", ("--set", "open-webui.persistence.enabled=false"))):
            code, error, docs = render({}, *more)
            if code and "tockmox-ai" in error and words not in error:  # another part of the layer needs that value too
                self.skipTest(error)
            self.assertEqual(code, 0, error)
            self.assertEqual([d["kind"] for d in docs if d["metadata"]["name"] in (NAME, CHECK)], ["PrometheusRule"], words)
            rule = named(docs, "PrometheusRule")[0]["spec"]["groups"][0]["rules"][0]
            self.assertEqual(rule["alert"], "TockmoxChatsUnbacked")
            self.assertIn(words, rule["annotations"]["description"])
            code, error, _ = render({"enabled": True}, *more)
            self.assertNotEqual(code, 0, words)
            self.assertIn(words, error)
        # The databases go off-site and the site names a destination: that one alone, and nothing here to check weekly.
        self.assertEqual(self.kinds(self.on(), *away), self.ALL)
        self.assertEqual(self.kinds(self.on(), *away, name=CHECK), [])
        self.assertEqual(self.kinds({}, "--set", "modelGateway.upgradeBackup.openWebuiClusterName=console-db"), [])

    def test_both_kinds_of_age_key(self):
        long = "age1pq1" + "q" * 1952  # what age-keygen makes by default from 1.4 on
        for key in (self.KEY, long):
            code, error, docs = render(self.on({"agePublicKey": key}))
            self.assertEqual(code, 0, error)
            self.assertIn(key, json.dumps(named(docs, "CronJob")))
        self.assertIn("is not an age public key", render(self.on({"agePublicKey": long[:-1]}))[1])

    def test_refuses(self):
        for words, export in (
                ("nothing says how the bundle is protected", self.on({})),
                ("nothing says how the bundle is protected", dict(self.on({}), enabled=None)),
                ("nothing says how the bundle is protected", self.on({"destinationIsEncrypted": False})),
                ("holds a PRIVATE key", self.on({"agePublicKey": "AGE-SECRET-KEY-1" + "Q" * 58})),
                ("is not an age public key", self.on({"agePublicKey": "age1short"})),
                ("destination.endpoint is empty", self.on(endpoint="")),
                ("destination.bucket is empty", self.on(bucket="")),
                ("destination.credentialsSecret is empty", self.on(credentialsSecret="")),
                ("must be the address of the store alone", self.on(endpoint="https://s3.example.com/bucket")),
                ("must be the address of the store alone", self.on(endpoint="s3.example.com")),
                ("inside this cluster", self.on(endpoint="http://tockmox-garage.tockmox-platform.svc:3900")),
                ("cross the network unencrypted", self.on({"destinationIsEncrypted": True}, endpoint="http://s3.example.com"))):
            code, error, _ = render(export)
            self.assertNotEqual(code, 0, words)
            self.assertIn(words, error)
        code, error, _ = render(self.on(), "--set", "modelGateway.upgradeBackup.openWebuiClusterName=console-db")
        self.assertIn("is on CloudNativePG", error)

    def test_reach_and_rights(self):
        docs = render(self.on(endpoint="https://192.0.2.10:9000", cidrs=["192.0.2.10/32"]))[2]
        out = named(docs, "NetworkPolicy")[0]["spec"]["egress"][-1]
        self.assertEqual(out, {"to": [{"ipBlock": {"cidr": "192.0.2.10/32"}}], "ports": [{"port": 9000, "protocol": "TCP"}]})
        out = named(render(self.on())[2], "NetworkPolicy")[0]["spec"]["egress"][-1]
        self.assertEqual(out["ports"][0]["port"], 443)
        self.assertIn("192.168.0.0/16", out["to"][0]["ipBlock"]["except"])
        rules = named(docs, "Role")[0]["rules"]
        self.assertEqual([(r["resources"], r["resourceNames"], r["verbs"]) for r in rules],
                         [(["pods"], ["t-open-webui-0"], ["get"]), (["pods/exec"], ["t-open-webui-0"], ["create"])])


if __name__ == "__main__":
    unittest.main(verbosity=2)
