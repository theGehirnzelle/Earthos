# EarthOS driver tool: your first own app

> **Status December 2026:** Done as a **command line tool** (`treiber.py`, installed as
> `earthos-treiber`). The EarthOS installer runs it with `--auto`, and the terminal shows a
> short hint (`--notice`) if a driver is still missing. A button to catch up later will go
> into the EarthOS settings app. The window steps (1, 3) and `window_template.py` are
> kept for that.
>
> ("Treiber" is German for "driver". The command name stays `earthos-treiber`.)

**Goal:** A small tool that detects an NVIDIA graphics card and installs the matching
driver. Something like "Additional Drivers" on Ubuntu.

**Tools:** Python 3, later GTK4 and libadwaita (the library modern GNOME apps are built
with). An app made with it automatically looks like part of GNOME.

---

## Step 0: Set up your workspace

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 pciutils git
```

The app **Workbench** from the app store (Flathub) is highly recommended. It lets you try
GTK interfaces live and shows every building block with examples.

References:
- libadwaita building blocks (widgets): https://gnome.pages.gitlab.gnome.org/libadwaita/doc/main/
- Python GTK4 reference: https://amolenaar.pages.gitlab.gnome.org/pygobject-docs/
- How GNOME apps should look: https://developer.gnome.org/hig/

## Step 1: An empty window

The skeleton is `window_template.py` next to this file. Start it with:

```bash
python3 window_template.py
```

**Task:** Read every line and find out what it does. Change the title and text, try another
icon (`icon_name`). Remember the three layers:
`Application` (the program) → `ApplicationWindow` (the window) → content (widgets).

## Step 2: Detect the graphics card

Linux shows every device as files under `/sys/bus/pci/devices/`. Among others, each device has:
- `class`: starts with `0x03` → graphics card
- `vendor`: `0x10de` = NVIDIA, `0x1002` = AMD, `0x8086` = Intel
- `driver`: a link to the driver that is currently running (e.g. `nouveau` or `nvidia`)

**Task:** Write a function that reads these files and returns a list (vendor, active driver).
Test it **without** a window in the terminal first.
Hint: `pathlib.Path`, `.read_text()`, `.resolve().name` for the driver link.
For comparison, `lspci -nnk | grep -A3 -E "VGA|3D"` shows the same.

**Important:** Without an NVIDIA card you need a **test mode**, e.g. an environment variable
`EARTHOS_TEST_NVIDIA=1` that pretends there is one.

## Step 3: Show the result

Show the result in a window:
- no NVIDIA card → "All good, no additional driver needed"
- NVIDIA with `nouveau` → a hint and an **"Install driver"** button
- NVIDIA with `nvidia` → "The NVIDIA driver is already active"

Hint: `Adw.StatusPage`, `Gtk.Button` with the CSS classes `suggested-action` and `pill`,
and `Adw.PreferencesGroup` with `Adw.ActionRow` for a nice device list.

## Step 4: Find the right driver (for every distro)

`nvidia-detect` only exists on Debian. So that the tool also works on Fedora and Arch, it
determines the **generation** of the card itself.

**4a: Look up the chip name.** Every distro has the file `pci.ids`, a list of all PCI
devices. Depending on the distro it lives in `/usr/share/hwdata/pci.ids` or
`/usr/share/misc/pci.ids`. Check both and use the one that exists. Layout:

```
10de  NVIDIA Corporation              <- vendor (no indentation)
	1f08  TU106 [GeForce RTX 2060]    <- device (one tab in front)
		...                           <- subdevices (two tabs, can be ignored)
```

The device ID is in `/sys/bus/pci/devices/<address>/device` (e.g. `0x1f08`, search without
`0x`). Only search inside the right vendor block: the same device ID can exist for several
vendors. The first two letters of the chip (`TU`) give away the generation.

**4b: Generation → driver type.** As of late 2026:

| Chip starts with | Generation | Examples | Driver type |
|---|---|---|---|
| `TU`, `GA`, `GH`, `AD`, `GB` | Turing to Blackwell | GTX 16, RTX 20/30/40/50 | **open** (current NVIDIA driver with open kernel modules) |
| `GM`, `GP`, `GV` | Maxwell, Pascal, Volta | GTX 750/900/10 | **proprietary 580** (last series that supports these cards) |
| `GK` and older | Kepler and older | GTX 600/700 | **none**, stay on `nouveau` (old drivers no longer run on new kernels) |

**4c: Detect the distro.** `/etc/os-release` contains `ID` (e.g. `debian`, `fedora`, `arch`)
and `ID_LIKE` (relatives, e.g. `ubuntu` has `ID_LIKE=debian`). EarthOS has `ID=debian`.

**4d: One "recipe" per distro.** Keep the differences as data, not as many `if`s. A new
distro is then just a new entry:

```python
RECIPES = {
    "debian": {
        "command": ["apt-get", "install", "-y"],
        "open": ["nvidia-open-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree", "linux-headers-amd64"],
        "proprietary": ["nvidia-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree", "linux-headers-amd64"],
    },
    "fedora": {"command": ["dnf", "install", "-y"], ...},
    "arch":   {"command": ["pacman", "-S", "--noconfirm"], ...},
}
```

Check the package names on each distro before relying on them (e.g. with `apt-cache show`,
`dnf info`, `pacman -Si`). A few special cases:
- **Debian/EarthOS:** needs the package sources `contrib`, `non-free` and `non-free-firmware`.
- **Fedora:** the drivers come from **RPM Fusion** (`akmod-nvidia`), which has to be set up first.
- **Arch:** the open driver is `nvidia-open`. The 580 series only exists in the AUR, which
  pacman cannot install directly. For Arch, better just print a hint.

## Step 5: Install

In the background (during installation or on first boot) the tool already runs as root.
There, `subprocess.run(recipe["command"] + packages)` is enough. Check the `returncode` to
see whether it worked.

Later in the settings app the code does **not** run as root. Then put `pkexec` in front,
which shows GNOME's normal password dialog. Because the installation takes minutes, use
`Gio.Subprocess` there so the app does not freeze.

## Step 6: Secure Boot and reboot

If Secure Boot is on (`mokutil --sb-state`), the driver has to be signed. Debian does that
automatically, but the computer does not trust the key yet. It has to be **enrolled once**
after the installation, with a one-time password you make up:

```bash
sudo mokutil --import /var/lib/dkms/mok.pub
```

Only then a blue screen ("MOK Management") appears on the next boot. Choose "Enroll MOK",
"Continue", "Yes" and enter the one-time password. Without this step the NVIDIA driver does
not load. **The tool should explain this beforehand.** At the end, a **"Restart now"**
button (`systemctl reboot`).

## Step 7: Build it into EarthOS

So that the tool is part of every EarthOS, it becomes a Debian package (`.deb`):

```
earthos-treiber/
├── DEBIAN/control                                    # name, version, dependencies
├── usr/bin/earthos-treiber                           # the program
└── usr/share/applications/de.earthos.Treiber.desktop # app menu entry (once it has a window)
```

`build-deb.sh` builds the package, and `build/build.sh` calls it and puts the `.deb` into
`config/packages.chroot/`, which live-build installs automatically.
