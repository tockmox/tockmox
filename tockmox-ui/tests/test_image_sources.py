# SPDX-License-Identifier: Apache-2.0
"""tools/ui-image-sources.py: the source the release offers for the copyleft packages in the published UI image.

The tool's own --selftest covers its parsers. These run its two commands on a small OCI archive built here, with
the network replaced by a table, and hold:

  every layer       a package version only a lower layer holds is in the manifest, marked as such
  both platforms    each platform's binary packages are recorded, under the archive's own digest
  complete          the tar carries the recipe, the patch and the upstream file, with their checksums
  refuses           a source that cannot be fetched or does not match, a damaged blob, a platform with no package
                    database, and layers from two Alpine branches: exit 1, and no tar

Run from the repo root: python3 -m pytest tockmox-ui/tests/test_image_sources.py
"""
import gzip
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, "tools", "ui-image-sources.py")
OLD, NEW = "a" * 40, "b" * 40
SRC, PATCH = b"upstream source", b"a patch"


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location("ui_image_sources", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def db(version, commit):
    return ("P:busybox\nV:%s\nL:GPL-2.0-only\no:busybox\nc:%s\n\nP:musl\nV:1.2-r0\nL:MIT\no:musl\nc:%s\n"
            % (version, commit, commit))


def layer(files):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t:
        for name, text in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(text)
            t.addfile(ti, io.BytesIO(text.encode()))
    return gzip.compress(b.getvalue(), mtime=0)


BASE = {"etc/alpine-release": "3.24.1\n", "lib/apk/db/installed": db("1.0-r0", OLD)}
UPGRADED = {"lib/apk/db/installed": db("1.0-r1", NEW)}


def archive(path, layers=(BASE, UPGRADED, {"srv/app.py": "x"}), damage=False):
    blobs = {}

    def put(data, media):
        d = hashlib.sha256(data).hexdigest()
        blobs[d] = data
        return {"mediaType": media, "digest": "sha256:" + d, "size": len(data)}

    oci = "application/vnd.oci.image."
    images = []
    for arch in ("amd64", "arm64"):
        cfg = put(json.dumps({"os": "linux", "architecture": arch}).encode(), oci + "config.v1+json")
        rows = [put(layer(f), oci + "layer.v1.tar+gzip") for f in layers]
        images.append(put(json.dumps({"config": cfg, "layers": rows}).encode(), oci + "manifest.v1+json"))
    index = put(json.dumps({"manifests": images}).encode(), oci + "index.v1+json")
    if damage:
        blobs[rows[0]["digest"].split(":")[1]] += b"x"
    with tarfile.open(path, "w") as t:
        for name, data in [("index.json", json.dumps({"manifests": [index]}).encode())] + [
                ("blobs/sha256/" + d, b) for d, b in blobs.items()]:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    return index["digest"]


def run(tool, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", [TOOL, *map(str, args)])
    tool.main()


def manifest(tool, monkeypatch, tmp_path, **kw):
    digest = archive(tmp_path / "image.tar", **kw)
    run(tool, monkeypatch, "manifest", "--image", "example.invalid/ui", "--version", "1.2.3",
        "--image-archive", tmp_path / "image.tar", "-o", tmp_path / "m.json")
    return digest, json.loads((tmp_path / "m.json").read_text())


def apkbuild(rel):
    sums = "%s  bb-1.0.tar.gz\n%s  fix.patch\n" % (hashlib.sha512(SRC).hexdigest(), hashlib.sha512(PATCH).hexdigest())
    return ('pkgname=busybox\npkgver=1.0\npkgrel=%d\nsource="https://up.invalid/bb-$pkgver.tar.gz fix.patch"\n'
            'sha512sums="%s"\n' % (rel, sums)).encode()


def network(tool, monkeypatch, upstream=SRC):
    """The aports files by commit, and the upstream file from the APKBUILD's own URL only."""
    def get(url):
        for commit, rel in ((OLD, 0), (NEW, 1)):
            if commit in url and "main/busybox/" in url:
                if "APKBUILD" in url:
                    return apkbuild(rel)
                if "fix.patch" in url:
                    return PATCH
        if url == "https://up.invalid/bb-1.0.tar.gz" and upstream is not None:
            return upstream
        raise OSError("404 " + url)
    monkeypatch.setattr(tool, "get", get)
    monkeypatch.setattr(tool.time, "sleep", lambda s: None)


def bundle(tool, monkeypatch, tmp_path):
    run(tool, monkeypatch, "bundle", "--manifest", tmp_path / "m.json", "--out", tmp_path / "ui-1.2.3-sources.tar",
        "--manifest-out", tmp_path / "done.json")


def test_every_layer_of_every_platform_is_read(tool, monkeypatch, tmp_path):
    digest, m = manifest(tool, monkeypatch, tmp_path)
    assert m["digest"] == digest
    assert m["platforms"] == ["linux/amd64", "linux/arm64"]
    assert [(p["origin"], p["version"], p["in_final_layer"]) for p in m["source_packages"]] == [
        ("busybox", "1.0-r0", False), ("busybox", "1.0-r1", True)]
    assert m["source_packages"][0]["binary_packages"] == {"linux/amd64": ["busybox"], "linux/arm64": ["busybox"]}
    assert [p["origin"] for p in m["not_copyleft"]] == ["musl"]


def test_the_tar_carries_every_source_file_with_its_checksum(tool, monkeypatch, tmp_path):
    manifest(tool, monkeypatch, tmp_path)
    network(tool, monkeypatch)
    bundle(tool, monkeypatch, tmp_path)
    done = json.loads((tmp_path / "done.json").read_text())
    with tarfile.open(tmp_path / "ui-1.2.3-sources.tar") as t:
        got = {n: t.extractfile(n).read() for n in t.getnames()}
    for rel in ("1.0-r0", "1.0-r1"):
        top = "ui-1.2.3-sources/busybox-%s/" % rel
        assert got[top + "distfiles/bb-1.0.tar.gz"] == SRC
        assert got[top + "aport/fix.patch"] == PATCH
        assert top + "aport/APKBUILD" in got
    rows = [f for p in done["source_packages"] for f in p["files"]]
    assert len(rows) == 6
    for f in rows:
        assert hashlib.sha256(got["ui-1.2.3-sources/" + f["path"]]).hexdigest() == f["sha256"]
    assert json.loads(got["ui-1.2.3-sources/MANIFEST.json"]) == done


@pytest.mark.parametrize("upstream", [None, b"not what the recipe names"], ids=["missing", "wrong bytes"])
def test_a_source_it_cannot_get_right_is_a_refusal_and_no_tar(tool, monkeypatch, tmp_path, capsys, upstream):
    manifest(tool, monkeypatch, tmp_path)
    network(tool, monkeypatch, upstream)
    with pytest.raises(SystemExit) as e:
        bundle(tool, monkeypatch, tmp_path)
    assert e.value.code == 1
    assert "2 package(s) without a complete, checked source" in capsys.readouterr().err
    assert not (tmp_path / "ui-1.2.3-sources.tar").exists()
    assert not (tmp_path / "done.json").exists()


@pytest.mark.parametrize("kw, why", [
    ({"damage": True}, "does not match its digest"),
    ({"layers": ({"srv/app.py": "x"},)}, "has no Alpine package database"),
    ({"layers": (BASE, {"etc/alpine-release": "3.25.0\n"})}, "different Alpine branches"),
])
def test_an_archive_it_cannot_trust_is_refused(tool, monkeypatch, tmp_path, capsys, kw, why):
    with pytest.raises(SystemExit) as e:
        manifest(tool, monkeypatch, tmp_path, **kw)
    assert e.value.code == 1
    assert why in capsys.readouterr().err


def test_its_own_selftest_passes():
    r = subprocess.run([sys.executable, "-I", TOOL, "--selftest"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
