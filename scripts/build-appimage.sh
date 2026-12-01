#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if ! command -v appimage-builder >/dev/null 2>&1; then
  echo "appimage-builder не найден. Установите его по инструкции в README.md." >&2
  exit 1
fi
appimage-builder --recipe packaging/appimage/AppImageBuilder.yml --skip-tests
mkdir -p "$ROOT/dist"
find "$ROOT" -maxdepth 1 -type f -name 'AppImage-Manager-*.AppImage' -exec mv -f {} "$ROOT/dist/" \;
echo "AppImage находится в dist/"
