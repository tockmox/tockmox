# SPDX-License-Identifier: Apache-2.0
"""The steps the page may run. Each is a fixed argument list; nothing else runs.

The options are written out here. A value from the page only ever fills the place
after its own option, and only after guard.py has checked it.
"""
import os

from guard import Refused, recovery_dir, recovery_file

SITE_NAME = "tockmox-site"
KEY_BACKUP = "sealed-secrets-key.enc"
KIT_NAME = "tockmox-recovery-kit"


class Step:
    def __init__(self, build, json=True, confirm=True):
        self.build = build
        self.json = json        # the command reports with --json
        self.confirm = confirm  # the command asks to confirm the cluster


class Run:
    """What one run of a step is built from."""

    def __init__(self, work, install_dir, answers, confirm, secret_file):
        self.work = work
        self.install_dir = install_dir
        self.answers = answers
        self.confirm = confirm
        self.secret_file = secret_file
        self.site = os.path.join(work, SITE_NAME)
        self.force_site = False
        self.keep_kit = False

    def answer(self, key):
        if key not in self.answers:
            raise Refused(409, "answer this first: " + key)
        return self.answers[key]

    def installer(self, *args):
        return [os.path.join(self.install_dir, "tockmox-install.sh")] + list(args)

    def yes(self):
        """The cluster, as the person confirmed it on this run. Never filled in here."""
        context = self.confirm.get("context")
        server = self.confirm.get("server")
        if not context or not server:
            raise Refused(409, "confirm the context and the server address first")
        if context != self.answer("context"):
            raise Refused(409, "the confirmed context is not the one that was answered")
        return ["--context", context, "--yes-context", context, "--yes-server", server, "--no-prompt"]


def _check(run):
    return [os.path.join(run.install_dir, "kit", "entrypoint.sh"), "kit-check"]


def _argocd(run):
    return run.installer("install-argocd", *run.yes(), "--json")


def _site(run):
    args = ["--config", os.path.join(run.work, "tockmox.yaml"), "--context", run.answer("context")]
    if run.force_site:
        args.append("--force")
    return run.installer(*args)


def _model(run):
    return run.installer("add-model", "--site", run.site,
                         "--name", run.answer("model_name"),
                         "--model", run.answer("model_id"),
                         "--api-base", run.answer("model_api_base"),
                         *run.yes(), "--json")


def _nodes(run):
    return run.installer("write-node-sources", "--site", run.site, *run.yes(), "--json")


def _secrets(run):
    mode = run.answer("sealing_mode")
    yes = run.yes()
    adopt = []
    if mode == "reuse":
        if not run.confirm.get("adopt"):
            raise Refused(409, "confirm the controller to adopt first")
        adopt = ["--yes-adopt", run.confirm["adopt"]]
    backup = recovery_file(recovery_dir(run.work, run.site), run.site, KEY_BACKUP)
    return run.installer("bootstrap-secrets", "--mode", mode, "--site", run.site, *yes, *adopt,
                         "--backup-out", backup,
                         "--passphrase-file", run.secret_file("passphrase"),
                         "--ntfy-password-file", run.secret_file("ntfy_password"))


def _publish(run):
    yes = run.yes()
    folder = recovery_dir(run.work, run.site)
    backup = recovery_file(folder, run.site, KEY_BACKUP)
    if not os.path.isfile(backup):
        raise Refused(409, "the key backup is not there yet; run the secrets step first")
    # The script refuses an existing kit, and the page deletes nothing: take the next free name.
    number = 1
    while True:
        name = KIT_NAME + ("" if number == 1 else "-%d" % number) + ".enc"
        if not os.path.lexists(os.path.join(folder, name)):
            break
        number += 1
    kit = recovery_file(folder, run.site, name)
    passfile = run.secret_file("passphrase")
    extra = []
    if run.keep_kit:
        # The kit from an earlier run is the one to keep. The script still writes one; this one
        # goes beside the passphrase file and is removed with it when the command ends.
        kit, extra = os.path.join(os.path.dirname(passfile), "scratch-kit.enc"), ["--scratch-kit"]
    return run.installer("bootstrap-forge", "--site", run.site, *yes,
                         "--kit-out", kit, *extra,
                         "--passphrase-file", passfile,
                         "--sealing-key-backup", backup)


def _signin(run):
    """The Git server's sign-in. It can only be connected once sign-in itself is running."""
    return run.installer("bootstrap-forge", "--site", run.site, *run.yes(), "--connect-sign-in")


def _apply(until):
    def build(run):
        return run.installer("apply", "--site", run.site, "--until", until, *run.yes(), "--json")
    return build


def _dns(run):
    return run.installer("test-dns", "--site", run.site, *run.yes(), "--json")


def _plain(name):
    def build(run):
        return run.installer(name, *run.yes(), "--json")
    return build


STEPS = {
    "check": Step(_check, json=False, confirm=False),
    "argocd": Step(_argocd),
    "site": Step(_site, json=False, confirm=False),
    "model": Step(_model),
    "nodes": Step(_nodes),
    "secrets": Step(_secrets, json=False),
    "publish": Step(_publish, json=False),
    "apply": Step(_apply("platform")),
    "dns": Step(_dns),
    "ready": Step(_apply("ready")),
    "signin": Step(_signin, json=False),
    "share-models": Step(_plain("share-models")),
    "test-alert": Step(_plain("test-alert")),
}
