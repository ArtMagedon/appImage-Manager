#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
APP_ID="org.mikosmart.AppImageManager"
BRANCH="${FLATPAK_BRANCH:-stable}"
ARCH="${FLATPAK_ARCH:-x86_64}"
REMOTE="${FLATPAK_REMOTE:-flathub}"
RUNTIME_REPO_URL="https://dl.flathub.org/repo/flathub.flatpakrepo"
MANIFEST="$ROOT/packaging/flatpak/$APP_ID.yml"
BUILD="$ROOT/build/flatpak"
REPO="$ROOT/build/flatpak-repo"
OUT="$ROOT/dist"
BUNDLE_NAME="${FLATPAK_BUNDLE_NAME:-AppImageManager.flatpak}"

if ! command -v flatpak >/dev/null 2>&1 || ! command -v flatpak-builder >/dev/null 2>&1; then
  echo "Для сборки нужны flatpak и flatpak-builder." >&2
  exit 1
fi

if [[ ! -f "$MANIFEST" ]]; then
  echo "Не найден Flatpak-манифест: $MANIFEST" >&2
  exit 1
fi

if [[ ! "$BUNDLE_NAME" =~ ^[A-Za-z0-9._+-]+\.flatpak$ ]]; then
  echo "Недопустимое имя Flatpak bundle: $BUNDLE_NAME" >&2
  exit 1
fi

mkdir -p "$OUT" "$ROOT/build"
rm -rf "$BUILD" "$REPO"

# Add Flathub for the current user. This is safe to run repeatedly.
flatpak remote-add --user --if-not-exists "$REMOTE" "$RUNTIME_REPO_URL"

echo "Flatpak: $(flatpak --version)"
echo "Runtime/SDK: org.gnome.Platform//51 and org.gnome.Sdk//51"
echo "Architecture: $ARCH"
echo "Branch: $BRANCH"

# Resolve and install the manifest's GNOME runtime and SDK from Flathub,
# then build, export and install the app in the runner's user installation.
flatpak-builder \
  --force-clean \
  --default-branch="$BRANCH" \
  --user \
  --install-deps-from="$REMOTE" \
  --repo="$REPO" \
  --install \
  "$BUILD" \
  "$MANIFEST"

BUNDLE="$OUT/$BUNDLE_NAME"
rm -f "$BUNDLE"
flatpak build-bundle \
  --arch="$ARCH" \
  --runtime-repo="$RUNTIME_REPO_URL" \
  "$REPO" \
  "$BUNDLE" \
  "$APP_ID" \
  "$BRANCH"

test -s "$BUNDLE"
printf 'Built: %s\n' "$BUNDLE"
