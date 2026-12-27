#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
#
# The source offer for the copyleft packages in the published Tockmox UI image.
#
#   tools/ui-image-sources.py manifest --image NAME --version X.Y.Z \
#       --image-archive IMAGE.tar -o MANIFEST.json
#   tools/ui-image-sources.py bundle --manifest MANIFEST.json --out tockmox-ui-X.Y.Z-sources.tar \
#       [--manifest-out COMPLETED.json]
#   tools/ui-image-sources.py --selftest
#
# WHY. The UI image is built on Alpine, and some of the packages in its layers
# are under the GPL, the LGPL or the MPL (busybox, git, the GCC runtime
# libraries, readline and others). Publishing the image conveys those packages,
# so every release and release candidate carries their full source beside it
# (docs/development/releasing-background.md, "The one published image"). Where
# it is unclear whether a package needs it, the source is included.
#
# WHAT IT READS. The image itself, as the OCI archive `docker buildx build
# --output type=oci` writes, before it is published: the package database
# (lib/apk/db/installed) in EVERY layer of every platform, never the Dockerfile
# and never a package index. Every layer, because a registry serves every layer:
# a package that a later layer upgraded or removed is still in the layer below,
# and whoever pulls the image receives it. Each record names the package, its
# version, its license and the aports commit it was built from. The digest in
# the manifest is the one the archive carries, checked down to every layer.
# Then what did not come from Alpine: the Python interpreter (PYTHON_VERSION
# and PYTHON_SHA256 in the image's own settings), every Python package whose
# metadata names a copyleft license, every Rust crate a wheel's own SBOM lists
# under one, and the GCC runtime libraries that wheels bundle (*.libs/).
#
# WHAT IT WRITES.
#   manifest  every copyleft source package (by origin and version) in any layer,
#             with its licenses, aports commit, the binary packages it produced on
#             each platform, and whether the image as run still has it
#             (in_final_layer), then the rest under other_source_packages; the
#             non-copyleft origins are listed too, so the split can be audited.
#   bundle    one uncompressed tar (its members are already compressed), with,
#             per source package, the aport directory at that commit (APKBUILD,
#             patches, install scripts) and every upstream file its APKBUILD
#             names, each checked against the APKBUILD's own sha512sums. For the
#             rest, the upstream source archive, checked against the checksum the
#             image, the wheel's SBOM, PyPI or the GCC project gives for it. Then
#             MANIFEST.json (the manifest plus each file's sha512, sha256 and
#             size, and where each came from: the aports path at the commit, or
#             the APKBUILD's upstream URL) and README.txt (how to rebuild a
#             package). Member order, owners and times are fixed, and the mirror
#             a file was fetched from is logged, not recorded, so the same
#             inputs give the same bytes.
#
# WHAT IT REFUSES. An APKBUILD whose version is not the version in the image
# (the commit is wrong); any file whose sha512 does not match, or that the
# APKBUILD names without a sha512; a source scheme other than http, https or
# ftp; a copyleft package with no aports commit, or with two; an archive that
# holds more than one image, whose blobs do not match their digests, or whose
# layers come from different Alpine branches; a platform with no package
# database or no Python version; a library bundled in a wheel that it has no
# rule for; a tar of 2 GiB or more (GitHub's limit for one Release file). A
# refusal exits 1 and names what it refused, and no tar is left behind.
#
# WHAT IT DOES NOT DO. The copyleft test is a pattern over each license field
# (COPYLEFT below) and errs toward including: a choice such as "BSD-3-Clause OR
# GPL-2.0-or-later" is in. The manifest names what is left out under
# not_covered. It evaluates each APKBUILD with bash to read its source list, as
# abuild does; that runs the APKBUILD's top level, from the aports commit the
# image's own database names, with an empty environment and a timeout.
#
# Standard library only; python3 and bash on PATH.

import argparse
import email.parser
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

COPYLEFT = re.compile(r"(?<![A-Za-z])(A|L)?GPL|(?<![A-Za-z])(MPL|EPL|CDDL|EUPL|OSL)(?![A-Za-z])")
COPYLEFT_NAME = re.compile(r"GNU [A-Za-z ]*General Public|Mozilla Public|Eclipse Public|European Union Public|Common Development and Dist")
GCC_RUNTIME = re.compile(r"^lib(gcc_s|stdc\+\+|gomp|atomic|quadmath|gfortran|ssp)-")
GCC_COMMENT = re.compile(rb"GCC: \([^)]*\) (\d+\.\d+\.\d+)")
MAX_ASSET = 2 * 1024 ** 3
APORTS_RAW = [
    "https://raw.githubusercontent.com/alpinelinux/aports/{commit}/{repo}/{origin}/{name}",
    "https://git.alpinelinux.org/aports/plain/{repo}/{origin}/{name}?id={commit}",
]
DISTFILES = "https://distfiles.alpinelinux.org/distfiles/{branch}/{name}"
PYTHON_SRC = "https://www.python.org/ftp/python/{short}/Python-{version}.tar.xz"
PYPI = "https://pypi.org/pypi/{name}/{version}/json"
CRATE = "https://static.crates.io/crates/{name}/{name}-{version}.crate"
GCC_SUMS = "https://gcc.gnu.org/pub/gcc/releases/gcc-{version}/sha512.sum"
GCC_SRC = ["https://gcc.gnu.org/pub/gcc/releases/gcc-{version}/gcc-{version}.tar.xz",
           "https://ftp.gnu.org/gnu/gcc/gcc-{version}/gcc-{version}.tar.xz"]
REPOS = ("main", "community")
ARCH = {"linux/amd64": "x86_64", "linux/arm64": "aarch64"}
UA = "tockmox-ui-sources/1"
TIMEOUT = 120


def die(msg):
    print("ui-image-sources: %s" % msg, file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------- the image's package database

def parse_installed(text):
    """lib/apk/db/installed: one record per package, blank-line separated, `X:value` lines."""
    recs = []
    for block in text.split("\n\n"):
        d = {}
        for ln in block.splitlines():
            if len(ln) > 2 and ln[1] == ":" and ln[0] not in d:
                d[ln[0]] = ln[2:]
        if "P" in d and not d["P"].startswith("."):   # .python-rundeps and other virtual packages own no files
            recs.append(d)
    return recs


def is_copyleft(lic):
    return bool(COPYLEFT.search(lic or "") or COPYLEFT_NAME.search(lic or ""))


def other_sources(name, data):
    """What one file in a layer says about a copyleft part that is not an Alpine package: (kind, name, version, licenses, sha256)."""
    base = os.path.basename(name)
    if name.endswith(".dist-info/METADATA"):
        m = email.parser.Parser().parsestr(data.decode(errors="replace"), headersonly=True)
        lic = [x for f in ("License-Expression", "License", "Classifier") for x in m.get_all(f, [])
               if f != "Classifier" or x.startswith("License")]
        if any(is_copyleft(x) for x in lic):
            yield "pypi", m["Name"], m["Version"], [x for x in lic if is_copyleft(x)], None
    elif "/sboms/" in name and name.endswith(".json"):
        for c in json.loads(data).get("components") or []:
            lic = [e.get("expression") or (e.get("license") or {}).get("id") or (e.get("license") or {}).get("name") or ""
                   for e in c.get("licenses") or []]
            if not any(is_copyleft(x) for x in lic):
                continue
            sha = [h["content"] for h in c.get("hashes") or [] if h["alg"] == "SHA-256"]
            if not (c.get("purl") or "").startswith("pkg:cargo/") or not sha:
                die("%s lists %s %s under %s, and there is no rule for its source" % (name, c["name"], c.get("version"), lic))
            yield "crate", c["name"], c["version"], lic, sha[0]
    elif os.path.dirname(name).endswith(".libs") and ".so" in base:
        found = GCC_COMMENT.findall(data)
        if not GCC_RUNTIME.match(base) or not found:
            die("%s is a library bundled in a wheel, and there is no rule for its source" % name)
        for v in sorted(set(found)):
            yield "gcc", "gcc", v.decode(), ["GPL-3.0-or-later WITH GCC-exception-3.1"], None


def branch_of(release):
    m = re.match(r"^(\d+)\.(\d+)\.", release.strip() + ".")
    if not m:
        die("cannot read an Alpine release from %r" % release)
    return "v%s.%s" % (m.group(1), m.group(2))


INDEX_TYPES = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")
DB_PATHS = ("lib/apk/db/installed", "usr/lib/apk/db/installed")


def read_archive(path):
    """An OCI archive: (digest, [(platform, database text, is the last one)], alpine release, the other sources)."""
    dbs, releases, others = [], [], {}
    with tarfile.open(path) as t:
        def blob(desc):
            algo, _, hexd = desc["digest"].partition(":")
            try:
                data = t.extractfile("blobs/%s/%s" % (algo, hexd)).read()
            except KeyError:
                die("the archive has no blob %s" % desc["digest"])
            if algo != "sha256" or hashlib.sha256(data).hexdigest() != hexd:
                die("blob %s does not match its digest" % desc["digest"])
            return data

        top = json.load(t.extractfile("index.json"))["manifests"]
        if len(top) != 1:
            die("the archive holds %d images, want 1" % len(top))
        digest = top[0]["digest"]
        root = json.loads(blob(top[0]))
        if top[0].get("mediaType") in INDEX_TYPES:
            images = root["manifests"]
        else:
            images = [top[0]]
        for desc in images:
            m = json.loads(blob(desc))
            cfg = json.loads(blob(m["config"]))
            platform = "%s/%s" % (cfg.get("os"), cfg.get("architecture"))
            if platform not in ARCH:
                die("platform not supported: %s" % platform)
            if platform in [p for p, _, _ in dbs]:
                die("the archive holds %s twice" % platform)
            found, rel = [], None

            def other(kind, name, version, lic, sha256, where):
                e = others.setdefault((kind, name, version), {"kind": kind, "name": name, "version": version,
                                                              "licenses": lic, "sha256": sha256, "found_in": set()})
                if e["sha256"] != sha256:
                    die("%s %s has two different checksums in the image" % (name, version))
                e["found_in"].add("%s %s" % (platform, where))

            env = dict(x.split("=", 1) for x in (cfg.get("config") or {}).get("Env") or [])
            if not env.get("PYTHON_VERSION") or not re.fullmatch(r"[0-9a-f]{64}", env.get("PYTHON_SHA256", "")):
                die("%s does not say which Python source it was built from" % platform)
            other("cpython", "cpython", env["PYTHON_VERSION"], ["PSF-2.0"], env["PYTHON_SHA256"], "the interpreter")
            for layer in m["layers"]:
                data = blob(layer)
                if data[:2] == b"\x1f\x8b":
                    data = gzip.decompress(data)
                elif not layer["mediaType"].endswith(".tar"):
                    die("layer compression not supported: %s" % layer["mediaType"])
                with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as lt:
                    for ti in lt:
                        name = ti.name[2:] if ti.name.startswith("./") else ti.name
                        if name in DB_PATHS and ti.isfile():
                            found.append(lt.extractfile(ti).read().decode())
                        elif name == "etc/alpine-release" and ti.isfile():
                            rel = lt.extractfile(ti).read().decode().strip()
                            releases.append(rel)
                        elif ti.isfile() and ("site-packages/" in name):
                            if name.endswith(".dist-info/METADATA") or "/sboms/" in name or ".libs/" in name:
                                for o in other_sources(name, lt.extractfile(ti).read()):
                                    other(*o, where=name)
            if not found or rel is None:
                die("%s has no Alpine package database" % platform)
            dbs += [(platform, text, i == len(found) - 1) for i, text in enumerate(found)]
    if not dbs:
        die("the archive holds no image")
    if len({branch_of(r) for r in releases}) != 1:
        die("the layers come from different Alpine branches: %s" % ", ".join(sorted(set(releases))))
    rows = [dict(e, found_in=sorted(e["found_in"])) for _, e in sorted(others.items())]
    return digest, dbs, releases[-1], rows


def build_manifest(image, digest, version, dbs, alpine_release, others=()):
    origins = {}
    for platform, text, final in dbs:
        for r in parse_installed(text):
            o = r.get("o") or r["P"]
            key = (o, r["V"])
            e = origins.setdefault(key, {"origin": o, "version": r["V"], "licenses": set(),
                                         "aports_commit": set(), "binary_packages": {}, "final": False})
            e["licenses"].add(r.get("L", ""))
            if r.get("c"):
                e["aports_commit"].add(r["c"])
            e["binary_packages"].setdefault(platform, set()).add(r["P"])
            e["final"] = e["final"] or final
    copyleft, other = [], []
    for (o, v), e in sorted(origins.items()):
        lic = sorted(x for x in e["licenses"] if x)
        commits = sorted(e["aports_commit"])
        row = {"origin": o, "version": v, "licenses": lic,
               "aports_commit": commits[0] if commits else None,
               "in_final_layer": e["final"],
               "binary_packages": {p: sorted(n) for p, n in sorted(e["binary_packages"].items())}}
        if any(is_copyleft(x) for x in lic):
            if not row["aports_commit"]:
                die("%s %s is copyleft and its record names no aports commit" % (o, v))
            if len(commits) > 1:
                die("%s %s is copyleft and names more than one aports commit: %s" % (o, v, commits))
            copyleft.append(row)
        else:
            other.append({"origin": o, "version": v, "licenses": lic})
    return {
        "schema": "tockmox-ui-sources/v1",
        "image": image, "digest": digest, "version": version,
        "alpine_release": alpine_release, "alpine_branch": branch_of(alpine_release),
        "platforms": sorted({p for p, _, _ in dbs}),
        "copyleft_test": COPYLEFT.pattern,
        "source_packages": copyleft,
        "not_copyleft": other,
        "other_source_packages": list(others),
        "not_covered": [
            "Python packages under licenses that are not copyleft (MIT, BSD, Apache and the like)",
            "changes a wheel's builder may have made to the GCC release its bundled runtime library names; the source here is that upstream release",
            "the Tockmox UI's own code, which is the tagged source of this repository",
        ],
    }


# ---------------------------------------------------------------- APKBUILD and its files

EVAL = r'''
set -e
cd "$1"
. ./APKBUILD >/dev/null
printf '%s\0' "$pkgname" "$pkgver" "$pkgrel" "$source" "$sha512sums" "$install" "$triggers"
'''


def eval_apkbuild(dirpath, carch):
    chost = "%s-alpine-linux-musl" % carch
    env = {"PATH": "/usr/bin:/bin", "HOME": dirpath, "LANG": "C", "CARCH": carch, "CBUILD": chost,
           "CHOST": chost, "CTARGET": chost, "CTARGET_ARCH": carch, "CBUILD_ARCH": carch,
           "srcdir": os.path.join(dirpath, "src"), "startdir": dirpath}
    r = subprocess.run(["bash", "-c", EVAL, "eval", dirpath], env=env, capture_output=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("APKBUILD did not evaluate for %s: %s" % (carch, r.stderr.decode(errors="replace")[-400:]))
    f = r.stdout.decode().split("\0")
    return {"pkgname": f[0], "pkgver": f[1], "pkgrel": f[2], "source": f[3],
            "sha512sums": f[4], "install": f[5], "triggers": f[6]}


def parse_sources(source):
    """abuild's rules: `name::url`, `url` (name is the last path part), or a local file of the aport."""
    out = []
    for s in source.split():
        if "::" in s:
            name, url = s.split("::", 1)
        elif "://" in s:
            name, url = s.rsplit("/", 1)[-1], s
        else:
            name, url = os.path.basename(s), None
        if url is not None and not re.match(r"^(https?|ftp)://", url):
            raise RuntimeError("source scheme not supported: %s" % s)
        out.append((name, url))
    return out


def parse_sums(text):
    sums = {}
    for ln in text.splitlines():
        p = ln.split()
        if len(p) == 2 and re.fullmatch(r"[0-9a-f]{128}", p[0]):
            sums[p[1]] = p[0]
    return sums


def local_extras(ev):
    names = [os.path.basename(x) for x in ev["install"].split()]
    names += [t.split("=", 1)[0] for t in ev["triggers"].split()]
    return names


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def fetch_checked(urls, want_sha512, label):
    errs = []
    for u in urls:
        for attempt in (1, 2):
            try:
                data = get(u)
            except Exception as e:  # noqa: BLE001 (report, then try the next place)
                errs.append("%s: %s" % (u, e))
                time.sleep(2 * attempt)
                continue
            if want_sha512 and hashlib.sha512(data).hexdigest() != want_sha512:
                errs.append("%s: sha512 does not match the APKBUILD" % u)
                break
            return data, u
    raise RuntimeError("%s: no good copy\n  %s" % (label, "\n  ".join(errs)))


def collect(pkg, branch, arches, work):
    """Fetch one source package into work/<origin>-<version>/; return its file rows."""
    origin, version, commit = pkg["origin"], pkg["version"], pkg["aports_commit"]
    top = "%s-%s" % (origin, version)
    aport = os.path.join(work, top, "aport")
    dist = os.path.join(work, top, "distfiles")
    os.makedirs(aport, exist_ok=True)
    os.makedirs(dist, exist_ok=True)
    apkbuild, repo = None, None
    for rp in REPOS:
        try:
            apkbuild, used = fetch_checked([t.format(commit=commit, repo=rp, origin=origin, name="APKBUILD") for t in APORTS_RAW],
                                        None, "%s APKBUILD" % top)
            repo = rp
            break
        except RuntimeError:
            continue
    if apkbuild is None:
        raise RuntimeError("%s: no APKBUILD in %s at aports %s" % (top, " or ".join(REPOS), commit))
    with open(os.path.join(aport, "APKBUILD"), "wb") as fh:
        fh.write(apkbuild)
    print("     %s APKBUILD from %s" % (top, used))
    files = {"aport/APKBUILD": "aports %s %s/%s" % (commit, repo, origin)}
    wanted = {}
    for carch in arches:
        ev = eval_apkbuild(aport, carch)
        if "%s-r%s" % (ev["pkgver"], ev["pkgrel"]) != version:
            raise RuntimeError("%s: the APKBUILD at %s is %s-r%s, not the image's %s"
                               % (top, commit, ev["pkgver"], ev["pkgrel"], version))
        sums = parse_sums(ev["sha512sums"])
        for name, url in parse_sources(ev["source"]):
            if name not in sums:
                raise RuntimeError("%s: %s has no sha512 in the APKBUILD" % (top, name))
            wanted[name] = (url, sums[name])
        for name in local_extras(ev):
            wanted.setdefault(name, (None, sums.get(name)))
    for name, (url, sha) in sorted(wanted.items()):
        if url is None:
            data, used = fetch_checked([t.format(commit=commit, repo=repo, origin=origin, name=name) for t in APORTS_RAW],
                                       sha, "%s %s" % (top, name))
            rel = "aport/" + name
            path = os.path.join(aport, name)
        else:
            data, used = fetch_checked([DISTFILES.format(branch=branch, name=name), url], sha, "%s %s" % (top, name))
            rel = "distfiles/" + name
            path = os.path.join(dist, name)
        with open(path, "wb") as fh:
            fh.write(data)
        files[rel] = "aports %s %s/%s" % (commit, repo, origin) if url is None else url
        print("     %s %s from %s" % (top, rel, used))
    rows = []
    for rel in sorted(files):
        with open(os.path.join(work, top, rel), "rb") as fh:
            data = fh.read()
        rows.append({"path": "%s/%s" % (top, rel), "size": len(data),
                     "sha256": hashlib.sha256(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest(),
                     "origin_of_file": files[rel]})
    pkg["aports_path"] = "%s/%s" % (repo, origin)
    return rows


def collect_other(o, work):
    """Fetch one source that is not an Alpine package into work/<name>-<version>/; return its file rows."""
    kind, name, version = o["kind"], o["name"], o["version"]
    top = "%s-%s" % (name, version)
    sha512 = None
    if kind == "cpython":
        urls = [PYTHON_SRC.format(version=version, short=re.match(r"[0-9.]+", version).group(0))]
        sha256, said = o["sha256"], "the image's PYTHON_SHA256"
    elif kind == "crate":
        urls = [CRATE.format(name=name, version=version)]
        sha256, said = o["sha256"], "the wheel's SBOM"
    elif kind == "pypi":
        meta, _ = fetch_checked([PYPI.format(name=name, version=version)], None, "%s on PyPI" % top)
        sd = [u for u in json.loads(meta)["urls"] if u["packagetype"] == "sdist"]
        if len(sd) != 1:
            raise RuntimeError("%s: PyPI has %d source archives for it, want 1" % (top, len(sd)))
        urls, sha256, said = [sd[0]["url"]], sd[0]["digests"]["sha256"], "PyPI"
    else:
        sums, _ = fetch_checked([GCC_SUMS.format(version=version)], None, "%s checksums" % top)
        sha512 = parse_sums(sums.decode()).get("gcc-%s.tar.xz" % version)
        if not sha512:
            raise RuntimeError("%s: the GCC project lists no sha512 for its source" % top)
        urls, sha256, said = [u.format(version=version) for u in GCC_SRC], None, "the GCC project's sha512.sum"
    data, used = fetch_checked(urls, sha512, top)
    if sha256 and hashlib.sha256(data).hexdigest() != sha256:
        raise RuntimeError("%s: sha256 does not match %s" % (top, said))
    rel = "%s/%s" % (top, urls[0].rsplit("/", 1)[-1])
    os.makedirs(os.path.join(work, top), exist_ok=True)
    with open(os.path.join(work, rel), "wb") as fh:
        fh.write(data)
    print("     %s from %s" % (rel, used))
    return [{"path": rel, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
             "sha512": hashlib.sha512(data).hexdigest(), "origin_of_file": urls[0], "checked_against": said}]


README = """Source for the copyleft packages in {image}@{digest}
(Tockmox UI {version}, Alpine {alpine_release}), and for its Python interpreter.

A package appears once per version: a layer keeps the version it was built
with even when a later layer upgraded it ("in_final_layer": false in
MANIFEST.json), and the image carries both.

Each directory of an Alpine package, <origin>-<version>-r<N>/, holds:
  aport/      the Alpine build recipe (APKBUILD, patches, install scripts) at
              the aports commit the image's package database names
  distfiles/  the upstream source files that APKBUILD names, each checked
              against the APKBUILD's sha512sums

The other directories hold one upstream source archive each: the Python
interpreter (cpython), and what the installed Python packages bring that is
copyleft: packages, Rust crates, and the GCC release behind a runtime library
a package bundles.

MANIFEST.json lists every package, its licenses, where in the image it is, and
the sha512 of every file here. "not_covered" says what is left out.

To rebuild one package, in an Alpine {alpine_branch} container with alpine-sdk:
  copy aport/ to a directory, copy distfiles/ into the abuild source cache
  (SRCDEST, /var/cache/distfiles by default), then run `abuild -r` there.
"""


def add_bytes(tar, name, data, mode=0o644, mtime=0):
    ti = tarfile.TarInfo(name)
    ti.size, ti.mode, ti.mtime = len(data), mode, mtime
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = "root"
    tar.addfile(ti, io.BytesIO(data))


def bundle(manifest, out, mtime):
    branch = manifest["alpine_branch"]
    arches = [ARCH.get(p, p.split("/")[-1]) for p in manifest["platforms"]]
    prefix = os.path.basename(out)
    if prefix.endswith(".tar"):
        prefix = prefix[:-4]
    work = tempfile.mkdtemp(prefix="ui-sources-")
    failures = []
    for pkg in manifest["source_packages"]:
        try:
            pkg["files"] = collect(pkg, branch, arches, work)
            print("ok   %-24s %-22s %3d file(s) %8.1f MiB" % (pkg["origin"], pkg["version"], len(pkg["files"]),
                                                             sum(f["size"] for f in pkg["files"]) / 1048576))
        except Exception as e:  # noqa: BLE001 (collect every failure, then refuse once)
            failures.append(str(e))
            print("FAIL %s %s: %s" % (pkg["origin"], pkg["version"], e), file=sys.stderr)
    for o in manifest["other_source_packages"]:
        try:
            o["files"] = collect_other(o, work)
            print("ok   %-24s %-22s %3d file(s) %8.1f MiB" % (o["name"], o["version"], 1, o["files"][0]["size"] / 1048576))
        except Exception as e:  # noqa: BLE001
            failures.append(str(e))
            print("FAIL %s %s: %s" % (o["name"], o["version"], e), file=sys.stderr)
    if failures:
        die("%d package(s) without a complete, checked source; nothing written" % len(failures))
    meta = json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n"
    readme = README.format(**manifest).encode()
    with tarfile.open(out, "w", format=tarfile.PAX_FORMAT) as tar:
        add_bytes(tar, prefix + "/README.txt", readme, mtime=mtime)
        add_bytes(tar, prefix + "/MANIFEST.json", meta, mtime=mtime)
        for pkg in manifest["source_packages"] + manifest["other_source_packages"]:
            for f in pkg["files"]:
                with open(os.path.join(work, f["path"]), "rb") as fh:
                    add_bytes(tar, prefix + "/" + f["path"], fh.read(), mtime=mtime)
    if os.path.getsize(out) >= MAX_ASSET:
        size = os.path.getsize(out)
        os.unlink(out)
        die("the tar is %d bytes, and a GitHub Release file must be under 2 GiB" % size)
    shutil.rmtree(work)
    return meta


# ---------------------------------------------------------------- selftest

FIXTURE = """C:Q1aaaa=
P:busybox
V:1.37.0-r35
A:x86_64
L:GPL-2.0-only
o:busybox
c:c3ef5d10e6ef6528852c51f0564963e2f8c1be19

P:musl
V:1.2.6-r3
A:x86_64
L:MIT
o:musl
c:8f79d39391aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

P:zstd-libs
V:1.6.0-r1
L:BSD-3-Clause OR GPL-2.0-or-later
o:zstd
c:3c6e2ee2b1aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

P:ca-certificates-bundle
V:20261020-r0
L:MPL-2.0 AND MIT
o:ca-certificates
c:e78f598716aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

P:.python-rundeps
V:20261105.192755
"""


def selftest():
    ok = 0

    def check(cond, what):
        nonlocal ok
        if not cond:
            print("selftest FAIL: %s" % what)
            sys.exit(1)
        ok += 1
        print("selftest ok: %s" % what)

    m = build_manifest("ghcr.io/example/tockmox-ui", "sha256:" + "0" * 64, "0.0.0",
                       [("linux/amd64", FIXTURE.replace("1.37.0-r35", "1.37.0-r31"), False),
                        ("linux/amd64", FIXTURE, True), ("linux/arm64", FIXTURE, True)], "3.24.4")
    bbs = [(p["version"], p["in_final_layer"]) for p in m["source_packages"] if p["origin"] == "busybox"]
    check(bbs == [("1.37.0-r31", False), ("1.37.0-r35", True)], "a version only a lower layer holds is listed beside the one that replaced it")
    got = sorted({p["origin"] for p in m["source_packages"]})
    check(got == ["busybox", "ca-certificates", "zstd"], "GPL, a GPL choice and MPL are in; MIT is out (%s)" % got)
    check([p["origin"] for p in m["not_copyleft"]] == ["musl"], "the non-copyleft origin is listed for audit")
    check(m["alpine_branch"] == "v3.24", "the branch is read from the release")
    bb = [p for p in m["source_packages"] if p["origin"] == "busybox"][-1]
    check(sorted(bb["binary_packages"]) == ["linux/amd64", "linux/arm64"], "both platforms are recorded")
    check(not is_copyleft("MIT AND BSD-2-Clause") and is_copyleft("LGPL-2.1-or-later") and not is_copyleft("SMPLE"),
          "the copyleft pattern does not match inside other words")
    srcs = parse_sources("https://x.org/a-1.tar.gz b.patch c-1.tar.gz::https://y.org/v1.tar.gz")
    check(srcs == [("a-1.tar.gz", "https://x.org/a-1.tar.gz"), ("b.patch", None), ("c-1.tar.gz", "https://y.org/v1.tar.gz")],
          "source entries are read as abuild reads them")
    try:
        parse_sources("git+https://x.org/r.git")
        check(False, "a git source is refused")
    except RuntimeError:
        check(True, "a git source is refused")
    d = tempfile.mkdtemp(prefix="ui-sources-selftest-")
    with open(os.path.join(d, "APKBUILD"), "w") as fh:
        fh.write('pkgname=t\npkgver=1.0\npkgrel=2\ncase "$CARCH" in aarch64) _x="arm.patch";; esac\n'
                 'source="https://x.org/t-$pkgver.tar.gz $_x"\ninstall="t.post-install"\n'
                 'sha512sums="%s  t-1.0.tar.gz\n%s  arm.patch\n"\n' % ("a" * 128, "b" * 128))
    ev = eval_apkbuild(d, "x86_64")
    check(ev["pkgver"] == "1.0" and ev["pkgrel"] == "2" and "arm.patch" not in ev["source"], "an APKBUILD evaluates per architecture (x86_64)")
    ev = eval_apkbuild(d, "aarch64")
    check("arm.patch" in ev["source"], "an APKBUILD evaluates per architecture (aarch64)")
    check(local_extras(ev) == ["t.post-install"], "install scripts are collected")
    check(parse_sums(ev["sha512sums"]) == {"t-1.0.tar.gz": "a" * 128, "arm.patch": "b" * 128}, "sha512sums are read")
    os.environ["SELFTEST_LEAK"] = "secret"
    with open(os.path.join(d, "APKBUILD"), "a") as fh:
        fh.write('pkgname="${SELFTEST_LEAK:-clean}"\n')
    check(eval_apkbuild(d, "x86_64")["pkgname"] == "clean", "the APKBUILD sees none of the caller's environment")
    data = b"hello"
    try:
        fetch_checked(["data:,hello"], hashlib.sha512(b"other").hexdigest(), "selftest")
        check(False, "a file whose sha512 does not match is refused")
    except RuntimeError:
        check(True, "a file whose sha512 does not match is refused")
    got, _ = fetch_checked(["data:,hello"], hashlib.sha512(data).hexdigest(), "selftest")
    check(got == data, "a file whose sha512 matches is taken")
    outs = []
    for _ in (1, 2):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w", format=tarfile.PAX_FORMAT) as tar:
            add_bytes(tar, "p/a", b"x", mtime=1)
        outs.append(hashlib.sha256(b.getvalue()).hexdigest())
    check(outs[0] == outs[1], "the tar is byte-for-byte reproducible")
    print("ui-image-sources selftest: %d checks ok" % ok)


# ---------------------------------------------------------------- main

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        selftest()
        return
    ap = argparse.ArgumentParser(prog="ui-image-sources.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("manifest")
    a.add_argument("--image", required=True, help="the image's name, without a tag")
    a.add_argument("--version", required=True)
    a.add_argument("--image-archive", required=True, help="the OCI archive docker buildx wrote")
    a.add_argument("-o", "--out", required=True)
    b = sub.add_parser("bundle")
    b.add_argument("--manifest", required=True)
    b.add_argument("--out", required=True, help="the tar to write, named <prefix>.tar")
    b.add_argument("--manifest-out", help="also write the completed MANIFEST.json here")
    b.add_argument("--mtime", type=int, default=int(os.environ.get("SOURCE_DATE_EPOCH", "0")))
    args = ap.parse_args()
    if args.cmd == "manifest":
        digest, dbs, rel, others = read_archive(args.image_archive)
        m = build_manifest(args.image, digest, args.version, dbs, rel, others)
        with open(args.out, "w") as fh:
            json.dump(m, fh, indent=2, sort_keys=True)
            fh.write("\n")
        print("%s@%s: %d copyleft source package(s), %d other(s), Alpine %s"
              % (args.image, digest, len(m["source_packages"]), len(m["not_copyleft"]), rel))
        for p in m["source_packages"]:
            print("  %-24s %-22s %s%s" % (p["origin"], p["version"], "; ".join(p["licenses"]),
                                         "" if p["in_final_layer"] else "  (lower layer only)"))
        print("%d more, not from Alpine" % len(others))
        for o in others:
            print("  %-24s %-22s %s" % (o["name"], o["version"], "; ".join(o["licenses"])))
    else:
        with open(args.manifest) as fh:
            m = json.load(fh)
        meta = bundle(m, args.out, args.mtime)
        if args.manifest_out:
            with open(args.manifest_out, "wb") as fh:
                fh.write(meta)
        print("wrote %s (%.1f MiB)" % (args.out, os.path.getsize(args.out) / 1048576))


if __name__ == "__main__":
    main()
