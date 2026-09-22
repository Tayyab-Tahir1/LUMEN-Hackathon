#!/usr/bin/env bash
set -euo pipefail

# Build multi-arch (linux/amd64 + linux/arm64) and push to GitHub Container Registry
# (docs/briefs/S9-lumen-ship.md deliverable 2). Run from the REPO ROOT.
#
#   deploy/publish.sh [tag]        # tag defaults to "s9"; "latest" is always also pushed
#
# BEFORE running this: `docker login ghcr.io -u <your-gh-username> --password-stdin` with a GitHub
# Personal Access Token that has `write:packages` scope (classic PAT, or a fine-grained token with
# "Packages" write access to this account) -- THIS IS TAYYAB'S ACTION, not something this script
# does for you and not something any worker session should do unattended. The token is never
# stored by this script or by anything under deploy/; it lives only in your own shell/Docker
# credential store. If you are not already logged in, this script exits before building anything.
#
# `docker buildx build --push` builds both platforms straight to the registry in one step (no
# local `--load`, which cannot hold a multi-platform manifest list anyway) -- see deploy/RELEASE.md
# for the full release checklist this script is one step of.

TAG="${1:-s9}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$HOME/.docker/bin:$PATH"

REGISTRY="ghcr.io/tayyab-tahir1"
PLATFORMS="linux/amd64,linux/arm64"

if ! docker system info 2>/dev/null | grep -qi "username" && \
   ! grep -q "ghcr.io" "$HOME/.docker/config.json" 2>/dev/null; then
  echo "Not logged in to ghcr.io. Run this first, then re-run this script:" >&2
  echo "  docker login ghcr.io -u <your-gh-username>" >&2
  exit 1
fi

echo "=== Building + pushing ${REGISTRY}/lumen-api:${TAG} and :latest (${PLATFORMS}) ==="
docker buildx build \
  --platform "$PLATFORMS" \
  -f "$REPO_ROOT/deploy/Dockerfile.api" \
  -t "${REGISTRY}/lumen-api:${TAG}" \
  -t "${REGISTRY}/lumen-api:latest" \
  --push \
  "$REPO_ROOT"

echo "=== Building + pushing ${REGISTRY}/lumen-web:${TAG} and :latest (${PLATFORMS}) ==="
docker buildx build \
  --platform "$PLATFORMS" \
  -f "$REPO_ROOT/deploy/Dockerfile.web" \
  --build-arg NEXT_PUBLIC_API_URL=http://localhost:8000 \
  --build-arg NEXT_PUBLIC_OFFLINE=1 \
  -t "${REGISTRY}/lumen-web:${TAG}" \
  -t "${REGISTRY}/lumen-web:latest" \
  --push \
  "$REPO_ROOT"

echo "=== Done. Verify a teammate can pull: ==="
echo "  docker pull ${REGISTRY}/lumen-api:${TAG}"
echo "  docker pull ${REGISTRY}/lumen-web:${TAG}"
echo "See deploy/RELEASE.md for the rest of the release checklist (GitHub release, assets, verify)."
