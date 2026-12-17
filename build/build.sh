#!/bin/bash
# Builds a live ISO of your Debian derivative.
# Usage (as root, on Debian 13 "trixie"):  sudo ./build.sh
#
# What goes into the system is defined in the config/ folder next to this script, the boot image in splash.svg.
set -euo pipefail

DISTRO_NAME="EarthOS"         # <- name of your distro
DEBIAN_VERSION="trixie"       # Debian 13 (current stable)
BUILD_DIR="${BUILD_DIR:-$HOME/distro-build}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TEMPLATE_DIR="$SCRIPT_DIR/config"
DRIVER_TOOL="$SCRIPT_DIR/../apps/treiber/build-deb.sh"   # builds the earthos-treiber package
SPLASH="$SCRIPT_DIR/splash.svg"   # image in the boot menu (640x480)

[ "$(id -u)" -eq 0 ] || { echo "Error: Please run this script with sudo."; exit 1; }

# Your customizations are next to this script: config/ (packages, hooks, files) and splash.svg
[ -d "$TEMPLATE_DIR" ] || { echo "Folder $TEMPLATE_DIR is missing. Please get it from the Git repo."; exit 1; }
[ -f "$SPLASH" ]  || { echo "File $SPLASH is missing. Please get it from the Git repo."; exit 1; }
[ -f "$DRIVER_TOOL" ] || { echo "File $DRIVER_TOOL is missing. Please get it from the Git repo."; exit 1; }

apt-get update
apt-get install -y live-build librsvg2-bin

mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"
lb clean --all >/dev/null 2>&1 || true   # remove old build parts, keep downloaded packages
rm -rf config

SLUG="$(echo "$DISTRO_NAME" | tr 'A-Z ' 'a-z-')"

lb config \
  --distribution "$DEBIAN_VERSION" \
  --archive-areas "main contrib non-free non-free-firmware" \
  --binary-images iso-hybrid \
  --debian-installer none \
  --image-name "$SLUG" \
  --iso-application "$DISTRO_NAME" \
  --iso-volume "$DISTRO_NAME" \
  --bootappend-live "boot=live components quiet splash locales=de_DE.UTF-8 keyboard-layouts=de timezone=Europe/Berlin hostname=$SLUG noeject"

# Boot menu: copy the live-build templates into the build so we can change them
if [ -d /usr/share/live/build/bootloaders ]; then
  mkdir -p config/bootloaders
  cp -a /usr/share/live/build/bootloaders/. config/bootloaders/
fi

# Put your customizations (package list, hooks, files) on top of the default configuration
cp -r "$TEMPLATE_DIR"/. config/
sed -i "s/@@DISTRO_NAME@@/$DISTRO_NAME/" config/hooks/normal/0500-branding.hook.chroot

# Build our own package. live-build installs every .deb from config/packages.chroot/ automatically.
bash "$DRIVER_TOOL" config/packages.chroot

# Write the build number (date and time of the build) to /etc/os-release.
# Show it in the finished system:  grep BUILD_ID /etc/os-release
BUILD_ID="$(date +%Y%m%d-%H%M)"
cat > config/hooks/normal/0510-build-id.hook.chroot <<HOOK
#!/bin/sh
set -e
if [ -L /etc/os-release ]; then
  cp --remove-destination /usr/lib/os-release /etc/os-release
fi
sed -i '/^BUILD_ID=/d' /etc/os-release
echo 'BUILD_ID="$BUILD_ID"' >> /etc/os-release
HOOK
chmod +x config/hooks/normal/0510-build-id.hook.chroot
echo "Build number: $BUILD_ID"

# Replace the Debian image in the boot menu with splash.svg
REPLACED=0
while read -r f; do
  rm -f "$f"
  case "$f" in
    *.png) rsvg-convert -w 640 -h 480 -o "$f" "$SPLASH" ;;
    *)     cp "$SPLASH" "$f" ;;
  esac
  REPLACED=$((REPLACED + 1))
done < <(find config/bootloaders \( -name 'splash.svg.in' -o -name 'splash.svg' -o -name 'splash.png' \))
echo "Boot image replaced: $REPLACED file(s)"

# Rename the menu entries: "Live system" -> "EarthOS Live"
grep -RlI 'Live system' config/bootloaders 2>/dev/null \
  | xargs -r sed -i "s/Live system/$DISTRO_NAME Live/g" || true

lb build 2>&1 | tee build.log

# The hooks in config/hooks/ print this word, so keep both in sync.
if grep -q "^WARNING" build.log; then
  echo
  grep "^WARNING" build.log
fi

echo
echo "Done: $(ls "$BUILD_DIR"/*.iso)"
