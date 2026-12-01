#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
ARCH="${ARCH:-$(uname -m)}"
BUILDER_IMAGE="${APPIMAGE_BUILDER_IMAGE:-appimagecrafters/appimage-builder:1.1.0@sha256:e199b5fdce0fbf21e91532e0879f64abedbf946938b81f1a49cc92ac4c4b5dcb}"
APPIMAGE_NAME="AppImage-Manager-${ARCH}.AppImage"
APPRUN_VERSION="v2.0.0"

if [[ "$ARCH" != "x86_64" ]]; then
  echo "Сборка AppImage сейчас поддерживает только x86_64 (получено: $ARCH)." >&2
  exit 1
fi

PROJECT_VERSION="$(sed -nE 's/^version = "([^"]+)".*/\1/p' "$ROOT/pyproject.toml" | head -n1)"
APPIMAGE_VERSION="${APPIMAGE_VERSION:-$PROJECT_VERSION}"
if [[ -z "$APPIMAGE_VERSION" ]]; then
  echo "Не удалось определить версию из pyproject.toml и переменной APPIMAGE_VERSION." >&2
  exit 1
fi
if [[ ! "$APPIMAGE_VERSION" =~ ^[A-Za-z0-9._+-]+$ ]]; then
  echo "Недопустимый формат версии AppImage: $APPIMAGE_VERSION" >&2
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
echo "Версия AppRun: $APPRUN_VERSION"
echo "Архитектура: $ARCH"

"$ENGINE" pull "$BUILDER_IMAGE"

CONTAINER_ID="$(
  "$ENGINE" create \
    --env "ARCH=$ARCH" \
    --env "APPIMAGE_VERSION=$APPIMAGE_VERSION" \
    --env "APPIMAGE_RUNTIME_VERSION=$APPRUN_VERSION" \
    --volume "$ROOT:/src:ro" \
    --entrypoint /bin/sh \
    "$BUILDER_IMAGE" \
    -ec '
      set -eu
      BUILD_DIR="/build/appimage-build"

      # appimage-builder 1.1.0 uses mksquashfs from the builder container.
      apt-get update -qq
      apt-get install -y --no-install-recommends squashfs-tools

      fetch_asset() {
        url="$1"
        target="$2"
        mkdir -p "$(dirname "$target")"

        if [ -s "$target" ] && file "$target" | grep -q "ELF"; then
          echo "Используется кэш: $target"
          return 0
        fi

        echo "Загрузка runtime: $url"
        attempt=1
        while [ "$attempt" -le 5 ]; do
          tmp="$target.tmp"
          rm -f "$tmp"
          if wget -q --timeout=30 --tries=1 -O "$tmp" "$url" && \
             [ -s "$tmp" ] && file "$tmp" | grep -q "ELF"; then
            mv "$tmp" "$target"
            return 0
          fi

          rm -f "$tmp"
          if [ "$attempt" -eq 5 ]; then
            echo "Не удалось получить корректный ELF-файл: $url" >&2
            return 1
          fi

          delay=$((attempt * 3))
          echo "Попытка $attempt не удалась; повтор через $delay секунд." >&2
          sleep "$delay"
          attempt=$((attempt + 1))
        done
      }

      fetch_asset \
        "https://github.com/AppImageCrafters/AppRun/releases/download/$APPIMAGE_RUNTIME_VERSION/AppRun-Release-x86_64" \
        "$BUILD_DIR/AppRun/$APPIMAGE_RUNTIME_VERSION/AppRun-Release-x86_64"
      fetch_asset \
        "https://github.com/AppImageCrafters/AppRun/releases/download/$APPIMAGE_RUNTIME_VERSION/libapprun_hooks-Release-x86_64.so" \
        "$BUILD_DIR/AppRun/$APPIMAGE_RUNTIME_VERSION/libapprun_hooks-Release-x86_64.so"
      fetch_asset \
        "https://github.com/AppImage/AppImageKit/releases/download/continuous/runtime-x86_64" \
        "$BUILD_DIR/prime/runtime-x86_64"

      # appimage-builder 1.1.0 serializes the set of ELF interpreter paths as
      # a Python set literal. AppRun expects a colon-separated path list.
      python3 - <<'PY'
import importlib
from pathlib import Path

module = importlib.import_module("appimagebuilder.modules.setup.apprun_2.apprun2")
builder_file = Path(module.__file__)
source = builder_file.read_text(encoding="utf-8")
broken = "set(patcher.binary_interpreters_paths.values())"
fixed = "sorted(set(patcher.binary_interpreters_paths.values()))"

if broken in source:
    builder_file.write_text(source.replace(broken, fixed), encoding="utf-8")
elif fixed not in source:
    raise SystemExit("Не удалось применить исправление APPDIR_LIBC_LINKER_PATH к AppImage Builder.")
PY

      command -v mksquashfs >/dev/null
      cd /build
      appimage-builder --build-dir "$BUILD_DIR" --recipe /src/packaging/appimage/AppImageBuilder.yml --skip-tests
    '
)"

"$ENGINE" start --attach "$CONTAINER_ID"

"$ENGINE" cp "$CONTAINER_ID:/build/$APPIMAGE_NAME" "$TMP_DIR/$APPIMAGE_NAME"
"$ENGINE" rm "$CONTAINER_ID" >/dev/null
CONTAINER_ID=""

mkdir -p "$ROOT/dist"
install -m 0755 "$TMP_DIR/$APPIMAGE_NAME" "$ROOT/dist/$APPIMAGE_NAME"

echo "Готово: $ROOT/dist/$APPIMAGE_NAME"
