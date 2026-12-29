# SPDX-License-Identifier: Apache-2.0
# STARTS open-applications.py, AND WAITS QUIETLY FOR A NEW INSTALL (templates/open-applications.yaml runs this).
#
# The CronJob runs from the moment it is installed, which is before Authentik has a database, and then before it has
# made its tables. On a new install neither is a fault, so the run ends cleanly and the next one tries again. New means
# that no list was ever written and that the ConfigMap is less than an hour old.
#
# Nothing else ends cleanly: with a database that answers, a refused password, a killed process and an error in the script
# fail the run from the first minute.
import datetime
import json
import os
import socket
import ssl
import subprocess
import sys
import urllib.request

SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"
NOT_READY = 75          # as in open-applications.py
NEW_INSTALL_S = 3600


def configmap():
    """The ConfigMap as it stands. The Job may only patch it, and an empty patch changes nothing and answers with it."""
    base = os.environ.get("TOCKMOX_KUBE_URL", "")
    if not base:
        host = os.environ["KUBERNETES_SERVICE_HOST"]
        base = "https://%s:%s" % ("[%s]" % host if ":" in host else host, os.environ.get("KUBERNETES_SERVICE_PORT", "443"))
    sa_dir = os.environ.get("TOCKMOX_SA_DIR", SA_DIR)
    with open(os.path.join(sa_dir, "token"), encoding="utf-8") as fh:
        token = fh.read().strip()
    handlers = [urllib.request.ProxyHandler({})]
    if base.startswith("https://"):
        handlers.append(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=os.path.join(sa_dir, "ca.crt"))))
    req = urllib.request.Request(
        "%s/api/v1/namespaces/%s/configmaps/%s" % (base.rstrip("/"), os.environ["TOCKMOX_REPORT_NAMESPACE"],
                                                  os.environ["TOCKMOX_REPORT_CONFIGMAP"]),
        data=b"{}", method="PATCH",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/merge-patch+json"})
    with urllib.request.build_opener(*handlers).open(req, timeout=30) as r:
        return json.loads(r.read())


def new_install(cm):
    """No list was ever written, and the ConfigMap is less than an hour old."""
    if cm.get("data"):
        return False
    made = datetime.datetime.strptime(cm["metadata"]["creationTimestamp"], "%Y-%m-%dT%H:%M:%SZ")
    age = datetime.datetime.now(datetime.timezone.utc) - made.replace(tzinfo=datetime.timezone.utc)
    return age.total_seconds() < NEW_INSTALL_S


def setting(key):
    """One of Authentik's settings, read by Authentik itself: a site may give it as a file or a variable."""
    out = subprocess.run([sys.executable, "-m", "authentik.lib.config", key], stdout=subprocess.PIPE, text=True, check=True, timeout=60)
    value = out.stdout.strip().splitlines()[-1]
    if value == "None":
        raise ValueError("no value for " + key)
    return value


def database_answers():
    """Does anything listen at the database's address? Signing in is left to `ak`, and so is everything when the address
    cannot be looked up: this check may never stop a run that would have worked."""
    try:
        port, hosts = int(setting("postgresql.port")), setting("postgresql.host").split(",")
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as e:
        print("The database's address could not be looked up (%s), so the run goes on without the check." % type(e).__name__)
        return True
    for host in hosts:
        try:
            socket.create_connection((host.strip(), port), timeout=10).close()
            return True
        except OSError as e:
            print("%s:%d does not answer: %s" % (host.strip(), port, e))
    return False


def main(args):
    if database_answers() or not new_install(configmap()):
        rc = subprocess.run(["ak"] + args).returncode
        if rc != NOT_READY or not new_install(configmap()):
            return rc if rc >= 0 else 1
    print("Sign-in is not up yet, which is normal on a new install. The next run tries again.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
