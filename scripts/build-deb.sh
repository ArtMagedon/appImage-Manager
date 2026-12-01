#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
PROJECT_VERSION="$(sed -nE 's/^version = "([^"]+)".*/\1/p' "$ROOT/pyproject.toml" | head -n1)"
VERSION="${DEB_VERSION:-$PROJECT_VERSION}"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/appimage-manager-deb.XXXXXX")"
OUT="$ROOT/dist"

if [[ -z "$PROJECT_VERSION" || -z "$VERSION" ]]; then
  echo "Не удалось определить версию проекта или Debian-пакета." >&2
  exit 1
fi

# Debian versions must start with a digit. Keep the override safe for both
# the control field and the generated filename.
if [[ ! "$VERSION" =~ ^[0-9][A-Za-z0-9.+:~-]*$ ]]; then
  echo "Недопустимый формат версии Debian-пакета: $VERSION" >&2
  exit 1
fi

for required in \
  "$ROOT/appimage_manager" \
  "$ROOT/packaging/deb/control" \
  "$ROOT/data/org.mikosmart.AppImageManager.desktop" \
  "$ROOT/data/org.mikosmart.AppImageManager.svg" \
  "$ROOT/data/org.mikosmart.AppImageManager.metainfo.xml"; do
  if [[ ! -e "$required" ]]; then
    echo "Не найден обязательный файл сборки: $required" >&2
    exit 1
  fi
done

trap 'rm -rf "$STAGE"' EXIT

mkdir -p \
  "$STAGE/DEBIAN" \
  "$STAGE/usr/lib/python3/dist-packages" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/scalable/apps" \
  "$STAGE/usr/share/metainfo" \
  "$OUT"

cp -a "$ROOT/appimage_manager" "$STAGE/usr/lib/python3/dist-packages/"
find "$STAGE/usr/lib/python3/dist-packages/appimage_manager" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE/usr/lib/python3/dist-packages/appimage_manager" -type f -name '*.py[co]' -delete

sed "s/^Version: .*/Version: $VERSION/" \
  "$ROOT/packaging/deb/control" > "$STAGE/DEBIAN/control"

cat > "$STAGE/usr/bin/appimage-manager" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -m appimage_manager "$@"
EOF
chmod 0755 "$STAGE/usr/bin/appimage-manager"

install -m 0644 "$ROOT/data/org.mikosmart.AppImageManager.desktop" \
  "$STAGE/usr/share/applications/org.mikosmart.AppImageManager.desktop"
install -m 0644 "$ROOT/data/org.mikosmart.AppImageManager.svg" \
  "$STAGE/usr/share/icons/hicolor/scalable/apps/org.mikosmart.AppImageManager.svg"
install -m 0644 "$ROOT/data/org.mikosmart.AppImageManager.metainfo.xml" \
  "$STAGE/usr/share/metainfo/org.mikosmart.AppImageManager.metainfo.xml"

PACKAGE="$OUT/appimage-manager_${VERSION}_all.deb"
rm -f "$PACKAGE"
dpkg-deb --build --root-owner-group "$STAGE" "$PACKAGE"

echo "Built: $PACKAGE"
