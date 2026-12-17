# EarthOS

A custom Linux distribution based on **Debian 13 “trixie”** with **GNOME**.
It ships lean but is ready for anything: an app store with Flathub and Snap,
32-bit support for games, codecs, and online accounts (Microsoft, Google, Nextcloud).

## Structure

| Folder | Contents |
|---|---|
| [`build/`](build/) | Everything needed to build the EarthOS ISO (`build.sh`, package list, hooks, boot image) |
| [`apps/treiber/`](apps/treiber/) | EarthOS driver tool (“Treiber” is German for “driver”): detects NVIDIA graphics cards and installs the matching driver |
| [`apt-repo/`](apt-repo/) | EarthOS package repository: delivers updates of EarthOS's own packages to installed systems |

## Building the ISO

On a **Debian 13 system** (e.g. a VM):

```bash
git clone https://github.com/theGehirnzelle/Earthos.git
cd Earthos/build
sudo ./build.sh
```

The finished ISO is then located in `/root/distro-build/`. For more details, see [`build/README.md`](build/README.md).

## Updates for EarthOS's own packages

Changes to `apps/` that land on `main` are published automatically to the EarthOS package
repository at https://thegehirnzelle.github.io/Earthos/, and installed systems get them with
`sudo apt update && sudo apt upgrade`. Setup and details: [`apt-repo/README.md`](apt-repo/README.md).

## Working with the repo

```bash
git pull                      # get the latest version (e.g. in the VM)
git add .                     # stage your changes
git commit -m "What I changed"
git push                      # upload
```
