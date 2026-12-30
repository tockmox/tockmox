#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Signs a release tag, and only when tockmox-site-template already pins it.
#
#   tools/sign-release-tag.sh vX.Y.Z[-rcN]
#
# It runs tools/site-pin-at-tag.sh for the tag first. A template that pins
# another version, a template that cannot be read, and a name that is not a
# release tag all sign nothing. Push the tag yourself afterwards (RELEASING.md,
# "The tag").
#
# Environment:
#   SITE_TEMPLATE_URL   passed through to site-pin-at-tag.sh

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
TAG="${1:-}"

case "$TAG" in
  ""|-h|--help) echo "usage: tools/sign-release-tag.sh vX.Y.Z[-rcN]"; exit 1 ;;
esac

if ! "$HERE/site-pin-at-tag.sh" "$TAG"; then
  echo "sign-release-tag: $TAG is not signed. Re-pin the site template first."
  exit 1
fi

git tag -s "$TAG" -m "Tockmox ${TAG#v}"
echo "sign-release-tag: signed $TAG. Push it with: git push origin $TAG"
