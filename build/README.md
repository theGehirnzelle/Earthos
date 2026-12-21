# Building EarthOS (live-build)

Result: **EarthOS**, a lean bootable ISO with the **GNOME desktop**, German as the system language,
Firefox, an app store (Flathub) and a graphical installer (Calamares). You start it in a VM or
from a USB stick and can install it permanently from there. Updates still come from
Debian (`sudo apt update && sudo apt upgrade`).

## Step by step

1. **Build VM** with Debian 13, at least 4 GB RAM and 25 GB of free space. The script must run on **Debian**, not on Ubuntu.
2. Get or update the repo:
   ```bash
   git clone https://github.com/theGehirnzelle/Earthos.git   # the first time
   cd Earthos && git pull                                    # after that
   ```
3. Build:
   ```bash
   cd Earthos/build
   sudo ./build.sh
   ```
   Takes 20 to 60 minutes depending on your internet connection. The ISO is then located in
   `/root/distro-build/`, and the build number is printed just before the actual build starts.
4. Test: insert the ISO as a CD in VirtualBox (Linux, Debian 64-bit, 4 GB RAM, 128 MB video memory).
   Inside the system, `grep BUILD_ID /etc/os-release` shows which build is running.
5. Write to a USB stick (for a real device): `sudo dd if=FILE.iso of=/dev/sdX bs=4M status=progress`
   (**check sdX carefully**, the target will be completely overwritten).

## What is where (this is where you learn the most)

| File | Effect |
|---|---|
| `config/package-lists/desktop.list.chroot` | Which Debian packages go into the system. Add a line, rebuild, done. |
| `config/hooks/normal/*.hook.chroot` | Shell scripts that run **inside** the new system during the build (here: the name in `/etc/os-release`). |
| `config/includes.chroot/` | Files that are copied 1:1 into the system. `etc/skel/` = template for every new user. |
| `config/includes.chroot/usr/share/glib-2.0/schemas/90_earthos.gschema.override` | The look: default settings for GNOME (dark mode, accent color, wallpaper, window buttons, dock). Hook `0900-look` activates them. |
| `config/includes.chroot/usr/share/backgrounds/earthos/` | The wallpapers (`earthos-day.svg` for light mode, `earthos-night.svg` for dark mode). |
| `config/includes.chroot/usr/share/icons/hicolor/scalable/apps/earthos-logo.svg` | The logo, e.g. in Settings → System → About. |
| `splash.svg` | The image in the boot menu (640x480). Edit it with Inkscape or replace it with your own SVG. |
| `build.sh` | Calls `lb config` (basic settings) and `lb build`. |

After the first build, it is worth looking into `/root/distro-build/config/`: there you can see all
the settings that `lb config` generated.

## Ideas for the next rounds
- A custom settings app (Python + GTK4/libadwaita) as its own package
- A custom Plymouth theme (image shown during startup and shutdown)
- Build custom packages with `dpkg-deb` and put them in `config/packages.chroot/`
- A custom package repository (that's when it really becomes a “distro”)

## If something goes wrong
- The error is at the end of `/root/distro-build/build.log`.
- To start over completely: `sudo sh -c 'cd /root/distro-build && lb clean --purge'`, then run `build.sh` again.
