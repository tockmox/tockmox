# SPDX-License-Identifier: Apache-2.0
# Tockmox UI. The project publishes this image for each release
# (.github/workflows/ui-image.yaml). To run your own build, build it and name it in
# the AI layer's tockmoxUi.image:
#
#   docker build -f tockmox-ui/Dockerfile -t <your-registry>/tockmox/tockmox-ui:<tag> .
#
# The context is the REPOSITORY ROOT, so the release notes the UI shows are the
# CHANGELOG.md of the tag you build, not a copy that can fall behind it.
#
# docs/administration/tockmox-ui.md has the build, the push and the upgrade.
# Alpine, not slim: python:3.12-slim scanned 44 unfixed High (Debian trixie base packages, none
# fixable), and a registry that blocks pulls at High (Harbor's prevent_vul, a common setting) refuses the image.
# The UI's packages ship musllinux wheels, except PyYAML, which has no cp315 wheel yet and installs from its
# sdist. /etc/ssl/certs/ca-certificates.crt, which the chart's trust-bundle initContainer reads, is present.
# The base is pinned by digest (the multi-arch index) as well as by tag; Renovate moves both together.
FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY tockmox-ui/requirements.txt .
# Install the requirements, then remove pip and the bundled pip wheel: the app installs nothing at run time,
# and pip VENDORS its own urllib3, msgpack and setuptools (pip/_vendor/vendor.txt). On python:3.14-alpine
# (pip 26.2.1) those scanned 4 High (urllib3 2.7.0 twice, msgpack 1.1.2, setuptools 70.3.0; fixed upstream,
# not in pip's copies), and a registry that refuses High refused the image (the reference site's
# first rc1 build, 2026-10-11). `apk upgrade` takes the base's pending Alpine fixes (zlib, Medium, that day).
# requirements.txt is a lockfile compiled from requirements.in with a hash for every file, so pip installs
# exactly the versions it names and refuses any file whose hash it does not list; --no-deps because the
# lockfile already names every dependency.
# git: tockmox-actions (the same image) makes Site history's "Download a copy", a git bundle of the site's main,
# the way the off-site copy job does (app/forge.py, Forge.bundle). The console itself never runs it.
# age: the nightly backup of the chats runs in this image and encrypts its off-site copy with it
# (charts/tockmox-ai/files/chats-export/bundle.py). One static program, BSD-3-Clause; the console never runs it.
# Neither git nor age has a version of its own here: both come from the Alpine release that the base's digest fixes.
# Last, apk itself goes: nothing installs at run time, and the copy `apk upgrade` just fetched then never lands in a
# layer, so the release does not have to offer its source (Alpine's source mirror can be days behind a new apk-tools).
# The base image's own copy stays in the base's layer, and its source is offered. The package database,
# lib/apk/db/installed, stays too: image scanners and tools/ui-image-sources.py read the package list from it.
RUN apk upgrade --no-cache \
 && apk add --no-cache age git \
 && pip install --no-cache-dir --require-hashes --no-deps -r requirements.txt \
 && pip uninstall -y pip \
 && rm -rf /usr/local/lib/python3.*/ensurepip \
 && apk del --no-cache apk-tools
COPY tockmox-ui/app ./app
# The ai-node schemas sit beside app/ so app/ai_nodes.py finds them at ../ai-node/schema (the renderer's check and the enroll flow).
COPY ai-node/schema ./ai-node/schema
# The application recipes sit at ../apps, so app/apps_catalog.py lists them. The folder is copied whole, but
# Dockerfile.dockerignore lets through only each apps/<name>/recipe.yaml, so nothing else from apps/ lands in the image.
COPY apps ./apps
COPY CHANGELOG.md ./notes/CHANGELOG.md
# COPY keeps the files' modes from the build context, and a checkout on a synced or umask-077 filesystem is 0600:
# the image then starts and cannot read its own code as 65534 (lab, 2026-10-07). Readable by all, owned by root.
RUN chmod -R a+rX /srv
USER 65534:65534
EXPOSE 8080
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*"]
