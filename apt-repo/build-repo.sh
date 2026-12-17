#!/bin/bash
# Builds the EarthOS apt repository from .deb files. The result is a plain folder of
# files that GitHub Pages serves; apt on EarthOS downloads updates from there.
#
# Usage:  apt-repo/build-repo.sh <folder with .deb files> <output folder>
#         SIGN=1 apt-repo/build-repo.sh ...   also sign it (the gpg key must be imported)
#
# Layout of the output folder (this is what every Debian mirror looks like):
#   pool/main/*.deb                            the packages themselves
#   dists/trixie/main/binary-amd64/Packages    list of all packages with versions and checksums
#   dists/trixie/Release                       checksums of the lists
#   dists/trixie/InRelease, Release.gpg        signature: proves the lists come from us
#   earthos-archive-keyring.asc                public key, for setting the repository up by hand
set -euo pipefail

DEB_DIR="$(cd "$1" && pwd)"
SITE="$2"
SUITE="trixie"      # Debian 13, like EarthOS itself
COMPONENT="main"
ARCH="amd64"

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# The public key lives in the ISO config, because every EarthOS needs it to trust the repository.
KEYRING="$REPO_ROOT/build/config/includes.chroot/usr/share/keyrings/earthos-archive-keyring.asc"
SOURCES="$REPO_ROOT/build/config/includes.chroot/usr/share/earthos/earthos.sources"

if [ "${SIGN:-0}" = "1" ] && [ ! -f "$KEYRING" ]; then
  echo "ERROR: public key missing: $KEYRING (see apt-repo/README.md)"
  exit 1
fi
ls "$DEB_DIR"/*.deb >/dev/null 2>&1 || { echo "ERROR: no .deb files in $DEB_DIR"; exit 1; }

rm -rf "$SITE"
mkdir -p "$SITE/pool/$COMPONENT" "$SITE/dists/$SUITE/$COMPONENT/binary-$ARCH"
SITE="$(cd "$SITE" && pwd)"

# Copy the packages. "+" in file names is replaced, because some web servers read it as
# a space. The version inside the package stays unchanged.
for deb in "$DEB_DIR"/*.deb; do
  name="$(basename "$deb")"
  cp "$deb" "$SITE/pool/$COMPONENT/${name//+/-}"
done

cd "$SITE"

# Package list. apt-ftparchive reads every .deb and writes name, version, dependencies
# and checksum. The paths in it are relative to the folder apt downloads from.
LIST="dists/$SUITE/$COMPONENT/binary-$ARCH/Packages"
apt-ftparchive packages "pool/$COMPONENT" > "$LIST"
gzip -9 -k -n "$LIST"

# Release file: describes the repository and holds the checksums of the package lists.
apt-ftparchive \
  -o APT::FTPArchive::Release::Origin="EarthOS" \
  -o APT::FTPArchive::Release::Label="EarthOS" \
  -o APT::FTPArchive::Release::Suite="$SUITE" \
  -o APT::FTPArchive::Release::Codename="$SUITE" \
  -o APT::FTPArchive::Release::Architectures="$ARCH" \
  -o APT::FTPArchive::Release::Components="$COMPONENT" \
  -o APT::FTPArchive::Release::Description="EarthOS packages" \
  release "dists/$SUITE" > Release.tmp
mv Release.tmp "dists/$SUITE/Release"

if [ "${SIGN:-0}" = "1" ]; then
  # Sign only with the key that belongs to the public key in the repo. If the secret
  # key is a different one, apt on EarthOS would reject every update.
  FINGERPRINT="$(gpg --show-keys --with-colons "$KEYRING" | awk -F: '$1 == "fpr" {print $10; exit}')"
  if ! gpg --batch --list-secret-keys "$FINGERPRINT" >/dev/null 2>&1; then
    echo "ERROR: the signing key does not match $KEYRING (fingerprint $FINGERPRINT)"
    exit 1
  fi
  gpg --batch --yes --local-user "$FINGERPRINT" --clearsign \
      -o "dists/$SUITE/InRelease" "dists/$SUITE/Release"
  gpg --batch --yes --local-user "$FINGERPRINT" --armor --detach-sign \
      -o "dists/$SUITE/Release.gpg" "dists/$SUITE/Release"
  echo "Signed with key $FINGERPRINT"
else
  echo "Not signed (SIGN=1 is not set)"
fi

# Extras for setting the repository up by hand, and a small start page.
if [ -f "$KEYRING" ]; then
  cp "$KEYRING" earthos-archive-keyring.asc
else
  echo "WARNING: public key missing: $KEYRING (see apt-repo/README.md)"
fi
cp "$SOURCES" earthos.sources
touch .nojekyll
cat > index.html <<'HTML'
<!doctype html>
<meta charset="utf-8">
<title>EarthOS package repository</title>
<h1>EarthOS package repository</h1>
<p>This is the apt repository of <a href="https://github.com/theGehirnzelle/Earthos">EarthOS</a>.
EarthOS uses it automatically. To add it to another Debian 13 system:</p>
<pre>
sudo curl -fsSLo /usr/share/keyrings/earthos-archive-keyring.asc https://thegehirnzelle.github.io/Earthos/earthos-archive-keyring.asc
sudo curl -fsSLo /etc/apt/sources.list.d/earthos.sources https://thegehirnzelle.github.io/Earthos/earthos.sources
sudo apt update
</pre>
HTML

echo "Repository built in $SITE:"
sed -n 's/^Package: /  /p; s/^Version: /    version /p' "$LIST"
