#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
ARCH="${ARCH:-$(uname -m)}"
BUILDER_IMAGE="${APPIMAGE_BUILDER_IMAGE:-appimagecrafters/appimage-builder:1.1.0}"
APPIMAGE_NAME="AppImage-Manager-${ARCH}.AppImage"

if [[ "$ARCH" != "x86_64" ]]; then
  echo "Сборка AppImage сейчас поддерживает только x86_64 (получено: $ARCH)." >&2
  exit 1
fi

APPIMAGE_VERSION="$(sed -nE 's/^version = "([^"]+)".*/\1/p' "$ROOT/pyproject.toml" | head -n1)"
if [[ -z "$APPIMAGE_VERSION" ]]; then
  echo "Не удалось определить версию из pyproject.toml." >&2
  exit 1
fi

if [[ -n "${CONTAINER_ENGINE:-}" ]]; then
  ENGINE="$CONTAINER_ENGINE"
  if ! command -v "$ENGINE" >/dev/null 2>&1; then
    echo "Указанный контейнерный движок не найден: $ENGINE" >&2
    exit 1
  fi
elif command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  ENGINE="docker"
elif command -v podman >/dev/null 2>&1 && podman info >/dev/null 2>&1; then
  ENGINE="podman"
else
  cat >&2 <<'EOF'
Для сборки AppImage нужен работающий Docker Engine или Podman.
Сборщик запускается в контейнере; устанавливать appimage-builder и FUSE
на хостовую систему не требуется.
EOF
  exit 1
fi

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/appimage-manager-build.XXXXXX")"
CONTAINER_ID=""

cleanup() {
  if [[ -n "$CONTAINER_ID" ]]; then
    "$ENGINE" rm -f "$CONTAINER_ID" >/dev/null 2>&1 || true
  fi
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

echo "Контейнерный движок: $ENGINE"
echo "Образ сборщика: $BUILDER_IMAGE"
echo "Версия приложения: $APPIMAGE_VERSION"
echo "Архитектура: $ARCH"

"$ENGINE" pull "$BUILDER_IMAGE"

CONTAINER_ID="$(
  "$ENGINE" create \
    --env "ARCH=$ARCH" \
    --env "APPIMAGE_VERSION=$APPIMAGE_VERSION" \
    --volume "$ROOT:/src:ro" \
    --entrypoint /bin/sh \
    "$BUILDER_IMAGE" \
    -ec 'mkdir -p /build && cd /build && appimage-builder --recipe /src/packaging/appimage/AppImageBuilder.yml --skip-tests'
)"

"$ENGINE" start --attach "$CONTAINER_ID"

"$ENGINE" cp "$CONTAINER_ID:/build/$APPIMAGE_NAME" "$TMP_DIR/$APPIMAGE_NAME"
"$ENGINE" rm "$CONTAINER_ID" >/dev/null
CONTAINER_ID=""

mkdir -p "$ROOT/dist"
install -m 0755 "$TMP_DIR/$APPIMAGE_NAME" "$ROOT/dist/$APPIMAGE_NAME"

echo "Готово: $ROOT/dist/$APPIMAGE_NAME"
