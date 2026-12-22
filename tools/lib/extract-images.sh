# SPDX-License-Identifier: Apache-2.0
#
# ONE image extractor, sourced by tools/check-airgap.sh and tools/gen-images.sh.
#
# WHY THIS FILE EXISTS. Until 2026-09-16 the two tools carried the pipeline
# twice, and the copies had drifted:
#
#   check-airgap.sh   grep -oE '^[[:space:]]*image:[[:space:]]*.+'
#   gen-images.sh     grep -oE '^\s*image:\s*.+'
#
# **`\s` is a GNU extension.** BSD `grep -E`, which is the grep on macOS and
# therefore the grep on the workstation this repository is developed from, does
# not honour it. So the gate that CHECKS the mirror list and the generator that
# WRITES it were not reading the same manifests, and the difference was
# invisible on Linux CI. The requirement is "extracts identically in both",
# and two copies cannot be made identical by testing them ... only by being one
# copy.
#
# THE QUOTE RULE, which is the original defect. `toYaml`
# single-quotes a templated image inside a list and `tpl` runs afterwards, so
# the quotes reach the rendered manifest:
#
#   image: 'airgap-check.invalid/library/busybox'
#
# Stripping only `"` left the leading apostrophe on the value. check-airgap.sh
# then reported a correct tree as leaking a registry (the `^$SENTINEL` test
# fails on `'airgap...`), and gen-images.sh wrote `'airgap...` into images.txt
# ... a mirror-list entry no registry can pull, in the one file an air-gapped
# site cannot correct from the network.

# extract_images
#   Reads rendered Kubernetes manifests on stdin, writes one image reference per
#   line on stdout, sorted and deduplicated.
#
#   POSIX bracket expressions only: no `\s`, no `\d`, nothing that needs GNU.
#
#   TWO KEYS, `image:` and `imageName:`. A CloudNativePG Cluster names its
#   PostgreSQL image under `spec.imageName`, and every database the charts ship
#   is one. `(image|imageName):` is a POSIX ERE alternation, so BSD grep reads
#   it as GNU grep does.
#
#   `|| true` ON THE GREP, deliberately. grep exits 1 when nothing matches, and
#   under the `set -euo pipefail` both callers use that aborts the script at the
#   assignment, with no message. Both callers ALREADY assert non-empty straight
#   afterwards, and check-airgap.sh's version of that assertion ... "no images
#   rendered at all, which cannot be right" ... is a far better thing for an
#   operator to read than a silent exit. Emptiness is the caller's question to
#   ask, not this function's to die on.
extract_images() {
  { grep -oE '^[[:space:]]*(image|imageName):[[:space:]]*.+' || true; } \
    | awk '{print $2}' \
    | tr -d "\"'" \
    | sed '/^$/d' \
    | sort -u
}

# extract_named_images
#   Reads rendered manifests on stdin and writes every image reference they name ANYWHERE: an
#   `image:` key, a controller's argument, an env value or a ConfigMap entry. One per line, sorted
#   and deduplicated.
#
#   WHY A SECOND READER. An operator starts pods of its own and is told which image to use in an
#   argument, an env value or a ConfigMap, so no `image:` line names it and extract_images cannot see
#   it. A mirror built from the shorter list then fails at runtime: the Barman Cloud plugin's sidecar
#   kept every backed-up database pod in ImagePullBackOff on an air-gapped install, and the Argo
#   Workflows executor would have stopped every workflow the same way.
#
#   WHAT COUNTS. A whole token, with a `/` in it and a tag or a digest, where the tag is `latest` or
#   starts with a digit or `v` and a digit. A URL is not one token of that shape. Comment lines are
#   not read. A digest-only or tagged reference whose tag is a bare word is not seen here;
#   extract_images still reads it from an `image:` key.
extract_named_images() {
  awk '
    /^[[:space:]]*#/ { next }
    !/[:@]/ || !/\// { next }
    {
      s = $0
      gsub(/[^A-Za-z0-9._:\/@-]+/, " ", s)
      n = split(s, w, " ")
      for (i = 1; i <= n; i++) {
        t = w[i]
        sub(/[.:\/-]+$/, "", t)
        r = t; d = 0
        if (match(r, /@sha256:[0-9a-f]+$/)) { r = substr(r, 1, RSTART - 1); d = 1 }
        if (r !~ /^[a-z0-9][a-z0-9.-]*(:[0-9]+)?(\/[a-z0-9][a-z0-9._-]*)+(:[A-Za-z0-9_][A-Za-z0-9._-]*)?$/) continue
        last = r; sub(/^.*\//, "", last)
        if (index(last, ":") == 0) { if (d) print t; continue }
        tag = last; sub(/^[^:]*:/, "", tag)
        if (d || tag == "latest" || tag ~ /^v?[0-9]/) print t
      }
    }' | sort -u
}

# NAMED_NOT_PULLED: references a render names that no pod a Tockmox install starts will pull.
# One row a line: repository|reason. The reason is required, and tools/check-image-closure.sh fails on
# a row that matches nothing, so a stale row cannot hide the next miss.
NAMED_NOT_PULLED='
quay.io/thanos/thanos|the Prometheus operator default for a Prometheus or ThanosRuler that asks for Thanos, and no chart here renders one that does
'

# named_not_pulled REF
#   True when REF is of a repository NAMED_NOT_PULLED lists.
named_not_pulled() {
  local repo="${1%%@*}"
  repo="${repo%:*}"
  printf '%s\n' "$NAMED_NOT_PULLED" | awk -F'|' -v r="$repo" '$1 == r { f = 1 } END { exit !f }'
}

# extract_images_selftest
#   Proves the extractor on the three quoting forms below, plus the
#   shapes that have actually bitten. Needs no helm and no cluster, so it runs
#   wherever CI runs ... which matters, because the defect it guards was found
#   by a gate going red on a correct tree, not by a test.
extract_images_selftest() {
  local fails=0 got want
  _ei_case() { # name expected-output input
    local name="$1" want="$2" input="$3" got
    got=$(printf '%s\n' "$input" | extract_images)
    if [ "$got" = "$want" ]; then
      echo "  ok   $name"
    else
      echo "  FAIL $name"
      echo "        want: $(printf '%s' "$want" | tr '\n' '|')"
      echo "        got:  $(printf '%s' "$got"  | tr '\n' '|')"
      fails=$((fails + 1))
    fi
  }

  # The three forms, each yielding the SAME reference.
  _ei_case "bare"           "reg.example/busybox:1.37" \
                            "        image: reg.example/busybox:1.37"
  _ei_case "double-quoted"  "reg.example/busybox:1.37" \
                            '        image: "reg.example/busybox:1.37"'
  _ei_case "single-quoted"  "reg.example/busybox:1.37" \
                            "        image: 'reg.example/busybox:1.37'"

  # THE CASE ITSELF: a templated image inside a values list, which
  # toYaml single-quotes. The sentinel must survive at the START of the value,
  # because check-airgap.sh tests `^$SENTINEL`.
  got=$(printf "%s\n" "      - name: wait-for-ca
        image: 'airgap-check.invalid/library/busybox:1.37'" | extract_images)
  if [ "${got#airgap-check.invalid}" != "$got" ]; then
    echo "  ok   templated list image starts with the sentinel, not a quote"
  else
    echo "  FAIL templated list image: got '$got'"; fails=$((fails + 1))
  fi

  # A digest-pinned reference must survive intact ... check-airgap.sh strips the
  # digest itself, downstream of here.
  _ei_case "digest pin" "reg.example/x@sha256:abc123" \
                        "  image: reg.example/x@sha256:abc123"

  # Sorted and deduplicated, across mixed quoting. This is the case that catches
  # a "simplification" to `uniq` without `sort`.
  _ei_case "dedup across quoting forms" "$(printf 'a/one:1\nb/two:2')" \
           "  image: b/two:2
  image: 'a/one:1'
  image: \"b/two:2\""

  # Must NOT match: a key that merely ends in `image`, or an image reference in
  # a comment or an annotation value. `^[[:space:]]*image:` is anchored for this
  # reason and the anchor is easy to lose.
  _ei_case "imagePullPolicy is not an image" "" \
           "        imagePullPolicy: IfNotPresent"
  _ei_case "a nested key ending in Image is not an image" "" \
           "        sidecarImage: reg.example/nope:1"

  # A CloudNativePG Cluster names its PostgreSQL image under `imageName:`, not
  # `image:`. Until 2026-11-21 the extractor read `image:` only, so images.txt
  # and every closed set built from it lacked the image every CNPG database
  # runs, and an air-gapped install's databases could not start. The key is
  # matched whole: a longer key that merely starts with `imageName` is not one.
  _ei_case "a CNPG Cluster's imageName is an image" \
           "ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie" \
           '  imageName: "ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie"'
  _ei_case "imageNamePrefix is not an image" "" \
           "  imageNamePrefix: reg.example/nope"

  # extract_named_images: the shapes an operator is told its image in.
  _en_case() { # name expected-output input
    local name="$1" want="$2" got
    got=$(printf '%s\n' "$3" | extract_named_images)
    if [ "$got" = "$want" ]; then
      echo "  ok   $name"
    else
      echo "  FAIL $name"
      echo "        want: $(printf '%s' "$want" | tr '\n' '|')"
      echo "        got:  $(printf '%s' "$got"  | tr '\n' '|')"
      fails=$((fails + 1))
    fi
  }
  _en_case "named: a ConfigMap entry" "reg.example/op/sidecar:v0.1.2" \
           '  SIDECAR_IMAGE: "reg.example/op/sidecar:v0.1.2"'
  _en_case "named: a flag with its value" "reg.example/op/solver:v1.2.3" \
           "        - --solver-image=reg.example/op/solver:v1.2.3"
  _en_case "named: an argument of its own, quoted" "reg.example/op/exec:v4" \
           '          - "reg.example/op/exec:v4"'
  _en_case "named: a Docker Hub short name, latest, and an image: key" "$(printf 'org/app:latest\norg/b:1.0')" \
           "        - --a=org/app:latest
        image: 'org/b:1.0'"
  _en_case "named: a registry with a port, a tag and a digest" "reg.example:5000/a/b:1@sha256:0a1b" \
           "  value: reg.example:5000/a/b:1@sha256:0a1b"
  _en_case "named: a digest with no tag" "reg.example/a/b@sha256:0a1b" "  value: reg.example/a/b@sha256:0a1b"
  _en_case "named: a comment, a URL, a path, a host and port, and a time are not images" "" \
           '# reg.example/a/b:1.0
  url: "http://svc.ns.svc:8080/v1:2"
  path: /etc/a/b:1
  addr: db.example:9000
  at: 2026-01-01T00:00:00Z'
  if named_not_pulled "quay.io/thanos/thanos:v0.1" && ! named_not_pulled "quay.io/thanos/other:v0.1"; then
    echo "  ok   named_not_pulled matches the repository, whole, at any tag"
  else
    echo "  FAIL named_not_pulled"; fails=$((fails + 1))
  fi

  if [ "$fails" -eq 0 ]; then echo "extract_images: all checks passed"; return 0; fi
  echo "extract_images: $fails failure(s)" >&2; return 1
}

# Runnable directly: `bash tools/lib/extract-images.sh --selftest`. Sourcing it
# defines the functions and runs nothing, which is what the two tools want.
if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
  case "${1:-}" in
    --selftest) extract_images_selftest; exit $? ;;
    *) echo "usage: bash tools/lib/extract-images.sh --selftest" >&2; exit 2 ;;
  esac
fi
