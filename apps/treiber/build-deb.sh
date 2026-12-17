#!/bin/bash
# Builds the Debian package earthos-treiber from treiber.py. Does not need root.
# Usage:  ./build-deb.sh [output folder]     (default: current folder)
#         EARTHOS_VERSION_SUFFIX=+42 ./build-deb.sh ...   appends a build number to the version
set -euo pipefail
umask 022   # new folders get the permissions 755, which dpkg-deb requires

SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"
OUTPUT_DIR="${1:-.}"
CONTROL="$SOURCE_DIR/debian-package/control"   # name, version and dependencies

# The package is put together in a temporary folder that is deleted at the end.
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
chmod 755 "$STAGE"

# The folders look exactly like they will on the finished system:
# $STAGE/usr/bin/earthos-treiber becomes /usr/bin/earthos-treiber.
# 644 = readable for everyone, 755 = also executable.
install -D -m 644 "$CONTROL" "$STAGE/DEBIAN/control"
install -D -m 755 "$SOURCE_DIR/treiber.py" "$STAGE/usr/bin/earthos-treiber"

# live-build expects file names like name_version_architecture.deb.
VERSION="$(sed -n 's/^Version: //p' "$CONTROL")"

# The package repository workflow adds a build number (e.g. "+42"), so that every
# published package is newer than the one before and apt offers it as an update.
if [ -n "${EARTHOS_VERSION_SUFFIX:-}" ]; then
  VERSION="${VERSION}${EARTHOS_VERSION_SUFFIX}"
  sed -i "s/^Version: .*/Version: ${VERSION}/" "$STAGE/DEBIAN/control"
fi
mkdir -p "$OUTPUT_DIR"
# --root-owner-group: the files belong to root, not to the user who builds the package.
dpkg-deb --root-owner-group --build "$STAGE" "$OUTPUT_DIR/earthos-treiber_${VERSION}_all.deb"
