#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(sed -n 's/^version = "\([^"]*\)"/\1/p' "$ROOT/pyproject.toml" | head -n1)"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/appimage-manager-deb.XXXXXX")"
OUT="$ROOT/dist"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/DEBIAN" "$STAGE/usr/lib/python3/dist-packages" \
  "$STAGE/usr/bin" "$STAGE/usr/share/applications" "$STAGE/usr/share/icons/hicolor/scalable/apps" \
  "$STAGE/usr/share/metainfo" "$OUT"
cp -a "$ROOT/appimage_manager" "$STAGE/usr/lib/python3/dist-packages/"
find "$STAGE/usr/lib/python3/dist-packages/appimage_manager" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE/usr/lib/python3/dist-packages/appimage_manager" -type f -name '*.pyc' -delete
cp "$ROOT/packaging/deb/control" "$STAGE/DEBIAN/control"
sed -i "s/^Version: .*/Version: ${VERSION}/" "$STAGE/DEBIAN/control"
cp "$ROOT/data/org.mikosmart.AppImageManager.desktop" "$STAGE/usr/share/applications/"
cp "$ROOT/data/org.mikosmart.AppImageManager.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/"
cp "$ROOT/data/org.mikosmart.AppImageManager.metainfo.xml" "$STAGE/usr/share/metainfo/"
cat > "$STAGE/usr/bin/appimage-manager" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 -m appimage_manager "$@"
EOF
chmod 0755 "$STAGE/usr/bin/appimage-manager"
dpkg-deb --build --root-owner-group "$STAGE" "$OUT/appimage-manager_${VERSION}_all.deb"
echo "Built: $OUT/appimage-manager_${VERSION}_all.deb"
