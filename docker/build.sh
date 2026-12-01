#!/usr/bin/env bash
# Build one Docker image holding Frappe + ERPNext + HRMS + Marley Health + Shifa (version 16).
# Usage: ./docker/build.sh [tag]        (default tag: shifa:latest)
# While the repo is private, export GITHUB_TOKEN so the build can clone it.
set -euo pipefail
TAG="${1:-shifa:latest}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

cp "$HERE/apps.json" "$WORK/apps.json"
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  sed -i "s#https://github.com/BASHAR88-Aa#https://${GITHUB_TOKEN}@github.com/BASHAR88-Aa#" "$WORK/apps.json"
fi

git clone --depth 1 https://github.com/frappe/frappe_docker "$WORK/frappe_docker"
# apps.json goes in as a BuildKit secret, so a token in it never lands in an image layer.
DOCKER_BUILDKIT=1 docker build \
  --build-arg=FRAPPE_PATH=https://github.com/frappe/frappe \
  --build-arg=FRAPPE_BRANCH=version-16 \
  --secret=id=apps_json,src="$WORK/apps.json" \
  --tag="$TAG" \
  --file="$WORK/frappe_docker/images/layered/Containerfile" \
  "$WORK/frappe_docker"
