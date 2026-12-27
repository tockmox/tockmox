#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
# shellcheck source=/dev/null  # read at run time from the app test
. "$APPTEST_LIB/app.sh"

case "${1:-}" in
  on)
    # A real app turns its own switch on here. Argo CD then makes these.
    k create -f - <<YAML
apiVersion: v1
kind: Namespace
metadata: { name: notes }
---
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata: { name: notes, namespace: argocd }
spec: { destination: { namespace: notes } }
---
apiVersion: v1
kind: Secret
metadata: { name: store-credentials, namespace: notes }
stringData: { id: not-a-real-id }
---
apiVersion: barmancloud.cnpg.io/v1
kind: ObjectStore
metadata: { name: notes-db-store, namespace: notes }
spec:
  configuration:
    destinationPath: s3://backups/notes-$APPTEST_RUN
    s3Credentials: { accessKeyId: { name: store-credentials, key: id } }
---
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata: { name: notes-db, namespace: notes }
spec:
  imageName: example.invalid/postgres:17
  storage: { size: 1Gi }
  bootstrap: { initdb: { database: notes, owner: notes } }
---
apiVersion: apps/v1
kind: Deployment
metadata: { name: notes, namespace: notes, labels: { app: notes } }
spec:
  replicas: 1
  template:
    metadata: { labels: { app: notes } }
    spec: { containers: [] }
YAML
    ;;
  off)
    k -n argocd delete applications.argoproj.io notes --ignore-not-found
    k delete namespace notes --ignore-not-found
    ;;
  *) exit 2 ;;
esac
