#!/usr/bin/env bash
set -euo pipefail

# Build both architectures locally and package them as loadable tars + a ready-to-run compose
# folder, for handing to a teammate directly (USB stick / AirDrop / file transfer) with zero
# registry access needed -- docs/briefs/S9-lumen-ship.md deliverable 2 ("deploy/export.sh ...
# for a laptop with no registry access at the venue"), made first-class per Tayyab's later
# instruction: this is the primary way teammates get the image, not a fallback.
#
# Run from the REPO ROOT:
#   deploy/export.sh [out_dir]     # out_dir defaults to ~/Desktop/lumen-s9-share
#
# Produces <out_dir>/:
#   lumen-s9-amd64.tar(.gz)   -- Intel/Windows image set (PRIMARY -- both teammates' laptops)
#   lumen-s9-arm64.tar(.gz)   -- Apple Silicon image set (Tayyab's own Mac)
#   docker-compose.yml        -- deploy/release/docker-compose.yml (pull-or-load, no build needed)
#   .env.example, start.bat/.sh, stop.bat/.sh, README.txt -- deploy/release/*
#   TEAM_HANDOVER.md          -- copy of docs/TEAM_HANDOVER.md
#
# Both tars tag their images identically (ghcr.io/tayyab-tahir1/lumen-{api,web}:$LUMEN_IMAGE_TAG,
# default "latest", matching the release compose file's default) so the SAME compose file works
# regardless of which tar a teammate loads -- `docker load -i lumen-s9-<arch>.tar` just has to
# match their own CPU; nothing else changes.
#
# amd64 builds under QEMU emulation on this (Apple Silicon) Mac and is slower than arm64 -- expect
# several minutes per image the first time (subsequent runs reuse buildx's cache).

TAG="${LUMEN_IMAGE_TAG:-latest}"
REGISTRY="ghcr.io/tayyab-tahir1"
OUT_DIR="${1:-$HOME/Desktop/lumen-s9-share}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="$HOME/.docker/bin:$PATH"

mkdir -p "$OUT_DIR"

build_and_save() {
  local platform="$1" out_tar="$2"
  echo "=== building linux/${platform} (api) ==="
  docker buildx build --platform "linux/${platform}" \
    -f "$REPO_ROOT/deploy/Dockerfile.api" \
    -t "${REGISTRY}/lumen-api:${TAG}" --load "$REPO_ROOT"

  echo "=== building linux/${platform} (web) ==="
  docker buildx build --platform "linux/${platform}" \
    -f "$REPO_ROOT/deploy/Dockerfile.web" \
    --build-arg NEXT_PUBLIC_API_URL=http://localhost:8000 \
    --build-arg NEXT_PUBLIC_OFFLINE=1 \
    -t "${REGISTRY}/lumen-web:${TAG}" --load "$REPO_ROOT"

  echo "=== docker save -> ${out_tar} ==="
  docker save -o "$out_tar" "${REGISTRY}/lumen-api:${TAG}" "${REGISTRY}/lumen-web:${TAG}"

  local raw_size gz_size
  raw_size="$(stat -f%z "$out_tar" 2>/dev/null || stat -c%s "$out_tar")"
  gzip -k -f "$out_tar"
  gz_size="$(stat -f%z "${out_tar}.gz" 2>/dev/null || stat -c%s "${out_tar}.gz")"
  # Keep the .gz only if it actually saves > 30% -- `docker load -i foo.tar.gz` reads gzip
  # transparently, so there is no downside to shipping the smaller file when it wins.
  if [ "$gz_size" -lt "$(( raw_size * 70 / 100 ))" ]; then
    rm -f "$out_tar"
    mv "${out_tar}.gz" "$out_tar"
    echo "gzip saved $(( 100 - gz_size * 100 / raw_size ))% -- shipping ${out_tar} as gzip (docker load -i handles it directly, no rename needed)"
  else
    rm -f "${out_tar}.gz"
    echo "gzip saved <30% -- shipping ${out_tar} uncompressed"
  fi
}

build_and_save amd64 "$OUT_DIR/lumen-s9-amd64.tar"
build_and_save arm64 "$OUT_DIR/lumen-s9-arm64.tar"

echo "=== copying release folder ==="
cp "$REPO_ROOT/deploy/release/docker-compose.yml" "$OUT_DIR/docker-compose.yml"
cp "$REPO_ROOT/deploy/release/.env.example" "$OUT_DIR/.env.example"
cp "$REPO_ROOT/deploy/release/start.bat" "$OUT_DIR/start.bat"
cp "$REPO_ROOT/deploy/release/stop.bat" "$OUT_DIR/stop.bat"
cp "$REPO_ROOT/deploy/release/start.sh" "$OUT_DIR/start.sh"
cp "$REPO_ROOT/deploy/release/stop.sh" "$OUT_DIR/stop.sh"
chmod +x "$OUT_DIR/start.sh" "$OUT_DIR/stop.sh"
cp "$REPO_ROOT/docs/TEAM_HANDOVER.md" "$OUT_DIR/TEAM_HANDOVER.md"
cp "$REPO_ROOT/deploy/release/README.txt" "$OUT_DIR/README.txt"

echo
echo "=== ${OUT_DIR} ==="
ls -lh "$OUT_DIR"
