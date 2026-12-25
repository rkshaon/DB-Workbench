#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$ROOT_DIR/build"
PKG_ROOT="$BUILD_DIR/deb"
DIST_DIR="$ROOT_DIR/dist"
VERSION="0.1.0"
ARCH="amd64"
DEB_NAME="db-workbench_${VERSION}_${ARCH}.deb"

cd "$ROOT_DIR"

rm -rf "$BUILD_DIR" "$DIST_DIR"
mkdir -p "$BUILD_DIR" "$DIST_DIR"

uv sync --locked --group packaging
uv run --group packaging pyinstaller \
  packaging/db-workbench.spec \
  --distpath "$BUILD_DIR/pyinstaller/dist" \
  --workpath "$BUILD_DIR/pyinstaller/work"

APP_SRC="$BUILD_DIR/pyinstaller/dist/db-workbench"
APP_DST="$PKG_ROOT/opt/db-workbench"

install -d "$APP_DST"
cp -a "$APP_SRC/." "$APP_DST/"
cp -a "$ROOT_DIR/migrations" "$APP_DST/migrations"

install -d "$PKG_ROOT/usr/bin"
install -m 0755 packaging/db-workbench "$PKG_ROOT/usr/bin/db-workbench"

install -d "$PKG_ROOT/DEBIAN"
install -m 0644 packaging/debian/control "$PKG_ROOT/DEBIAN/control"
install -m 0755 packaging/debian/postinst "$PKG_ROOT/DEBIAN/postinst"
install -m 0755 packaging/debian/postrm "$PKG_ROOT/DEBIAN/postrm"

install -d "$PKG_ROOT/usr/share/applications"
install -m 0644 packaging/db-workbench.desktop "$PKG_ROOT/usr/share/applications/db-workbench.desktop"

install -d "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps"
install -m 0644 packaging/icons/db-workbench.svg "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/db-workbench.svg"

install -d "$PKG_ROOT/usr/share/doc/db-workbench"
install -m 0644 README.md "$PKG_ROOT/usr/share/doc/db-workbench/README.md"
install -m 0644 docs/maintenance-spec.md "$PKG_ROOT/usr/share/doc/db-workbench/maintenance-spec.md"
install -m 0644 docs/release-readiness.md "$PKG_ROOT/usr/share/doc/db-workbench/release-readiness.md"

dpkg-deb --build --root-owner-group "$PKG_ROOT" "$DIST_DIR/$DEB_NAME"
sha256sum "$DIST_DIR/$DEB_NAME" > "$DIST_DIR/${DEB_NAME}.sha256"

SOURCE_NAME="db-workbench_${VERSION}.tar.gz"
git archive --format=tar.gz --prefix="db-workbench-${VERSION}/" HEAD > "$DIST_DIR/$SOURCE_NAME"
sha256sum "$DIST_DIR/$SOURCE_NAME" > "$DIST_DIR/${SOURCE_NAME}.sha256"

echo "Built $DIST_DIR/$DEB_NAME"
dpkg-deb --info "$DIST_DIR/$DEB_NAME"
