#!/usr/bin/python3
"""EarthOS driver tool: detects NVIDIA graphics cards and installs the matching driver.

Usage:
    python3 treiber.py                         only show the result, changes nothing
    sudo python3 treiber.py --install          really install the driver
    sudo python3 treiber.py --auto             for the EarthOS installer: like --install, but
                                               only if Secure Boot is off, undone on failure
    python3 treiber.py --notice                one short hint if a driver is missing, else silent

On EarthOS it is installed as a command: use "earthos-treiber" instead of "python3 treiber.py".

Test mode (for computers without an NVIDIA card, never installs anything):
    EARTHOS_TEST_NVIDIA=1 python3 treiber.py       pretends an RTX 2060 is built in
    EARTHOS_TEST_NVIDIA=1b80 python3 treiber.py    another card by its device ID (GTX 1080)
"""

import os
import re
import subprocess
import sys
from pathlib import Path

PCI_DEVICES = Path("/sys/bus/pci/devices")
PCI_IDS = [Path("/usr/share/hwdata/pci.ids"), Path("/usr/share/misc/pci.ids")]
OS_RELEASE = Path("/etc/os-release")
EFI_FOLDER = Path("/sys/firmware/efi")  # only exists if the computer was started via UEFI
KERNEL_MODULES = Path("/lib/modules")
MOK_KEY = "/var/lib/dkms/mok.pub"       # Debian signs self-built drivers with this key

NVIDIA = "10de"
TEST_DEVICE = "1f08"  # GeForce RTX 2060

# First letters of the chip name -> driver type (ANLEITUNG.md, step 4b)
DRIVER_TYPES = {
    "open": ["TU", "GA", "GH", "AD", "GB"],                   # Turing to Blackwell
    "proprietary": ["GM", "GP", "GV"],                        # Maxwell, Pascal, Volta
    "none": ["GK", "GF", "GT", "G", "C", "NV", "MCP"],        # too old, stay on nouveau
}

# One recipe per distro. Either with commands and packages or with just a hint.
RECIPES = {
    "debian": {
        "prepare": ["apt-get", "update"],
        "command": ["apt-get", "install", "-y"],
        # linux-image and linux-headers together, so that the kernel and its headers match.
        # Otherwise the driver cannot be built for the kernel.
        "open": ["nvidia-open-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree", "linux-image-amd64",
                 "linux-headers-amd64"],
        "proprietary": ["nvidia-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree", "linux-image-amd64",
                        "linux-headers-amd64"],
        # Debian 13 ships driver 550. The RTX 50 series (Blackwell) needs at least 570.
        "too_new": ["GB"],
    },
    # Separate entry because Ubuntu has ID_LIKE=debian but uses different package names.
    "ubuntu": {"hint": "Please use 'sudo ubuntu-drivers install'."},
    "fedora": {"hint": "Please set up RPM Fusion and install 'akmod-nvidia' from there."},
    "arch": {"hint": "Please install the matching driver as described in the Arch Wiki (NVIDIA page)."},
}


class Driverscript():
    """Bundles all steps from detecting the card to installing the driver."""

    def __init__(self):
        """Reads the environment variable EARTHOS_TEST_NVIDIA, which turns on test mode.

        The variable is not set anywhere in this file. It is set in the terminal,
        in front of the command: EARTHOS_TEST_NVIDIA=1 python3 treiber.py
        Without it, self.test is an empty string and test mode is off.
        """
        self.test = os.environ.get("EARTHOS_TEST_NVIDIA", "").strip().lower()
        if self.test == "0":
            self.test = ""

    def find_graphicscard(self):
        """Finds all graphics cards and returns them as a list of dictionaries.

        Each card has: address, vendor, device (both IDs without "0x") and
        driver (None if no driver is active). In test mode a made-up NVIDIA
        card is added.
        """
        gpulist = []
        for device in sorted(PCI_DEVICES.iterdir()):
            # Class 0x03... means graphics card, skip everything else.
            if not self.read(device / "class").startswith("0x03"):
                continue
            driver = device / "driver"
            gpulist.append({
                "address": device.name,
                "vendor": self.read(device / "vendor").removeprefix("0x"),
                "device": self.read(device / "device").removeprefix("0x"),
                "driver": driver.resolve().name if driver.exists() else None,
            })
        if self.test:
            gpulist.append({
                "address": "TEST CARD",
                "vendor": NVIDIA,
                "device": TEST_DEVICE if self.test == "1" else self.test.removeprefix("0x"),
                "driver": "nouveau",
            })
        return gpulist

    def read(self, file):
        """Reads a file without the line break at the end ("0x10de\\n" -> "0x10de")."""
        return file.read_text().strip()

    def find_chip(self, gpu):
        """Looks up the name of the card in pci.ids, e.g. "TU106 [GeForce RTX 2060]".

        Structure of the file: vendors are not indented, their devices follow
        below with one tab. Returns None if nothing is found.
        """
        pci = next((path for path in PCI_IDS if path.exists()), None)
        if pci is None:
            return None
        correct_vendor = False
        with pci.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if line.startswith("#") or not line.strip():
                    continue
                if not line.startswith("\t"):
                    # New vendor: the device IDs are only valid inside its section.
                    correct_vendor = line.startswith(gpu["vendor"] + " ")
                elif correct_vendor and line.startswith("\t" + gpu["device"] + " "):
                    return line.strip().split(maxsplit=1)[1]
        return None

    def find_family(self, chip):
        """Returns the letters at the start of the chip name ("TU106 ..." -> "TU")."""
        match = re.match(r"([A-Z]+)\d", chip or "")
        return match.group(1) if match else None

    def find_nvidia_driver(self, family):
        """Determines the driver type: "open", "proprietary", "none" or None (unknown)."""
        for driver_type, families in DRIVER_TYPES.items():
            if family in families:
                return driver_type
        return None

    def find_distro(self):
        """Returns the name of the matching recipe, e.g. "debian", otherwise None.

        Checks ID in /etc/os-release first, then the related distros in ID_LIKE.
        """
        values = {}
        for line in OS_RELEASE.read_text().splitlines():
            name, separator, value = line.partition("=")
            if separator:
                values[name] = value.strip("\"'")
        for distro in [values.get("ID", ""), *values.get("ID_LIKE", "").split()]:
            if distro in RECIPES:
                return distro
        return None

    def install_nvidia_driver(self, recipe, packages):
        """Runs the commands from the recipe. Returns True if everything worked."""
        if os.geteuid() != 0:
            print("Error: Please run with sudo to install.")
            return False
        # Nobody can answer questions in the background, so tell apt not to ask any.
        environment = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        for command in [recipe["prepare"], recipe["command"] + packages]:
            print("Running:", " ".join(command))
            if subprocess.run(command, env=environment).returncode != 0:
                print("Error: The command failed.")
                return False
        if not self.driver_built():
            print("Error: The packages are installed, but the driver was not built.")
            return False
        print("Done. The driver is installed.")
        # Only skip the key step if Secure Boot is definitely off (None = unknown).
        if self.secureboot_status() is not False:
            print("Before restarting, register the key (you choose a one-time password):")
            print(f"  sudo mokutil --import {MOK_KEY}")
        print("Then restart the computer: sudo systemctl reboot")
        return True

    def driver_built(self):
        """Returns True if an NVIDIA driver was built for one of the installed kernels."""
        return any(KERNEL_MODULES.glob("*/updates/dkms/nvidia*.ko*"))

    def remove_nvidia_driver(self, packages):
        """Removes a half-installed driver, so that the computer keeps using nouveau.

        The NVIDIA packages switch nouveau off. If the new driver does not work
        either, the screen could stay black after the restart.
        """
        print("Removing the incomplete driver again.")
        nvidia_packages = [name for name in packages if name.startswith("nvidia-")]
        subprocess.run(["apt-get", "purge", "-y", "--autoremove", *nvidia_packages])

    def notice(self):
        """Prints one short hint if a driver is missing. Used when a terminal is opened."""
        recipe = RECIPES.get(self.find_distro(), {})
        if "command" not in recipe:
            return
        for gpu in self.find_graphicscard():
            if gpu["vendor"] != NVIDIA or gpu["driver"] not in (None, "nouveau"):
                continue
            family = self.find_family(self.find_chip(gpu))
            driver_type = self.find_nvidia_driver(family)
            if driver_type in (None, "none") or family in recipe.get("too_new", []):
                continue
            if self.driver_built():
                print("EarthOS: The NVIDIA driver is installed but not active. Please restart.")
                print("With Secure Boot, register its key first:")
                print(f"  sudo mokutil --import {MOK_KEY}")
            else:
                print("EarthOS: A driver for your NVIDIA graphics card is available. Install it with:")
                print("  sudo earthos-treiber --install")
            return

    def start(self, install=False, auto=False):
        """Runs all steps one after another. Returns False if something went wrong.

        install: really install the driver.
        auto: also install, but nobody is watching (EarthOS installer).
        """
        if self.test:
            print("TEST MODE: Nothing will be installed.")

        # Step 1: Show all cards and remember the NVIDIA cards without the NVIDIA driver.
        pending_cards = []
        for gpu in self.find_graphicscard():
            gpu["chip"] = self.find_chip(gpu)
            print(f"Graphics card {gpu['address']}: {gpu['chip'] or 'unknown'} "
                  f"({gpu['vendor']}:{gpu['device']}), driver: {gpu['driver'] or 'none'}")
            if gpu["vendor"] != NVIDIA:
                continue
            if gpu["driver"] == "nvidia":
                print("  The NVIDIA driver is already active.")
            elif gpu["driver"] in (None, "nouveau"):
                pending_cards.append(gpu)
            else:
                # For example vfio-pci, when the card is passed through to a VM.
                print("  Another driver is using the card, it stays unchanged.")
        if not pending_cards:
            print("All good, no additional driver needed.")
            return True

        # Step 2: Get the recipe for this distro.
        distro = self.find_distro()
        if distro is None:
            print("This distribution is not supported.")
            return False
        recipe = RECIPES[distro]
        print("Distribution:", distro)

        # Step 3: Determine the driver type for each card.
        needed_types = set()
        for gpu in pending_cards:
            family = self.find_family(gpu["chip"])
            driver_type = self.find_nvidia_driver(family)
            print(f"Driver type for {gpu['address']}: {driver_type or 'unknown'}")
            if driver_type is None:
                print("  Chip not recognized, nothing will be installed.")
                return False
            if driver_type == "none":
                print("  The card is too old for current drivers and stays on nouveau.")
            elif family in recipe.get("too_new", []):
                print("  The card is too new for this distribution's driver.")
                return False
            else:
                needed_types.add(driver_type)
        if not needed_types:
            return True

        # Step 4: Check Secure Boot.
        secureboot = self.secureboot_status()
        print("Secure Boot:", {True: "enabled", False: "disabled", None: "unknown"}[secureboot])
        if "hint" in recipe:
            print(recipe["hint"])
            return True

        # Step 5: Choose the packages. Only one driver type can be installed at a time.
        # For mixed cards "proprietary" fits, it supports Maxwell to Ada.
        packages = recipe["proprietary" if "proprietary" in needed_types else "open"]
        # Explain the blue screen BEFORE installing, so that nobody is surprised by it.
        if secureboot is not False:
            print("  If Secure Boot is on, the new driver only loads after you confirm its key:")
            print("  1. After the installation, register the key with the command shown then.")
            print("  2. Restart. A blue screen (MOK Management) appears.")
            print("  3. Choose 'Enroll MOK', 'Continue', 'Yes' and enter your one-time password.")
        if self.test or not (install or auto):
            print("Would run:", " ".join(recipe["command"] + packages))
            return True

        # Step 6: Really install.
        if auto and secureboot is not False:
            # Nobody could confirm the key now, and without it the driver does not load.
            print("Skipped because of Secure Boot. Install later: sudo earthos-treiber --install")
            return True
        success = self.install_nvidia_driver(recipe, packages)
        if auto and not success and os.geteuid() == 0:
            self.remove_nvidia_driver(packages)
        return success

    def secureboot_status(self):
        """Checks Secure Boot. Returns True (on), False (off) or None (unknown).

        With Secure Boot on, the computer only loads drivers signed with a key it
        trusts. The tool "mokutil --sb-state" prints "SecureBoot enabled" or
        "SecureBoot disabled".
        """
        # Without UEFI (old BIOS, many VMs) there is no Secure Boot.
        if not EFI_FOLDER.exists():
            return False
        try:
            # capture_output + text: we get the output as a string instead of it being printed.
            result = subprocess.run(["mokutil", "--sb-state"], capture_output=True, text=True)
        except FileNotFoundError:
            # mokutil is not installed.
            return None
        if "SecureBoot enabled" in result.stdout:
            return True
        if "SecureBoot disabled" in result.stdout:
            return False
        return None


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if arguments not in ([], ["--install"], ["--auto"], ["--notice"]):
        sys.exit(__doc__)
    if arguments == ["--notice"]:
        Driverscript().notice()
        sys.exit(0)
    # Driverscript() automatically calls __init__, which checks for test mode.
    success = Driverscript().start(install=arguments == ["--install"], auto=arguments == ["--auto"])
    # 0 = all good, 1 = error. This lets other programs check the result.
    sys.exit(0 if success else 1)
