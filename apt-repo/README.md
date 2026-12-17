# EarthOS package repository

EarthOS has its own apt repository at **https://thegehirnzelle.github.io/Earthos/**.
It carries EarthOS's own packages (for now `earthos-treiber`), so that installed systems
get updates with a normal `sudo apt update && sudo apt upgrade` instead of a reinstall.

## How it works

1. Something changes in `apps/` (or here) and lands on `main`.
2. The workflow [`.github/workflows/apt-repo.yml`](../.github/workflows/apt-repo.yml) builds
   the `.deb` packages. It appends the run number to the version, e.g. `0.2.0` becomes
   `0.2.0+12`, so every published package is newer than the one before.
3. [`build-repo.sh`](build-repo.sh) turns the packages into a repository and signs it with
   the EarthOS signing key.
4. GitHub Pages publishes the result. Every installed EarthOS checks it on `apt update`.

On pull requests the workflow only checks that everything builds; it never publishes.

The installer adds the repository to the new system (last step of
`build/config/includes.chroot/etc/calamares/modules/shellprocess-earthos-treiber.conf`).
It uses these two files from the ISO:

| File in the ISO | Purpose |
|---|---|
| `/usr/share/earthos/earthos.sources` | Where the repository is (copied to `/etc/apt/sources.list.d/`) |
| `/usr/share/keyrings/earthos-archive-keyring.asc` | Public key: apt only accepts packages signed with the matching private key |

## One-time setup

Only the repository owner can do this, because it involves the private signing key.

### 1. Create the signing key

On your own computer, in your clone of the repo:

```bash
# A separate, temporary key folder, so the key does not mix with your personal keys
export GNUPGHOME="$(mktemp -d)"

# Without a passphrase, because GitHub Actions has to use it without anybody typing
gpg --batch --passphrase '' --quick-gen-key "EarthOS Archive Signing Key" ed25519 sign never

# Public key: goes into the repo and into every EarthOS
mkdir -p build/config/includes.chroot/usr/share/keyrings
gpg --armor --export "EarthOS Archive Signing Key" \
  > build/config/includes.chroot/usr/share/keyrings/earthos-archive-keyring.asc

# Private key: goes into a GitHub secret (next step), never into the repo
gpg --armor --export-secret-keys "EarthOS Archive Signing Key" > ~/earthos-private.asc
```

Commit and push the public key (`earthos-archive-keyring.asc`).

If the public key file ends up empty or missing, don't worry: once the secret from step 2
is set, the workflow run on `main` stops with an error and prints the matching public key
in its log (step "Build repository"). Copy it from there into the file.

### 2. Store the private key as a GitHub secret

GitHub → repository **Settings → Secrets and variables → Actions → New repository secret**:

- Name: `APT_SIGNING_KEY`
- Secret: the whole content of `~/earthos-private.asc`, including the `-----BEGIN` and `-----END` lines

Then put a copy of `~/earthos-private.asc` somewhere safe and offline (a USB stick or a
password manager) and delete it from your computer, together with the temporary key folder:

```bash
rm ~/earthos-private.asc
rm -rf "$GNUPGHOME"
```

If the private key gets lost, every installed EarthOS needs a new public key before it
accepts updates again. If it leaks, anybody could publish "updates" for EarthOS. So keep the
backup, and never commit the private key.

### 3. Turn on GitHub Pages

GitHub → repository **Settings → Pages → Build and deployment → Source: GitHub Actions**.

### 4. Publish

Run the workflow once: **Actions → Package repository → Run workflow** (or push to `main`).
Afterwards https://thegehirnzelle.github.io/Earthos/ shows a short start page.

## Publishing an update

Merge the change to `main`. That's it: the workflow publishes a new version, and EarthOS
offers it on the next `sudo apt update && sudo apt upgrade`.

Raise `Version:` in the package's `debian-package/control` for bigger changes
(e.g. `0.2.0` → `0.3.0`). The run number is appended in any case. Numbers can skip,
because pull request runs count too.

To publish another app, build its `.deb` into the `debs` folder in the workflow's
"Build packages" step, next to `earthos-treiber`.

## Trying it locally

```bash
apps/treiber/build-deb.sh /tmp/debs
apt-repo/build-repo.sh /tmp/debs /tmp/site      # unsigned; SIGN=1 signs it
```

## Using the repository on another Debian 13 system

```bash
sudo curl -fsSLo /usr/share/keyrings/earthos-archive-keyring.asc https://thegehirnzelle.github.io/Earthos/earthos-archive-keyring.asc
sudo curl -fsSLo /etc/apt/sources.list.d/earthos.sources https://thegehirnzelle.github.io/Earthos/earthos.sources
sudo apt update
```
