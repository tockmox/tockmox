# SPDX-License-Identifier: Apache-2.0
"""tests/databases-export/run.sh runs this; its header says what is real here and what is not."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

import yaml

ROOT = os.getcwd()
PG = os.environ["PG_BIN"]
RESTORE = os.path.join(ROOT, "install", "restore-databases.py")
NAME = "tockmox-databases-export"
KEY = "age1" + "q" * 58  # a placeholder of the right shape, and nobody's key: these tests render and never encrypt
STORE = {"endpoint": "https://s3.example.com", "bucket": "site-backups", "credentialsSecret": "chats-export-s3"}
# PostgreSQL refuses to run as root, which is who some CI containers are.
AS = {"user": "nobody"} if os.getuid() == 0 else {}

GATEWAY = """
CREATE TABLE _prisma_migrations(id text PRIMARY KEY, migration_name text, finished_at timestamptz);
INSERT INTO _prisma_migrations VALUES('1', '20250101000000_first', now()), ('2', '20260601000000_second', now());
CREATE TABLE "LiteLLM_TeamTable"(team_id text PRIMARY KEY, members jsonb);
CREATE TABLE "LiteLLM_VerificationToken"(token text PRIMARY KEY, key_alias text UNIQUE, spend float8, team_id text REFERENCES "LiteLLM_TeamTable");
CREATE TABLE "LiteLLM_SpendLogs"(id bigserial PRIMARY KEY, note text);
CREATE VIEW spend_by_note AS SELECT note, count(*) FROM "LiteLLM_SpendLogs" GROUP BY note;
"""
GATEWAY_ROWS = """
INSERT INTO "LiteLLM_TeamTable" VALUES('t1', '{"who": ["ada"]}');
INSERT INTO "LiteLLM_VerificationToken" VALUES('hash-of-a-key-we-know', 'ada', 1.5, 't1'), ('hash-two', 'grace', 0, NULL);
INSERT INTO "LiteLLM_SpendLogs"(note) SELECT 'n' || g % 7 FROM generate_series(1, 5000) g;
"""
SIGNIN = """
CREATE SCHEMA template;
CREATE TABLE template.kept(id int);
CREATE TABLE authentik_version_history(id bigserial PRIMARY KEY, version text);
INSERT INTO authentik_version_history(version) VALUES('2026.5.4'), ('2026.8.7');
CREATE TABLE authentik_core_user(id serial PRIMARY KEY, username text UNIQUE, password text, avatar bytea);
"""
SIGNIN_ROWS = "INSERT INTO authentik_core_user(username, password, avatar) VALUES('ada', 'pbkdf2_sha256$x', '\\x00ff'), ('grace', '', NULL), ('naïve', '', NULL);"


class Postgres:
    """A real server: TLS and SCRAM over TCP as CloudNativePG has it, its own superuser over the socket."""

    def __init__(self, folder):
        self.folder, self.data = folder, os.path.join(folder, "d")
        os.makedirs(folder)
        os.chmod(folder, 0o777)
        self.do(PG + "/initdb", "-D", self.data, "-U", "postgres", "-A", "trust", "-E", "UTF8", "--locale=C", "--no-sync")
        self.do("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=db", "-keyout", self.data + "/server.key", "-out", self.data + "/server.crt")
        self.do("sh", "-c", "chmod 600 %s/server.key && printf 'local all all trust\\nhostssl all all 127.0.0.1/32 scram-sha-256\\n' > %s/pg_hba.conf" % (self.data, self.data))
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = str(s.getsockname()[1])
        self.do(PG + "/pg_ctl", "-D", self.data, "-w", "-l", folder + "/log", "-o",
                "-p %s -k %s -c listen_addresses=127.0.0.1 -c ssl=on -c fsync=off" % (self.port, folder), "start")

    def do(self, *command):
        r = subprocess.run(command, capture_output=True, text=True, cwd="/", **AS)
        if r.returncode:
            raise RuntimeError(r.stdout + r.stderr)

    def stop(self):
        self.do(PG + "/pg_ctl", "-D", self.data, "-m", "immediate", "stop")

    def env(self):
        return {"PGHOST": self.folder, "PGPORT": self.port, "PGDATA": self.data}

    def sql(self, database, text, user="postgres"):
        r = subprocess.run([PG + "/psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", database],
                           input=text, capture_output=True, text=True, env=dict(os.environ, **self.env()))
        if r.returncode:
            raise RuntimeError(r.stderr)
        return r.stdout.strip()

    def names(self):
        return self.sql("postgres", "SELECT string_agg(datname, ' ' ORDER BY datname) FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres';")


KUBECTL = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
a = sys.argv[1:]
assert a[:2] == ["--context", "lab"], a
if "get" in a:
    name = a[a.index("cluster.postgresql.cnpg.io") + 1]
    app = {"tockmox-litellm-db": "litellm", "tockmox-authentik-db": "authentik"}[name]
    print(json.dumps({"spec": {"bootstrap": {"initdb": {"database": app, "owner": app}}}, "status": {"currentPrimary": name + "-1"}}))
    sys.exit()
command = a[a.index("--") + 1:]
if os.environ.get("FAKE_OLD") and command[0] == "psql":
    text = sys.stdin.read()
    if "server_version_num" in text: print(os.environ["FAKE_OLD"]); sys.exit()
    sys.exit(subprocess.run(command, input=text, text=True).returncode)
if os.environ.get("FAKE_DF") and command[0] == "sh":
    print(os.environ["FAKE_DF"]); sys.exit()
if os.environ.get("FAKE_CUT") and command[0] == "pg_restore":  # the stream is lost on the way in
    sys.exit(subprocess.run(command, input=sys.stdin.buffer.read()[:-int(os.environ["FAKE_CUT"])]).returncode)
r = subprocess.run(command)
if os.environ.get("FAKE_LOST") and command[0] == "pg_restore":  # it says it worked, and a row is gone
    subprocess.run(["psql", "-q", "-U", "postgres", "-d", command[command.index("-d") + 1], "-c", os.environ["FAKE_LOST"]])
sys.exit(r.returncode)
'''


class Store(http.server.BaseHTTPRequestHandler):
    objects, puts = {}, []

    def answer(self, code, body=b""):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        Store.puts.append(self.path)
        Store.objects[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
        self.answer(200)

    def do_GET(self):
        self.answer(200, Store.objects[self.path]) if self.path in Store.objects else self.answer(404)

    def log_message(self, *_):
        pass


def render(chart, values):
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as f:
        yaml.safe_dump(values, f)
        f.flush()
        r = subprocess.run(["helm", "template", "t", "charts/" + chart, "-f", "ci/values.yaml", "-f", f.name], capture_output=True, text=True)
    return r.returncode, r.stderr, [d for d in yaml.safe_load_all(r.stdout) if d] if r.returncode == 0 else []


def ai(key=KEY, export=None, **gateway):
    return render("tockmox-ai", {"modelGateway": dict({"chatsExport": {"encryption": {"agePublicKey": key}, "destination": dict(STORE, prefix="site-a")},
                                                       "databasesExport": dict({"enabled": True}, **(export or {}))}, **gateway)})


def named(docs, kind, name=NAME):
    return [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]


def make_role(server, cluster, password):
    """The role as the rendered Cluster asks CloudNativePG to keep it."""
    role, = cluster["spec"]["managed"]["roles"]
    options = "LOGIN" if role["login"] else "NOLOGIN"
    for word in ("superuser", "createdb", "createrole", "replication", "bypassrls"):
        options += " " + word if role.get(word) else ""
    server.sql("postgres", "CREATE ROLE %s %s PASSWORD '%s' CONNECTION LIMIT %d IN ROLE %s;" % (
        role["name"], options, password, role["connectionLimit"], ", ".join(role["inRoles"])))
    return role["name"]


class Databases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="db")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        os.chmod(cls.tmp, 0o755)
        cls.key = os.path.join(cls.tmp, "site.key")
        subprocess.run(["age-keygen", "-o", cls.key], check=True, capture_output=True)
        cls.public = subprocess.run(["age-keygen", "-y", cls.key], check=True, capture_output=True, text=True).stdout.strip()
        code, error, cls.docs = ai(cls.public)
        assert code == 0, error
        code, error, identity = render("tockmox-identity", {"identity": {"database": {"exportRole": {"enabled": True}}}})
        assert code == 0, error
        cls.a, cls.b = Postgres(cls.tmp + "/a"), Postgres(cls.tmp + "/b")
        cls.addClassCleanup(cls.a.stop)
        cls.addClassCleanup(cls.b.stop)
        for server, rows in ((cls.a, True), (cls.b, False)):
            for app, tables, more in (("litellm", GATEWAY, GATEWAY_ROWS), ("authentik", SIGNIN, SIGNIN_ROWS)):
                server.sql("postgres", "CREATE ROLE %s LOGIN PASSWORD 'app';" % app)
                server.sql("postgres", "CREATE DATABASE %s OWNER %s;" % (app, app))
                server.sql(app, tables + (more if rows else ""), user=app)
        cls.role = make_role(cls.a, named(cls.docs, "Cluster", "tockmox-litellm-db")[0], "read")
        assert named(identity, "Cluster", "tockmox-authentik-db")[0]["spec"]["managed"] == named(cls.docs, "Cluster", "tockmox-litellm-db")[0]["spec"]["managed"] | {
            "roles": [dict(named(cls.docs, "Cluster", "tockmox-litellm-db")[0]["spec"]["managed"]["roles"][0], passwordSecret={"name": "tockmox-authentik-db-export"})]}
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Store)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)
        os.makedirs(cls.tmp + "/bin")
        with open(cls.tmp + "/bin/kubectl", "w") as f:
            f.write(KUBECTL)
        os.chmod(cls.tmp + "/bin/kubectl", 0o755)

    def setUp(self):
        Store.objects, Store.puts = {}, []
        self.addCleanup(self.drop_restored)

    def drop_restored(self):
        for name in self.b.names().split():
            if "_r2" in name:
                self.b.sql("postgres", "DROP DATABASE %s;" % name)

    def job(self, **env):
        """Run the rendered job's containers in order; stop at the first that fails, as a pod does."""
        scripts, work = os.path.join(self.tmp, "scripts"), os.path.join(self.tmp, "work")
        for folder in (scripts, work):
            shutil.rmtree(folder, ignore_errors=True)
            os.makedirs(folder)
        for name, text in named(self.docs, "ConfigMap")[0]["data"].items():
            with open(os.path.join(scripts, name), "w") as f:
                f.write(text)
        pod = named(self.docs, "CronJob")[0]["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        base = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        self.log = ""
        for c in pod["initContainers"] + pod["containers"]:
            own = {e["name"]: str(e["value"]) for e in c["env"] if "value" in e}
            own = {k: v.replace("/scripts", scripts).replace("/work", work) if k in ("SCRIPTS", "WORK") else v for k, v in own.items()}
            if c["name"] == "collect":
                self.assertTrue(own["GATEWAY_HOST"].endswith("-rw.tockmox-ai.svc") and own["SIGNIN_HOST"].endswith("-rw.tockmox-authentik.svc"), own)
                own.update(PATH=PG + ":" + base["PATH"], PGPORT=self.a.port, GATEWAY_HOST="127.0.0.1", SIGNIN_HOST="127.0.0.1",
                           GATEWAY_USER=self.role, SIGNIN_USER=self.role, GATEWAY_PASSWORD="read", SIGNIN_PASSWORD="read")
            if c["name"] == "send":
                own.update(OFFSITE_KEY_ID="WRITER", OFFSITE_KEY_SECRET="made-up", OFFSITE_ENDPOINT="http://127.0.0.1:%d" % self.server.server_port)
            r = subprocess.run([p.replace("/scripts", scripts).replace("/work", work) for p in c["command"]],
                               env=dict(base, **dict(own, **env)), capture_output=True, text=True)
            self.log += r.stdout + r.stderr
            if r.returncode:
                return c["name"]
        return "ok"

    def fetched(self):
        """{kind: {bundle, manifest}} of what the store holds."""
        paths = {}
        for key, body in Store.objects.items():
            name = os.path.basename(key)
            path = os.path.join(self.tmp, name)
            paths.setdefault(name.split("-")[0], {})["manifest" if name.endswith(".manifest.json") else "bundle"] = path
            with open(path, "wb") as f:
                f.write(body)
        return paths

    def restore(self, paths, *more, **env):
        r = subprocess.run([sys.executable, "-B", RESTORE, "--bundle", paths["bundle"], "--manifest", paths["manifest"], "--identity", self.key, *more],
                           env=dict(os.environ, **dict(self.b.env(), PATH=self.tmp + "/bin:" + PG + ":" + os.environ["PATH"], **env)), capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def into(self, kind, paths, **env):
        return self.restore(paths[kind], "--context", "lab", "--yes", **env)

    # ---- the whole way round
    def test_round_trip_into_new_databases(self):
        self.assertEqual(self.job(), "ok", self.log)
        self.assertEqual([p.rsplit("/", 1)[0] for p in Store.puts], ["/site-backups/site-a/databases"] * 4)
        self.assertEqual([p.split(".", 1)[1] for p in Store.puts], ["tar.gz.age", "manifest.json"] * 2)
        for body in Store.objects.values():
            for word in (b"hash-of-a-key-we-know", b"pbkdf2", b"authentik_core_user"):
                self.assertNotIn(word, body)
        paths = self.fetched()
        for kind, words in (("gateway", "4 tables, 2 gateway keys"), ("signin", "3 tables, 3 accounts")):
            code, said = self.restore(paths[kind], "--check")
            self.assertEqual((code, words in said), (0, True), said)
        self.assertEqual(self.b.names(), "authentik litellm")

        for kind, app, look in (("gateway", "litellm", 'SELECT * FROM "LiteLLM_VerificationToken" ORDER BY 1; SELECT * FROM "LiteLLM_TeamTable"; SELECT * FROM spend_by_note ORDER BY 1;'),
                                ("signin", "authentik", "SELECT * FROM authentik_core_user ORDER BY id; SELECT * FROM template.kept;")):
            code, said = self.into(kind, paths)
            self.assertEqual(code, 0, said)
            self.assertIn("every row count equal", said)
            block = {}
            for one in said.split("merged into the blocks you have:")[1].split("The database ")[0].split("# site/values/"):
                block.update(yaml.safe_load("# " + one) or {})
            new = block["litellm"]["db"]["database"] if kind == "gateway" else block["authentik"]["authentik"]["postgresql"]["name"]
            if kind == "signin":
                self.assertEqual(block["modelGateway"]["databasesExport"]["signIn"]["database"], new)
            self.assertEqual(self.b.sql(new, look), self.a.sql(app, look))
            # The application's own role owns it all, and can go on writing and migrating.
            self.assertEqual(self.b.sql(new, "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname IN ('public', 'template');"), app)
            self.b.sql(new, "CREATE TABLE next_step(id int); " + ('INSERT INTO "LiteLLM_SpendLogs"(note) VALUES(\'after\');' if kind == "gateway" else "INSERT INTO authentik_core_user(username) VALUES('new');"), user=app)
            code, again = self.into(kind, paths)
            self.assertEqual((code, "already there" in again), (1, True), again)
        self.assertEqual(self.b.sql("litellm", 'SELECT count(*) FROM "LiteLLM_VerificationToken";'), "0", "the database in use changed")
        self.assertEqual(self.b.sql("authentik", "SELECT count(*) FROM authentik_core_user;"), "0", "the database in use changed")

    def test_the_printed_values_render(self):
        """The block a restore prints is one the charts accept, and the export follows it."""
        code, error, docs = render("tockmox-ai", {"litellm": {"db": {"database": "litellm_r20261227t081500z"}},
                                                  "modelGateway": {"chatsExport": {"encryption": {"agePublicKey": KEY}, "destination": STORE},
                                                                   "databasesExport": {"enabled": True, "signIn": {"database": "authentik_r20261227t081500z"}}}})
        self.assertEqual(code, 0, error)
        env = {e["name"]: e.get("value") for e in named(docs, "CronJob")[0]["spec"]["jobTemplate"]["spec"]["template"]["spec"]["initContainers"][0]["env"]}
        self.assertEqual((env["GATEWAY_DATABASE"], env["SIGNIN_DATABASE"]), ("litellm_r20261227t081500z", "authentik_r20261227t081500z"))
        self.assertEqual(render("tockmox-identity", {"authentik": {"authentik": {"postgresql": {"name": "authentik_r20261227t081500z"}}}})[0], 0)

    def test_rows_written_during_the_copy(self):
        """The dump and the counts are of one moment, whatever the application writes meanwhile."""
        stop = threading.Event()

        def write():
            while not stop.is_set():
                self.a.sql("litellm", "INSERT INTO \"LiteLLM_SpendLogs\"(note) SELECT 'busy' FROM generate_series(1, 300);", user="litellm")
        t = threading.Thread(target=write)
        t.start()
        try:
            self.assertEqual(self.job(), "ok", self.log)
        finally:
            stop.set()
            t.join()
        code, said = self.into("gateway", self.fetched())
        self.assertEqual(code, 0, said)

    # ---- the role
    def test_the_role_reads_and_cannot_write(self):
        for text in ('DELETE FROM "LiteLLM_VerificationToken";', "CREATE TABLE mine(id int);", "ALTER TABLE \"LiteLLM_SpendLogs\" ADD x int;",
                     "CREATE DATABASE mine;", "SELECT pg_read_file('postgresql.conf');", "COPY _prisma_migrations TO PROGRAM 'true';"):
            with self.assertRaises(RuntimeError, msg=text) as refused:
                self.a.sql("litellm", text, user=self.role)
            self.assertRegex(str(refused.exception), "permission denied|must be owner")

    # ---- what must stop the job. One database that fails does not cost the other its copy
    def stops(self, *words, stored=("gateway",), **env):
        Store.objects, Store.puts = {}, []
        self.assertEqual(self.job(**env), "send" if stored else "collect", self.log)
        for one in words:
            self.assertIn(one, self.log)
        self.assertNotIn("PASSWORD", self.log)
        self.assertEqual(sorted({os.path.basename(p).split("-")[0] for p in Store.puts}), sorted(stored))

    def test_a_server_that_answers_late(self):
        first = os.path.join(self.tmp, "late")
        os.makedirs(first)
        for name in ("sleep", "pg_isready", "psql", "pg_dump"):  # refused until the job has waited twice
            with open(os.path.join(first, name), "w") as f:
                f.write("#!/bin/sh\n" + ("[ -e %s/1 ] && : > %s/2; : > %s/1\n" % (first, first, first) if name == "sleep" else
                                         '[ -e %s/2 ] || { echo "connection refused" >&2; exit 2; }\nexec %s/%s "$@"\n' % (first, PG, name)))
            os.chmod(os.path.join(first, name), 0o755)
        self.assertEqual(self.job(PATH=":".join((first, PG, os.environ["PATH"]))), "ok", self.log)

    def test_stops_when_no_server_answers(self):
        self.stops("gateway: the database server 127.0.0.1 does not answer", stored=(), PGPORT="1", REACH_TRIES="1")

    def test_stops_on_a_wrong_password(self):
        self.stops("signin: cannot read the database", "gateway: copied", SIGNIN_PASSWORD="wrong")
        self.stops("no database was copied", stored=(), SIGNIN_PASSWORD="wrong", GATEWAY_PASSWORD="wrong")

    def test_stops_without_tls(self):
        self.stops("cannot read the database", stored=(), PGSSLMODE="disable", PGCHANNELBINDING="prefer")

    def test_stops_when_it_is_too_large(self):
        self.stops("gateway: the dump is over", stored=(), LIMIT_BYTES="4000")

    def test_stops_on_an_empty_database(self):
        self.a.sql("postgres", "CREATE DATABASE nothing;")
        self.addCleanup(self.a.sql, "postgres", "DROP DATABASE nothing;")
        self.stops("gateway: the database nothing has no tables", stored=("signin",), GATEWAY_DATABASE="nothing")

    def test_stops_when_the_application_is_on_another_database(self):
        self.a.sql("postgres", "CREATE DATABASE authentik_r20260101t000000z OWNER authentik;")
        env = dict(os.environ, **self.a.env())
        live = subprocess.Popen([PG + "/psql", "-X", "-U", "authentik", "-d", "authentik_r20260101t000000z"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True)
        live.stdin.write("SELECT 1;\n")
        live.stdin.flush()
        live.stdout.readline()
        try:
            self.stops("uses the database authentik_r20260101t000000z, and this job is set to copy authentik")
        finally:
            live.stdin.close()
            live.wait()
            live.stdout.close()
            self.a.sql("postgres", "DROP DATABASE authentik_r20260101t000000z WITH (FORCE);")

    def test_stops_when_a_table_cannot_be_read(self):
        self.a.sql("litellm", "CREATE TABLE hidden(id int); ALTER TABLE hidden ENABLE ROW LEVEL SECURITY; ALTER TABLE hidden OWNER TO litellm;")
        self.addCleanup(self.a.sql, "litellm", "DROP TABLE hidden;")
        self.stops("gateway: pg_dump failed", stored=("signin",))

    # ---- what a restore must refuse, leaving the server as it was
    def test_restore_refuses(self):
        self.assertEqual(self.job(), "ok", self.log)
        paths = self.fetched()
        for words, database, env in (
                ("this server is older", "gateway", {"FAKE_OLD": "120001"}),
                ("MiB free and this needs", "gateway", {"FAKE_DF": "/dev/x 100 90 10 90% /"}),
                ("pg_restore failed", "gateway", {"FAKE_CUT": "3000"}),
                ("do not have the rows they had", "gateway", {"FAKE_LOST": 'DELETE FROM "LiteLLM_VerificationToken" WHERE key_alias = \'grace\';'})):
            code, said = self.into(database, paths, **env)
            self.assertEqual((code, words in said), (1, True), said)
            self.assertEqual(self.b.names(), "authentik litellm", words)

    def test_restore_refuses_a_newer_application(self):
        self.assertEqual(self.job(), "ok", self.log)
        paths = self.fetched()
        self.b.sql("litellm", "DELETE FROM _prisma_migrations WHERE id = '2';")
        self.addCleanup(self.b.sql, "litellm", "INSERT INTO _prisma_migrations VALUES('2', '20260601000000_second', now());")
        self.b.sql("authentik", "UPDATE authentik_version_history SET version = '2026.8.6' WHERE version = '2026.8.7';")
        self.addCleanup(self.b.sql, "authentik", "UPDATE authentik_version_history SET version = '2026.8.7' WHERE version = '2026.8.6';")
        for database in ("gateway", "signin"):
            code, said = self.into(database, paths)
            self.assertEqual((code, "comes from a newer version" in said), (1, True), said)
        self.b.sql("authentik", "ALTER TABLE authentik_version_history RENAME TO away;")
        self.addCleanup(self.b.sql, "authentik", "ALTER TABLE away RENAME TO authentik_version_history;")
        code, said = self.into("signin", paths)
        self.assertEqual((code, "Let it start once" in said), (1, True), said)
        self.assertEqual(self.b.names(), "authentik litellm")


class Render(unittest.TestCase):
    def test_off_by_default(self):
        code, error, docs = render("tockmox-ai", {})
        self.assertEqual(code, 0, error)
        self.assertFalse([d for d in docs if d["metadata"]["name"] == NAME])
        self.assertNotIn("managed", named(docs, "Cluster", "tockmox-litellm-db")[0]["spec"])
        code, error, docs = render("tockmox-identity", {})
        self.assertEqual(code, 0, error)
        self.assertFalse([d for d in docs if d["metadata"]["name"] == NAME])
        self.assertNotIn("managed", named(docs, "Cluster", "tockmox-authentik-db")[0]["spec"])

    def test_refuses(self):
        for words, answer in (("no database to copy", render("tockmox-ai", {"apps": {"litellm": {"enabled": False}}, "open-webui": {"enableOpenaiApi": False}, "modelGateway": {"chatsExport": {"encryption": {"agePublicKey": KEY}, "destination": STORE}, "databasesExport": {"enabled": True}}})),
                              ("nothing would be copied", ai(export={"gateway": {"enabled": False}, "signIn": {"enabled": False}})),
                              ("signin database has no secretName", ai(export={"signIn": {"secretName": ""}})),
                              ("how the bundle is protected", ai(key="")),
                              ("names no store", render("tockmox-ai", {"modelGateway": {"databasesExport": {"enabled": True}}}))):
            self.assertNotEqual(answer[0], 0, words)
            self.assertIn(words, answer[1])

    def test_reach_and_rights(self):
        code, error, docs = ai()
        self.assertEqual(code, 0, error)
        self.assertFalse([d for d in docs if d["kind"] in ("Role", "RoleBinding") and d["metadata"]["name"] == NAME])
        pod = named(docs, "CronJob")[0]["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        self.assertIs(pod["automountServiceAccountToken"], False)
        env = {e["name"]: e.get("value") for e in pod["initContainers"][0]["env"]}
        self.assertEqual((env["PGSSLMODE"], env["PGCHANNELBINDING"]), ("require", "require"))
        rules = [r for r in named(docs, "NetworkPolicy")[0]["spec"]["egress"] if r["ports"] == [{"port": 5432, "protocol": "TCP"}]]
        self.assertEqual([r["to"][0]["podSelector"]["matchLabels"]["cnpg.io/cluster"] for r in rules], ["tockmox-litellm-db", "tockmox-authentik-db"])
        code, error, docs = render("tockmox-identity", {"identity": {"database": {"exportRole": {"enabled": True}}}})
        door = named(docs, "NetworkPolicy")[0]["spec"]
        self.assertEqual(door["podSelector"]["matchLabels"]["cnpg.io/cluster"], "tockmox-authentik-db")
        source, = door["ingress"][0]["from"]
        self.assertEqual(source, {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "tockmox-ai"}},
                                  "podSelector": {"matchLabels": {"app.kubernetes.io/name": NAME}}})
        self.assertEqual(pod_labels(docs=ai()[2])["app.kubernetes.io/name"], NAME)


def pod_labels(docs):
    return named(docs, "CronJob")[0]["spec"]["jobTemplate"]["spec"]["template"]["metadata"]["labels"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
