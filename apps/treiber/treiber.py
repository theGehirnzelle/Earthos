"""EarthOS Treiber: erkennt NVIDIA-Grafikkarten und installiert den passenden Treiber.

Aufruf:
    python3 treiber.py                         nur anzeigen, es wird nichts verändert
    sudo python3 treiber.py --installieren     Treiber wirklich installieren

Testmodus (für Rechner ohne NVIDIA-Karte, installiert nie etwas):
    EARTHOS_TEST_NVIDIA=1 python3 treiber.py       tut so, als wäre eine RTX 2060 eingebaut
    EARTHOS_TEST_NVIDIA=1b80 python3 treiber.py    andere Karte über ihre Geräte-ID (GTX 1080)
"""

import os
import re
import subprocess
import sys
from pathlib import Path

PCI_GERAETE = Path("/sys/bus/pci/devices")
PCI_IDS = [Path("/usr/share/hwdata/pci.ids"), Path("/usr/share/misc/pci.ids")]
OS_RELEASE = Path("/etc/os-release")

NVIDIA = "10de"
TEST_GERAET = "1f08"  # GeForce RTX 2060

# Anfangsbuchstaben des Chips -> Treiberart (ANLEITUNG.md, Schritt 4b)
TREIBERARTEN = {
    "offen": ["TU", "GA", "GH", "AD", "GB"],                  # Turing bis Blackwell
    "proprietaer": ["GM", "GP", "GV"],                        # Maxwell, Pascal, Volta
    "keiner": ["GK", "GF", "GT", "G", "C", "NV", "MCP"],      # zu alt, bei nouveau bleiben
}

# Pro Distro ein Rezept. Entweder mit Befehlen und Paketen oder nur mit einem Hinweis.
REZEPTE = {
    "debian": {
        "vorbereiten": ["apt-get", "update"],
        "befehl": ["apt-get", "install", "-y"],
        "offen": ["nvidia-open-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree", "linux-headers-amd64"],
        "proprietaer": ["nvidia-kernel-dkms", "nvidia-driver", "firmware-misc-nonfree", "linux-headers-amd64"],
        # Debian 13 liefert Treiber 550. Die RTX 50 (Blackwell) braucht mindestens 570.
        "zu_neu": ["GB"],
    },
    # Eigener Eintrag, weil Ubuntu zwar ID_LIKE=debian hat, die Pakete aber anders heißen.
    "ubuntu": {"hinweis": "Bitte 'sudo ubuntu-drivers install' benutzen."},
    "fedora": {"hinweis": "Bitte RPM Fusion einrichten und dort 'akmod-nvidia' installieren."},
    "arch": {"hinweis": "Bitte den passenden Treiber nach dem Arch-Wiki (Seite NVIDIA) installieren."},
}


class Treiberskript():
    """Bündelt alle Schritte vom Erkennen der Karte bis zur Installation."""

    def __init__(self):
        """Merkt sich, ob der Testmodus an ist (Umgebungsvariable EARTHOS_TEST_NVIDIA)."""
        self.test = os.environ.get("EARTHOS_TEST_NVIDIA", "").strip().lower()
        if self.test == "0":
            self.test = ""

    def find_graphicscard(self):
        """Sucht alle Grafikkarten und gibt sie als Liste von Dictionaries zurück.

        Jede Karte hat: adresse, hersteller, geraet (beide IDs ohne "0x") und
        treiber (None, wenn gerade keiner läuft). Im Testmodus kommt eine
        erfundene NVIDIA-Karte dazu.
        """
        gpulist = []
        for device in sorted(PCI_GERAETE.iterdir()):
            # Klasse 0x03... bedeutet Grafikkarte, alles andere überspringen.
            if not self.lies(device / "class").startswith("0x03"):
                continue
            driver = device / "driver"
            gpulist.append({
                "adresse": device.name,
                "hersteller": self.lies(device / "vendor").removeprefix("0x"),
                "geraet": self.lies(device / "device").removeprefix("0x"),
                "treiber": driver.resolve().name if driver.exists() else None,
            })
        if self.test:
            gpulist.append({
                "adresse": "TESTKARTE",
                "hersteller": NVIDIA,
                "geraet": TEST_GERAET if self.test == "1" else self.test.removeprefix("0x"),
                "treiber": "nouveau",
            })
        return gpulist

    def lies(self, datei):
        """Liest eine Datei ohne den Zeilenumbruch am Ende ("0x10de\\n" -> "0x10de")."""
        return datei.read_text().strip()

    def find_chip(self, gpu):
        """Schlägt den Namen der Karte in pci.ids nach, z. B. "TU106 [GeForce RTX 2060]".

        Aufbau der Datei: Hersteller stehen ohne Einrückung, ihre Geräte
        darunter mit einem Tab. Gibt None zurück, wenn nichts gefunden wird.
        """
        pci = next((pfad for pfad in PCI_IDS if pfad.exists()), None)
        if pci is None:
            return None
        richtiger_hersteller = False
        with pci.open(encoding="utf-8", errors="replace") as zeilen:
            for zeile in zeilen:
                if zeile.startswith("#") or not zeile.strip():
                    continue
                if not zeile.startswith("\t"):
                    # Neuer Hersteller: Nur in seinem Abschnitt gelten die Geräte-IDs.
                    richtiger_hersteller = zeile.startswith(gpu["hersteller"] + " ")
                elif richtiger_hersteller and zeile.startswith("\t" + gpu["geraet"] + " "):
                    return zeile.strip().split(maxsplit=1)[1]
        return None

    def find_familie(self, chip):
        """Gibt die Buchstaben am Anfang des Chip-Namens zurück ("TU106 ..." -> "TU")."""
        treffer = re.match(r"([A-Z]+)\d", chip or "")
        return treffer.group(1) if treffer else None

    def find_nvidia_driver(self, familie):
        """Bestimmt die Treiberart: "offen", "proprietaer", "keiner" oder None (unbekannt)."""
        for art, familien in TREIBERARTEN.items():
            if familie in familien:
                return art
        return None

    def find_distro(self):
        """Gibt den Namen des passenden Rezepts zurück, z. B. "debian", sonst None.

        Prüft in /etc/os-release erst ID und dann die Verwandten aus ID_LIKE.
        """
        werte = {}
        for zeile in OS_RELEASE.read_text().splitlines():
            name, gleich, wert = zeile.partition("=")
            if gleich:
                werte[name] = wert.strip("\"'")
        for distro in [werte.get("ID", ""), *werte.get("ID_LIKE", "").split()]:
            if distro in REZEPTE:
                return distro
        return None

    def install_nvidia_driver(self, rezept, pakete):
        """Führt die Befehle aus dem Rezept aus. Gibt True zurück, wenn alles geklappt hat."""
        if os.geteuid() != 0:
            print("Fehler: Zum Installieren bitte mit sudo starten.")
            return False
        # Im Hintergrund kann niemand Rückfragen beantworten, also apt keine stellen lassen.
        umgebung = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        for befehl in [rezept["vorbereiten"], rezept["befehl"] + pakete]:
            print("Starte:", " ".join(befehl))
            if subprocess.run(befehl, env=umgebung).returncode != 0:
                print("Fehler: Der Befehl hat nicht geklappt.")
                return False
        print("Fertig. Bitte den Rechner neu starten.")
        print("Bei aktivem Secure Boot muss dabei eventuell ein Schlüssel bestätigt werden.")
        return True

    def start(self, installieren=False):
        """Führt alle Schritte nacheinander aus. Gibt False zurück, wenn etwas schiefging."""
        if self.test:
            print("TESTMODUS: Es wird nichts installiert.")

        # Schritt 1: Alle Karten anzeigen und die NVIDIA-Karten ohne NVIDIA-Treiber merken.
        offene_karten = []
        for gpu in self.find_graphicscard():
            gpu["chip"] = self.find_chip(gpu)
            print(f"Grafikkarte {gpu['adresse']}: {gpu['chip'] or 'unbekannt'} "
                  f"({gpu['hersteller']}:{gpu['geraet']}), Treiber: {gpu['treiber'] or 'keiner'}")
            if gpu["hersteller"] != NVIDIA:
                continue
            if gpu["treiber"] == "nvidia":
                print("  Der NVIDIA-Treiber ist bereits aktiv.")
            elif gpu["treiber"] in (None, "nouveau"):
                offene_karten.append(gpu)
            else:
                # Zum Beispiel vfio-pci, wenn die Karte an eine VM durchgereicht wird.
                print("  Ein anderer Treiber benutzt die Karte, sie bleibt unverändert.")
        if not offene_karten:
            print("Alles bestens, kein zusätzlicher Treiber nötig.")
            return True

        # Schritt 2: Das Rezept für diese Distro holen.
        distro = self.find_distro()
        if distro is None:
            print("Diese Distribution wird nicht unterstützt.")
            return False
        rezept = REZEPTE[distro]
        print("Distribution:", distro)

        # Schritt 3: Für jede Karte die Treiberart bestimmen.
        arten = set()
        for gpu in offene_karten:
            familie = self.find_familie(gpu["chip"])
            art = self.find_nvidia_driver(familie)
            print(f"Treiberart für {gpu['adresse']}: {art or 'unbekannt'}")
            if art is None:
                print("  Chip nicht erkannt, es wird nichts installiert.")
                return False
            if art == "keiner":
                print("  Die Karte ist zu alt für aktuelle Treiber und bleibt bei nouveau.")
            elif familie in rezept.get("zu_neu", []):
                print("  Die Karte ist zu neu für den Treiber dieser Distribution.")
                return False
            else:
                arten.add(art)
        if not arten:
            return True
        if "hinweis" in rezept:
            print(rezept["hinweis"])
            return True

        # Schritt 4: Pakete wählen. Es kann nur eine Treiberart installiert sein. Bei
        # gemischten Karten passt "proprietaer", das kann Maxwell bis Ada.
        pakete = rezept["proprietaer" if "proprietaer" in arten else "offen"]
        if self.test or not installieren:
            print("Würde ausführen:", " ".join(rezept["befehl"] + pakete))
            return True

        # Schritt 5: Wirklich installieren.
        return self.install_nvidia_driver(rezept, pakete)


if __name__ == "__main__":
    argumente = sys.argv[1:]
    if argumente not in ([], ["--installieren"]):
        sys.exit(__doc__)
    erfolg = Treiberskript().start(installieren=bool(argumente))
    # 0 = alles gut, 1 = Fehler. So können andere Programme das Ergebnis prüfen.
    sys.exit(0 if erfolg else 1)
