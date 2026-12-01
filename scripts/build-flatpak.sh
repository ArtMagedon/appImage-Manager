#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="$ROOT/build/flatpak"
REPO="$ROOT/build/flatpak-repo"
OUT="$ROOT/dist"
mkdir -p "$OUT"
flatpak-builder --force-clean --user --repo="$REPO" "$BUILD" "$ROOT/packaging/flatpak/org.mikosmart.AppImageManager.yml"
flatpak build-bundle "$REPO" "$OUT/AppImageManager.flatpak" org.mikosmart.AppImageManager stable
printf 'Built: %s\n' "$OUT/AppImageManager.flatpak"
