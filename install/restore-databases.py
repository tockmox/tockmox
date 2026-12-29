#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bring an exported database back, beside the one in use and never over it.

  restore-databases.py --bundle FILE --manifest FILE [--identity AGE_KEY_FILE] --check
  restore-databases.py --bundle FILE --manifest FILE [--identity AGE_KEY_FILE] --context CONTEXT

--check opens the bundle on this machine, checks every file in it, says what it holds and
changes nothing.

A bundle holds one database: the model gateway's (gateway-...) or Authentik's (signin-...).
--context does the same, then makes a NEW database in the CloudNativePG Cluster, named after the one that was copied and the time of the
copy, loads the dump into it, and compares the rows of every table with the numbers taken
with the dump. The application goes on with the database it has until you commit the block
this prints. If anything fails, the new database is removed again and nothing else changed.

Restore the sealing key and the site first (docs/operations/backup-restore.md, "Restore a
whole site from an export"): what is encrypted inside these databases opens only with the
Secrets of the site they came from.

Needs python3, age for an encrypted bundle, and kubectl for --context. Standard library only.
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
FILES = os.path.join(HERE, "..", "charts", "tockmox-ai", "files")
KINDS = {
    "gateway": {
        "what": "the model gateway's database", "namespace": "tockmox-ai", "cluster": "tockmox-litellm-db",
        "count": ('public."LiteLLM_VerificationToken"', "gateway keys"),
        # What the running version has applied. A copy with a step it does not know is newer.
        "schema": ("public._prisma_migrations", "SELECT migration_name FROM public._prisma_migrations WHERE finished_at IS NOT NULL"),
        "commit": """
# site/values/ai.yaml
litellm:
  db:
    database: %s
"""},
    "signin": {
        "what": "Authentik's database", "namespace": "tockmox-authentik", "cluster": "tockmox-authentik-db",
        "count": ("public.authentik_core_user", "accounts"),
        "schema": ("public.authentik_version_history", "SELECT DISTINCT version FROM public.authentik_version_history"),
        "commit": """
# site/values/identity.yaml
authentik:
  authentik:
    postgresql:
      name: %s

# site/values/ai.yaml ... only if the nightly export copies this database here too
modelGateway:
  databasesExport:
    signIn:
      database: %s
"""},
}
SPARE = 512 * 1024 * 1024


def stop(message):
    print("restore databases: " + message, file=sys.stderr)
    sys.exit(1)


def shared():
    spec = importlib.util.spec_from_file_location("bundle", os.path.join(FILES, "chats-export", "bundle.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def newer(kind, copied, running):
    """What the copy has seen that the running application has not. Empty: it can be used."""
    if kind == "gateway":
        return sorted(copied - running)
    number = lambda v: tuple(int(n) for n in re.findall(r"\d+", v)[:3])
    top = max(map(number, running), default=())
    return sorted(v for v in copied if number(v) > top)


class Server:
    """psql and pg_restore in the Cluster's primary pod, over kubectl exec."""

    def __init__(self, context, namespace, cluster):
        self.kubectl = ["kubectl", "--context", context, "-n", namespace]
        r = subprocess.run(self.kubectl + ["get", "cluster.postgresql.cnpg.io", cluster, "-o", "json"], capture_output=True, text=True)
        if r.returncode:
            stop("cannot read the Cluster %s: %s" % (cluster, r.stderr.strip()))
        about = json.loads(r.stdout)
        self.pod = about.get("status", {}).get("currentPrimary")
        start = about["spec"].get("bootstrap", {})
        start = start.get("initdb") or start.get("recovery") or {}
        self.database, self.owner = start.get("database"), start.get("owner")
        if not self.pod or not self.database or not self.owner:
            stop("the Cluster %s does not say which pod is its primary, or which database and owner it has. Is it running?" % cluster)

    def run(self, *command, **k):
        return subprocess.run(self.kubectl + ["exec", "-i", self.pod, "-c", "postgres", "--"] + list(command), stdout=subprocess.PIPE, stderr=subprocess.PIPE, **k)

    def sql(self, database, text):
        r = self.run("psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database, input=text.encode())
        if r.returncode:
            raise ValueError("the database refused: %s" % r.stderr.decode(errors="replace").strip())
        return r.stdout.decode().strip()


def schema(server, database, kind):
    table, query = KINDS[kind]["schema"]
    if server.sql(database, "SELECT to_regclass('%s') IS NOT NULL;" % table) != "t":
        return None
    return set(server.sql(database, query + ";").splitlines())


def restore(args, kind, inner, created, counts, folder):
    about = KINDS[kind]
    server = Server(args.context, args.namespace or about["namespace"], args.cluster or about["cluster"])
    new = "%s_r%s" % (re.sub(r"_r\d{8}t\d{6}z$", "", inner["database"]), created.lower())
    if not re.match(r"^[a-z][a-z0-9_]{0,62}$", new) or not re.match(r"^[a-z][a-z0-9_-]{0,62}$", server.owner):
        stop("the names %s and %s cannot be used as they are. Nothing was changed." % (new, server.owner))
    if int(server.sql("postgres", "SHOW server_version_num;")) // 10000 < inner["serverVersion"] // 10000:
        stop("the copy comes from PostgreSQL %d and this server is older. Nothing was changed." % (inner["serverVersion"] // 10000))
    if server.sql("postgres", "SELECT 1 FROM pg_database WHERE datname = '%s';" % new):
        stop("the database %s is already there, from an earlier restore. Use it, or drop it first. Nothing was changed." % new)
    running = schema(server, server.database, kind)
    r = server.run("sh", "-c", 'df -Pk "$PGDATA" | tail -n 1')
    free = int(r.stdout.split()[3]) * 1024 if r.returncode == 0 else 0
    # The load is written twice: to the tables, and to the log that CloudNativePG archives.
    need = inner["databaseBytes"] * 2 + SPARE
    if free < need:
        stop("the server's volume has %d MiB free and this needs %d MiB. A full volume stops the database in use. Nothing was changed." % (free >> 20, need >> 20))
    if not args.yes:
        print("\nThis makes the database %s in context %s, beside %s. It changes no other." % (new, args.context, server.database))
        if input("Type the context's name to go on: ") != args.context:
            stop("not confirmed. Nothing was changed.")
    server.sql("postgres", 'CREATE DATABASE "%s" OWNER "%s" TEMPLATE template0;' % (new, server.owner))
    try:
        with open(os.path.join(folder, kind + ".dump"), "rb") as f:
            r = server.run("pg_restore", "-U", "postgres", "-d", new, "--no-owner", "--no-acl", "--role=" + server.owner,
                           "--exit-on-error", "--single-transaction", stdin=f)
        if r.returncode:
            raise ValueError("pg_restore failed: %s" % r.stderr.decode(errors="replace").strip()[-600:])
        with open(os.path.join(FILES, "databases-export", "counts.sql")) as f:
            have = json.loads(server.sql(new, f.read()))
        if have != counts:
            wrong = sorted(t for t in set(have) | set(counts) if have.get(t) != counts.get(t))
            raise ValueError("%d tables do not have the rows they had, %s first." % (len(wrong), wrong[0]))
        copied = schema(server, new, kind)
        if copied and running:
            unknown = newer(kind, copied, running)
            if unknown:
                raise ValueError("the copy comes from a newer version of the application than the one running here (%s). Install that version or a later one first." % unknown[-1])
        elif copied:
            raise ValueError("the application has not set up its own database %s here yet, so its version cannot be compared. Let it start once, then run this again." % server.database)
        server.sql(new, "ANALYZE;")
    except BaseException as error:
        try:
            server.sql("postgres", 'DROP DATABASE IF EXISTS "%s" WITH (FORCE);' % new)
            left = "The new database was removed again. Nothing else changed."
        except (OSError, ValueError):
            left = "The new database %s could not be removed: drop it by hand. Nothing else changed." % new
        if not isinstance(error, (OSError, ValueError)):
            print("restore databases: stopped. " + left, file=sys.stderr)
            raise
        stop("%s %s" % (error, left))
    print("restore databases: %s holds the copy: %d tables, every row count equal." % (new, len(counts)))
    print("\nNothing has changed for the application yet. To put the copy into service, commit this to\n"
          "your site repository, merged into the blocks you have:")
    print(about["commit"].replace("%s", new))
    print("The database %s stays as it is. To go back, revert the commit." % server.database)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bundle", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--identity", help="the age private key file")
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true")
    what.add_argument("--context", help="the kubectl context of the cluster to restore to")
    p.add_argument("--namespace", help="where the Cluster is, if not the shipped namespace")
    p.add_argument("--cluster", help="its name, if not the shipped one")
    p.add_argument("--yes", action="store_true", help="do not ask for the context's name")
    args = p.parse_args()
    # The data lies here in the clear while this runs: a private directory, removed at the end.
    with tempfile.TemporaryDirectory(prefix="restore-databases-") as folder:
        try:
            whole = shared().open_bundle(args.bundle, args.manifest, args.identity, folder)
            kind, inner = whole["kind"], whole["contents"]
            if kind not in KINDS:
                stop("this bundle holds %s. Use restore-chats.py for the chats." % kind)
            with open(os.path.join(folder, "counts.json")) as f:
                counts = json.load(f)
            table, noun = KINDS[kind]["count"]
            print("restore databases: the bundle is whole. It holds %s, copied %s from PostgreSQL %d: %d tables, %s %s." % (
                KINDS[kind]["what"], whole["created"], inner["serverVersion"] // 10000, len(counts), counts.get(table, "no table of"), noun))
            if args.context:
                restore(args, kind, inner, whole["created"], counts, folder)
        except (OSError, EOFError, ValueError, KeyError) as error:
            stop("%s" % error)


if __name__ == "__main__":
    main()
