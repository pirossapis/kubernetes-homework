#!/usr/bin/env bash
# A teljes alkalmazás telepítése / frissítése Helmmel.
# Használat:  ./deploy.sh [további helm kapcsolók, pl. --set loadGenerator.config.requestInterval=2]
set -euo pipefail

RELEASE="${RELEASE:-webapp}"
NAMESPACE="${NAMESPACE:-gzbj1q}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHART="$ROOT/helm/webapp"

# 1. Helm telepítve van-e?
if ! command -v helm >/dev/null 2>&1; then
  echo "HIBA: a helm nincs telepítve vagy nincs a PATH-ban." >&2
  exit 1
fi

# Az Nginx HTML oldalának egyetlen forrása az nginx/index.html; a chart ezt másolatként használja.
if [ -f "$ROOT/nginx/index.html" ]; then
  cp "$ROOT/nginx/index.html" "$CHART/files/index.html"
fi

if [ -f "$ROOT/nginx.conf" ]; then
  cp "$ROOT/nginx.conf" "$CHART/files/nginx.conf.tpl"
fi

# 2-3. Telepítés, ha a release még nem létezik; frissítés, ha már igen.
if helm status "$RELEASE" --namespace "$NAMESPACE" >/dev/null 2>&1; then
  echo ">>> A(z) '$RELEASE' release már létezik a(z) '$NAMESPACE' namespace-ben: frissítés."
else
  echo ">>> A(z) '$RELEASE' release még nem létezik: telepítés."
fi

# 4. Namespace: a Helm --create-namespace kapcsolója hozza létre (ha még nincs meg)
helm upgrade --install "$RELEASE" "$CHART" \
  --namespace "$NAMESPACE" \
  --create-namespace \
  --wait --timeout 3m \
  "$@"

# 5. A release állapota
echo
helm status "$RELEASE" --namespace "$NAMESPACE"
