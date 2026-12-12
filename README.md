<p align="center">
  <img src="docs/media/demo.gif" alt="WendyOS on NVIDIA Jetson" width="360">
</p>

# WendyOS

This repository provides the meta-layer and build flow to build **WendyOS** — a Yocto-based embedded Linux distribution — across a broad range of ARM64 hardware:
- **NVIDIA Jetson** Developer Kits — Orin Nano, AGX Orin, and AGX Thor
- **Raspberry Pi** — Pi 3, Pi 4, and Pi 5 (SD card; the Pi 3/4 image also boots from a USB disk, the Pi 5 image from NVMe)
- **Orange Pi** — Orange Pi 5 Pro (Rockchip RK3588S; microSD, eMMC or NVMe), see [docs/orange-pi-5-pro.md](docs/orange-pi-5-pro.md)
- **Generic x86_64 PCs** (experimental UEFI/BIOS disk image)

### Supported Hardware

| Hardware | SoC | RAM | Board id (`BOARD=`) | Machine Config | Boot Device | OTA |
|----------|-----|-----|---------------------|----------------|-------------|-----|
| Jetson Orin Nano DevKit | Tegra234 | 8GB | `jetson-orin-nano` | `jetson-orin-nano-devkit-wendyos` | SD or NVMe | wendyos-update |
| Jetson AGX Orin DevKit | Tegra234 | 64GB | `jetson-agx-orin` | `jetson-agx-orin-devkit-wendyos` | onboard eMMC or NVMe | wendyos-update |
| Jetson AGX Thor DevKit | Tegra264 | 128GB | `jetson-agx-thor` | `jetson-agx-thor-devkit-nvme-wendyos` | NVMe | _(coming, wendyos-update)_ |
| Raspberry Pi 3 (B/B+) | Broadcom BCM2837 | 1GB | `rpi3` | `raspberrypi3-64-wendyos` | SD or USB | wendyos-update |
| Raspberry Pi 4 | Broadcom BCM2711 | 1–8GB | `rpi4` | `raspberrypi4-64-wendyos` | SD or USB | wendyos-update |
| Raspberry Pi 5 | Broadcom BCM2712 | 8GB | `rpi5` | `raspberrypi5-wendyos` | SD or NVMe | wendyos-update |
| Generic x86_64 PC | Intel/AMD x86_64 | varies | `generic-x86-64` | `genericx86-64-wendyos` | USB / disk (.wic) | wendyos-update |
| Virtual machine (x86_64) | virtual | configurable | `vm-x86-64` | `vm-x86-64-wendyos` | virtio (.wic) | wendyos-update |
| Virtual machine (arm64) | virtual | configurable | `vm-arm64` | `vm-arm64-wendyos` | virtio (.wic) | wendyos-update |
| Qualcomm Dragonwing IQ-8275 EVK | QCS8275 (aarch64) | 12 GB | `dragonwing-iq8275` | `iq-8275-evk-wendyos` | UFS (EDL / qdl) | wendyos-update |
| Qualcomm Dragonwing IQ-9075 EVK | QCS9075 (aarch64) | 12 GB | `dragonwing-iq9075` | `iq-9075-evk-wendyos` | UFS (EDL / qdl) | wendyos-update |
| Arduino UNO Q | QRB2210 (aarch64) | 2 / 4 GB | `arduino-uno-q` | `arduino-uno-q-wendyos` | eMMC (EDL / qdl) | wendyos-update |
| Orange Pi 5 Pro | Rockchip RK3588S | 4–16 GB | `orange-pi-5-pro` | `orangepi-5-pro-wendyos` | microSD, eMMC or NVMe (.wic) | wendyos-update |

## TL;DR

```bash
git clone git@github.com:wendylabsinc/meta-wendyos-jetson.git
cd meta-wendyos-jetson
make setup              # First-time setup (~10 min)
make build              # Build the image (~2-4 hours first time, uses cache after)
make flash-to-external  # Raspberry Pi / x86; Jetson: see Install on a Jetson
```
## Table of Contents

- [Quick Start](#quick-start)
  - [Prerequisites](#prerequisites)
  - [Directory Structure Requirements](#directory-structure-requirements)
  - [Steps to Build](#steps-to-build)
  - [Install on a Jetson](#install-on-a-jetson)
    - [Writing a local build](#writing-a-local-build)
    - [Low-level alternative: Flashing with initrd-flash (USB Recovery Mode)](#low-level-alternative-flashing-with-initrd-flash-usb-recovery-mode)
  - [Available Images](#available-images)
    - [Checking a downloaded image's signatures](#checking-a-downloaded-images-signatures)
- [USB Gadget Networking](#usb-gadget-networking)
- [Mender OTA Updates](#mender-ota-updates)
  - [Partition Layout](#partition-layout)
  - [Manual Update](#manual-update)
  - [Mender Server Update](#mender-server-update)
    - [Setting Up Mender Server](#setting-up-mender-server)
    - [Device Configuration](#device-configuration)
    - [Deploy an Update](#deploy-an-update)
    - [Mender Configuration](#mender-configuration)
    - [Tear Down Server](#tear-down-server)
- [Advanced Configuration](#advanced-configuration)
  - [Custom Variables in bootstrap.sh](#custom-variables-in-bootstrapsh)
  - [Build Configuration Variables](#build-configuration-variables)
  - [Runtime Identity](#runtime-identity)
  - [Per-Board Repo Overrides](#per-board-repo-overrides)
- [Raspberry Pi](#raspberry-pi)
  - [Supported Machines](#supported-machines)
  - [Build](#build)
  - [Flash the Image](#flash-the-image)
- [Generic x86_64 PCs](#generic-x86_64-pcs)
  - [Build](#x86-build)
  - [Flash the Image](#x86-flash-the-image)
- [Virtual Machines](#virtual-machines)
  - [Build](#vm-build)
  - [Run](#vm-run)
  - [Several VMs at once](#several-vms-at-once)
  - [arm64 guests](#arm64-guests)
- [Architecture Notes](#architecture-notes)
- [License](#license)

## Quick Start

### Prerequisites

**Common Requirements:**
- Docker installed and running
- Git
- At least 100GB of free disk space
- Reliable internet connection

**Linux-specific:**
- The user under which the image is built must be added to `docker` group:
  ```bash
  $ sudo usermod -aG docker $USER
  ```

**macOS-specific:**
- [Docker Desktop for Mac](https://www.docker.com/products/docker-desktop/) (version 4.0+ recommended)
- Allocate sufficient resources in Docker Desktop settings:
  - **Memory**: 8GB minimum (16GB+ recommended)
  - **Disk**: 150GB minimum for build artifacts
  - **CPUs**: 4+ cores recommended
- Install GNU coreutils (optional, for older macOS versions):
  ```bash
  $ brew install coreutils
  ```

> **Note for macOS users**: The Yocto build runs inside a Docker container (Ubuntu 24.04 LTS), so macOS hosts can build just like Linux hosts. The build scripts automatically detect macOS and adjust Docker arguments accordingly.

### Directory Structure Requirements

**Important**:
The meta layer repository must be located within the working directory where you run the bootstrap script. The bootstrap creates a Docker container that mounts the working directory, so the meta-layer must be accessible within that mount.

Recommended structure:
```
/path/to/project           <- run bootstrap.sh from this folder
  +-- meta-wendyos           <- wendy meta layer repository
  +-- repos                  <- created by bootstrap (Yocto layers)
  +-- build                  <- created by bootstrap (build output)
  +-- docker                 <- created by bootstrap (Docker config)
```

### Steps to Build

#### Option A: Using Make (Recommended)

The easiest way to build is using the provided Makefile:

```bash
# Clone and enter the repository
cd /path/to/project
git clone git@github.com:wendylabsinc/meta-wendyos-jetson.git meta-wendyos
cd meta-wendyos

# First-time setup (clones repos, creates Docker image)
make setup

# Build the image
make build

# Or open an interactive shell for development
make shell
```

**Available Make Targets:**
| Target | Description |
|--------|-------------|
| `make setup` | First-time setup: clone repos, create Docker image |
| `make build` | Build the complete WendyOS image |
| `make deploy` | Copy build artifacts from Docker volume to `./deploy/` (macOS only; Raspberry Pi and x86) |
| `make flash-to-external` | Interactive flash to external NVMe/USB drive (macOS & Linux; Raspberry Pi and x86) |
| `make build-sdk` | Build the SDK for application development |
| `make shell` | Open interactive shell in build container |
| `make clean` | Remove build artifacts (keeps downloads/sstate) |
| `make distclean` | Remove everything including downloads |
| `make help` | Show all available targets |

**Build for different targets:**
```bash
# Jetson Orin Nano (SD card or NVMe)
make setup BOARD=jetson-orin-nano
make build

# Jetson AGX Orin (onboard eMMC or NVMe)
make setup BOARD=jetson-agx-orin
make build

# Jetson AGX Thor (NVMe)
make setup BOARD=jetson-agx-thor
make build

# Raspberry Pi 3 (SD card or USB disk)
make setup BOARD=rpi3
make build

# Raspberry Pi 4 (SD card or USB disk)
make setup BOARD=rpi4
make build

# Raspberry Pi 5 (SD card or NVMe)
make setup BOARD=rpi5
make build

# Generic x86_64 PC (experimental)
make setup BOARD=generic-x86-64
make build MACHINE=genericx86-64-wendyos

# Virtual machine, x86_64 host (device simulation, no hardware)
make setup BOARD=vm-x86-64
make build MACHINE=vm-x86-64-wendyos

# Virtual machine, arm64 host (Apple Silicon via UTM, or arm64 Linux)
make setup BOARD=vm-arm64
make build MACHINE=vm-arm64-wendyos

# Qualcomm Dragonwing IQ-8275 EVK (UFS, flashed over EDL with qdl)
make setup BOARD=dragonwing-iq8275
make build MACHINE=iq-8275-evk-wendyos

# Qualcomm Dragonwing IQ-9075 EVK (UFS, flashed over EDL with qdl)
make setup BOARD=dragonwing-iq9075
make build MACHINE=iq-9075-evk-wendyos

# Arduino UNO Q (eMMC, flashed over EDL with qdl)
make setup BOARD=arduino-uno-q
make build MACHINE=arduino-uno-q-wendyos

# Orange Pi 5 Pro (microSD, eMMC or NVMe)
make setup BOARD=orange-pi-5-pro
make build MACHINE=orangepi-5-pro-wendyos
```

See [Intel BE200/BE202 support on IQ8/IQ9](docs/dragonwing-intel-wifi.md)
for optional driver installation, Bluetooth wiring and hardware testing status.

> `BOARD` must be set to a board id matching a directory
> `conf/template/boards/<board-id>/`. There is no silent default — pick the
> correct board id up front. Each board directory contains `local.conf` and
> `bblayers.conf`, which pull in shared fragments from
> `conf/template/include/{local,bblayers}/` via BitBake `require`.
>
> `MACHINE=<board-id>` still works as a deprecated alias (prints a one-line
> warning). `BOARD` is preferred because `MACHINE` collides with bitbake's
> own `MACHINE` variable (the yocto machine name, e.g. `raspberrypi5-wendyos`).

#### Option B: Manual Steps

1. **Clone the repository** (or place it in your working directory):
   ```bash
   cd /path/to/project
   git clone git@github.com:wendylabsinc/meta-wendyos-jetson.git meta-wendyos
   cd meta-wendyos
   git checkout <branch>
   ```

2. **Run the bootstrap script**:

   Switch back to working folder and run the `bootstrap` script, setting
   the `BOARD` environment variable to the target board id:

   ```bash
   cd /path/to/project
   BOARD=<board-id> ./meta-wendyos/bootstrap.sh
   ```

   The full list of supported board ids lives in `conf/template/boards/`
   (one directory per board). Each board directory contains a self-contained
   `local.conf` and `bblayers.conf` that pull in shared fragments from
   `conf/template/include/{local,bblayers}/` via BitBake `require`. Adding a
   new board means creating one directory with those two files — no
   `bootstrap.sh` change required. For example:

   ```bash
   BOARD=jetson-orin-nano      ./meta-wendyos/bootstrap.sh
   BOARD=jetson-agx-orin       ./meta-wendyos/bootstrap.sh
   BOARD=jetson-agx-thor       ./meta-wendyos/bootstrap.sh
   BOARD=rpi3                  ./meta-wendyos/bootstrap.sh
   BOARD=rpi4                  ./meta-wendyos/bootstrap.sh
   BOARD=rpi5                  ./meta-wendyos/bootstrap.sh
   BOARD=generic-x86-64        ./meta-wendyos/bootstrap.sh
   BOARD=vm-x86-64             ./meta-wendyos/bootstrap.sh
   BOARD=vm-arm64              ./meta-wendyos/bootstrap.sh
   BOARD=dragonwing-iq8275     ./meta-wendyos/bootstrap.sh
   BOARD=dragonwing-iq9075     ./meta-wendyos/bootstrap.sh
   BOARD=arduino-uno-q         ./meta-wendyos/bootstrap.sh
   BOARD=orange-pi-5-pro       ./meta-wendyos/bootstrap.sh
   ```

   `MACHINE=<board-id>` remains supported as a deprecated alias (prints a
   warning). Prefer `BOARD=` — it avoids collision with bitbake's `MACHINE`
   (the yocto machine name like `raspberrypi5-wendyos`, a different concept).

   The bootstrap script will:
   - Validate that the meta-layer is within the working directory
   - Clone all required Yocto layers (`poky`, `meta-openembedded`, `meta-tegra`, etc.)
   - Create the `build` directory using the meta layer `conf/template` configuration templates
   - Set up the Docker build environment in `docker`
   - Build the Docker image (only if it does not already exist)

3. **Customize build configuration** (optional):

   Edit `build/conf/local.conf` to customize:
   - `DL_DIR` - Download directory for source tarballs (recommended for caching)
   - `SSTATE_DIR` - Shared state cache directory (speeds up rebuilds)
   - `MACHINE` - Yocto machine name. This is written to `build/conf/local.conf`
     by `bootstrap.sh` based on the board id you passed in. The board id must
     match a directory `conf/template/boards/<board-id>/`; that directory's
     `local.conf` sets the Yocto `MACHINE` variable. Current mapping:
     - `jetson-orin-nano`        → `jetson-orin-nano-devkit-wendyos`
     - `jetson-agx-orin`         → `jetson-agx-orin-devkit-wendyos`
     - `jetson-agx-thor`         → `jetson-agx-thor-devkit-nvme-wendyos`
     - `rpi3`                    → `raspberrypi3-64-wendyos`
     - `rpi4`                    → `raspberrypi4-64-wendyos`
     - `rpi5`                    → `raspberrypi5-wendyos`
     - `generic-x86-64`          → `genericx86-64-wendyos`
     - `vm-x86-64`               → `vm-x86-64-wendyos`
     - `vm-arm64`                → `vm-arm64-wendyos`
     - `dragonwing-iq8275`       → `iq-8275-evk-wendyos`
     - `dragonwing-iq9075`       → `iq-9075-evk-wendyos`
     - `arduino-uno-q`           → `arduino-uno-q-wendyos`
     - `orange-pi-5-pro`         → `orangepi-5-pro-wendyos`

4. **Build the image**

   Follow instructions displayed by the `bootstrap.sh`:

   ```bash
   # start the Docker container
   cd ./docker
   ./docker-util.sh run

   # build the Linux image inside the container
   cd ./wendyos
   . ./build/.wendyos-env
   . ./repos/$WENDYOS_LAYER_TREE/openembedded-core/oe-init-build-env build
   bitbake wendyos-image
   ```

   `build/.wendyos-env` is written by `bootstrap.sh` and exports
   `WENDYOS_LAYER_TREE` (default `blacksail`), the per-series namespace
   under `repos/<tree>/` populated for the active board. The Yocto core
   (`bitbake`, `openembedded-core`, `meta-yocto`) is composed from upstream
   split repos rather than the legacy bundled `poky.git` monolith — see
   `plans/bootstrap-split-poky-migration.md` for the design rationale.

   Depending on the hardware configuration, the build process can take several hours on the first run (when the `download` and `sstate-cache` folders are empty!).

### Install on a Jetson

`wendy install` is the supported way to install WendyOS on a Jetson Orin. Each
Orin board has one image that boots from an SD card, onboard eMMC or NVMe drive
(not USB); the CLI writes it to the disk you pick, in one of two modes:

| Board | Full recovery over USB-C (boot firmware + OS) | OS image only (`--rootfs-only`) |
|-------|-----------------------------------------------|---------------------------------|
| Orin Nano DevKit (P3767-0005 on P3768-0000) | NVMe | NVMe (default) or SD card |
| AGX Orin DevKit (P3701-0005 on P3737-0000) | NVMe or onboard eMMC | NVMe |

```bash
# Full recovery: put the devkit in Force Recovery mode first (see below)
wendy install --device-type jetson-orin-nano --rootfs-only=false
wendy install --device-type jetson-agx-orin --storage nvme --rootfs-only=false
wendy install --device-type jetson-agx-orin --storage emmc

# OS image only, written to a drive attached to this computer
wendy install --device-type jetson-orin-nano --rootfs-only --storage sd --drive /dev/sdX
wendy install --device-type jetson-orin-nano --rootfs-only --storage nvme --drive /dev/sdX
wendy install --device-type jetson-agx-orin --rootfs-only --drive /dev/sdX
```

- In a terminal the CLI asks for the mode unless `--rootfs-only`,
  `--rootfs-only=false` or `--storage emmc` sets it; without a terminal it
  runs full recovery. AGX Orin recovery also asks for NVMe or eMMC, and needs
  `--storage nvme` or `--storage emmc` without a terminal.
- Full recovery runs on macOS, Linux and Windows. It erases QSPI and every
  partition on the chosen disk, including `/data`. **`--storage emmc`
  overwrites the factory JetPack image on the AGX Orin's onboard 64 GB eMMC.**
- OS-image-only installs never update QSPI, so boot firmware and rootfs can come
  from different L4T releases (see
  [docs/jetson-troubleshooting.md](docs/jetson-troubleshooting.md)). eMMC has no
  OS-image-only mode.
- The OS image is 119537664 sectors (61.2 GB). `--rootfs-only` needs only a
  drive that holds its partitions (about 28 GB) and rewrites the partition table
  for that drive. Full recovery lays the partition table out for the actual
  disk. First boot grows `/data` to fill the disk.

#### Writing a local build

A build leaves its tegraflash bundle at
`build/tmp/deploy/images/<machine>/wendyos-image-<machine>.tegraflash-tar`. CI
makes the published OS image from it with `scripts/make-jetson-disk-img.py`
(needs `sgdisk` and `simg2img`), and the same command works locally:

```bash
# Pick one
MACHINE=jetson-orin-nano-devkit-wendyos
MACHINE=jetson-agx-orin-devkit-wendyos

mkdir -p ./deploy/bundle
tar -xf ./build/tmp/deploy/images/${MACHINE}/wendyos-image-${MACHINE}.tegraflash-tar -C ./deploy/bundle
python3 ./meta-wendyos/scripts/make-jetson-disk-img.py ./deploy/bundle ./deploy/wendyos-${MACHINE}-raw.img \
    --layout external-flash.xml.in --device-type external
sudo dd if=./deploy/wendyos-${MACHINE}-raw.img of=/dev/sdX bs=4M status=progress conv=fsync
```

Replace `/dev/sdX` with the SD card or NVMe drive; everything on it is erased.
balenaEtcher or GNOME Disks can write the same file. The file is 61.2 GB, so
these tools need a **64 GB or larger** SD card or NVMe drive. Like
`--rootfs-only`, this does not update QSPI.

A local build cannot be freshly installed on the AGX Orin's onboard eMMC: the
bundle's `initrd-flash` installs to the NVMe only and discards the eMMC. Install
eMMC from a published flashpack with
`wendy install --device-type jetson-agx-orin --storage emmc` (`--pr <N>` for a
PR build). A unit already running WendyOS on eMMC takes a local build as an
update: `wendy os update ./build/tmp/deploy/images/<machine>/wendyos-image-<machine>.wendy`.

### Low-level alternative: Flashing with initrd-flash (USB Recovery Mode)

The manual `initrd-flash` method is the low-level builder equivalent of the
host-independent recovery flashpack consumed by `wendy install`. Prefer the CLI
for released artifacts because it validates the module/carrier identity before
persistent writes, correlates every USB LUN to the selected physical port and
session, and requires the device's final `SUCCESS` status. Use the manual method when:

- **Your device is bricked or won't boot** (recovery/unbrick method)
- You want to flash the NVMe over USB
- You need to flash a device without removing the storage
- You're setting up devices for the first time
- You need NVIDIA's official recovery mode flashing

**When NOT to use initrd-flash:**
- You already have WendyOS installed (OS updates arrive through wendyos-update)
- You're writing an SD card or a drive attached to your computer (use `wendy install --rootfs-only` or [Writing a local build](#writing-a-local-build))

#### Prerequisites

- A supported Jetson Developer Kit with an NVMe drive. The bundle's `initrd-flash` writes the
  NVMe and also discards `/dev/mmcblk0`: the onboard eMMC on an AGX Orin, or an inserted SD
  card on an Orin Nano (remove the card first to keep it):
  - Jetson Orin Nano DevKit
  - Jetson AGX Orin DevKit
- USB-C cable (for recovery mode connection)
- Host PC running x86_64 Linux (Ubuntu 20.04+ recommended); on macOS or Windows use `wendy install`
- Device in recovery mode (procedure differs per board — see step 2 below)

#### Recovery from Bricked Device

If your device won't boot (corrupted bootloader, failed update, etc.), the `initrd-flash` method is your **recovery tool**. Recovery mode bypasses the internal storage and boots a minimal system from USB, allowing you to reflash the device completely.

**Signs your device is bricked:**
- Device powers on but shows no output (no UART, no display, no network)
- Bootloader corruption from failed update
- Partition table corruption
- Repeated boot loops
- Device won't respond to any boot attempts

In these cases, `initrd-flash` is often the **only way** to recover the device without replacing hardware.

#### Steps to Flash with initrd-flash

**1. Unpack the Flash Package**

Set `MACHINE` to match what you built (use the same value passed to `make build`):

```bash
# Pick one
MACHINE=jetson-orin-nano-devkit-wendyos
MACHINE=jetson-agx-orin-devkit-wendyos

cd /path/to/project
mkdir -p ./deploy
cd ./deploy

# Extract the tegraflash package
tar -xf ../build/tmp/deploy/images/${MACHINE}/wendyos-image-${MACHINE}.tegraflash-tar

# Verify the initrd-flash script exists
ls -la initrd-flash
```

**2. Put Device in Recovery Mode**

The procedure differs by board. If the device is currently running WendyOS, you can also enter recovery from Linux with:

```bash
sudo reboot --force forced-recovery
```

Otherwise, follow the cold-entry procedure for your board.

**Jetson Orin Nano Developer Kit**

The Orin Nano DevKit does **not** have a physical Force Recovery button. You must short pins on the button header:

- Power off the Jetson device completely
- Connect the USB-C port (next to the power jack) to your host PC
- Locate the button header on the carrier board (typically near the GPIO header)
  - This is a single row of pins (not a 2-column header)
  - Look for pins labeled **FC REC (Force Recovery)** [9] and **GND (Ground)** [10]
  - These pins are usually adjacent to each other on the header
- Short the FC REC and GND pins using a jumper wire or tweezers
  - You need a connection between Force Recovery and Ground
- While keeping the pins shorted, press the **Power button** or plug in power
- Wait a couple of seconds, then remove the short
- The device should now be in recovery mode

**Note**: Consult your carrier board documentation or silkscreen labels to identify the exact Force Recovery and Ground pin locations.

**Jetson AGX Orin Developer Kit**

The AGX Orin DevKit (P3737-0000 carrier) **has** a dedicated physical Force Recovery button. No jumper is required:

- Power off the device completely
- Connect the front USB-C port (the one labeled for recovery / next to the power button) to your host PC
- Press and hold the **Force Recovery** button
- While still holding it, tap the **Power** button
- Release both buttons
- The device should now be in recovery mode

**Note**: The three buttons on the front of the AGX Orin DevKit are typically labeled **POWER**, **FORCE RECOVERY**, and **RESET**. Check the silkscreen on your carrier if labels are unclear.

**3. Verify Recovery Mode**

On your host PC, verify the device is detected:

```bash
lsusb | grep -i nvidia
# Should show: "NVIDIA Corp. APX"
```

If not detected:
- Try a different USB cable (must support data transfer)
- Try a different USB port on your PC
- Re-do the recovery-mode procedure for your board:
  - **Orin Nano**: verify you shorted the correct pins (FC REC and GND), and ensure the short was maintained during power-on
  - **AGX Orin**: hold **Force Recovery**, tap **Power**, then release both
- Check the carrier board silkscreen or documentation for pin / button labels
- Check that your user is in the `dialout` group: `sudo usermod -aG dialout $USER`

**Tip**: On the Orin Nano, the button-header pins are labeled on the silkscreen — look for "FC REC" / "RECOVERY" and "GND". On the AGX Orin DevKit, the **FORCE RECOVERY** button sits between the Power and Reset buttons on the front panel.

**4. Disable Desktop Automounting**

The initrd-flash process exposes the Jetson's storage as a USB mass storage device on the host. Desktop environments (GNOME, KDE, etc.) will automatically mount these partitions as they are created, which causes the flash script to fail with `ERR: unmount` / `udisks-error-quark` errors.

Disable automounting before flashing:

```bash
# GNOME
gsettings set org.gnome.desktop.media-handling automount false

# KDE (Plasma 5+)
qdbus org.freedesktop.UDisks2 /org/freedesktop/UDisks2/Manager org.freedesktop.DBus.Properties.Set org.freedesktop.UDisks2.Manager AutomaticMountingEnabled false
```

Re-enable after flashing:

```bash
# GNOME
gsettings set org.gnome.desktop.media-handling automount true
```

**5. Run the initrd-flash Script**

```bash
cd /path/to/project/deploy

# Run the flash script (no arguments needed - config is in .env.initrd-flash)
sudo ./initrd-flash

# Optional: Skip bootloader flashing (rootfs only)
# sudo ./initrd-flash --skip-bootloader

# Optional: Erase NVMe before flashing
# sudo ./initrd-flash --erase-nvme
```

**Note:** The script reads configuration from `.env.initrd-flash` (created during build), which contains:
- Machine type, the UEFI TnSpec name (e.g., `jetson-orin-nano-wendyos`, `jetson-agx-orin-wendyos`)
- Target device (NVMe)
- Board IDs and other hardware parameters

No command-line arguments are needed for machine/device - it's all pre-configured!

Available Options:
- `--skip-bootloader` - Skip boot partition programming (rootfs only)
- `--erase-nvme` - Erase NVMe drive during flashing
- `--usb-instance <instance>` - Specify USB instance (for multiple devices)
- `-u <keyfile>` - PKC key file for signing
- `-v <keyfile>` - SBK key file for signing
- `-h` or `--help` - Display usage information

**What Gets Flashed:**

The `initrd-flash` script performs a complete system flash including all firmware and partitions.

Firmware Components:
- **UEFI Firmware** - `uefi_jetson.bin`, `uefi_jetson_minimal.bin`
- **Boot Chain** - MB1 (`mb1_t234_prod.bin`), MB2 (`mb2_t234.bin`)
- **PSC Firmware** - PSC BL1 (`psc_bl1_t234_prod.bin`), PSC FW (`pscfw_t234_prod.bin`)
- **Additional Firmware** - 20+ components including SPE, MCE, BPMP, DCE, XUSB, etc.
- **Trusted OS** - `tos-optee_t234.img`

Storage Components:
- **ESP (EFI System Partition)** - Contains UEFI boot files (`esp.img`)
- **Kernel** and **Device Tree Blobs**
- **Rootfs Partitions** - APP and APP_b (A/B slots for wendyos-update)
- **Partition Table** - GPT layout defined in flash XML

Bootloader Location:
- Boot firmware: QSPI flash (device 3:0)
- Rootfs: NVMe (device 9:0)

Why This Matters:
- **Fixes bootloader corruption** - Reflashes complete boot chain (MB1, MB2, PSC, UEFI)
- **Updates bootloader versions** - Installs all firmware from the tegraflash package
- **Recovers from failed firmware updates** - Replaces all boot components
- **Resets partition layout** - Creates fresh GPT partition table
- **Unbricks devices** - Works even when storage is completely corrupted

Important Notes:
- The script will upload a recovery kernel and initramfs to the device
- The device will boot into the recovery system
- Flashing will proceed automatically (takes ~5-15 minutes)
- Do NOT disconnect USB or power during this process
- **All data on the device will be erased** (bootloader, rootfs, data partition)

**6. Monitor the Flash Process**

The script will display progress:
```
Machine:       jetson-orin-nano-wendyos
Rootfs device: nvme0n1p1
== Step 1: Preparing binaries at <time> ==
== Step 2: Boot Jetson via RCM at <time> ==
== Step 3: Sending flash sequence commands at <time> ==
== Step 4: Writing partitions on external storage device at <time> ==
== Step 5: Waiting for final status from device at <time> ==
Successfully finished at <time>
```

**6. Reboot the Device**

After successful flashing:
```bash
# The device will automatically reboot, or you can manually power cycle it
# Remove the USB cable
# The device should boot into WendyOS
```

**7. Verify Boot**

Connect via SSH (over USB or Ethernet):
```bash
# Find device IP (check DHCP, use .local name, or USB network)
ssh wendy@wendy-<adjective>-<noun>.local
# Default password: wendy

# Verify system info
cat /etc/os-release
uname -a
```

### Available Images

The build produces multiple image formats:
- `tegraflash` - Complete Tegra flash package (bootloader, kernel, rootfs, DTBs)
- `mender` - Mender OTA update artifact (.mender file)
- `dataimg` - Data partition image
- `wic` / `wic.bmap` - Disk image and block map for Raspberry Pi and generic x86_64 targets
- `ext4` - Raw rootfs (for debugging)

#### Checking a downloaded image's signatures

Nightly builds (from `main`) and release builds (`X.Y.Z` tags) sign every
file they publish to the image bucket: install images, bmaps, flash packages,
`.wendy` update bundles, SBOM archives and kernel devkits. PR builds and
driver add-ons are not signed. Next to each `<file>` are two detached CMS
signatures over the file's SHA-384:

- `<file>.mldsa.p7s`: ML-DSA-65 (post-quantum).
- `<file>.ecdsa.p7s`: ECDSA P-384.

Nothing checks these signatures automatically yet; the commands below are a
manual check.

```bash
BASE=https://storage.googleapis.com/wendyos-images-public
F=images/<device>/<version>/<file>    # the path from the device manifest
f=$(basename "$F")
curl -fLO "$BASE/$F" -fLO "$BASE/$F.ecdsa.p7s" -fLO "$BASE/$F.mldsa.p7s"
```

Each signature carries its signing certificate and the CA certificates above
it. The signing certificate's "CA Issuers" URL names its CA certificate, served
at `https://crl.pki.wendy.dev/<ca-id>/ca.der`:

```bash
openssl pkcs7 -inform DER -in "$f.ecdsa.p7s" -print_certs -text -noout | grep -E 'Subject:|CA Issuers'
curl -fsSO https://crl.pki.wendy.dev/<ca-id>/ca.der
openssl x509 -inform DER -in ca.der -out ecdsa-ca.pem
```

Take that URL only if it is on `crl.pki.wendy.dev`, the production CA host,
fetched over HTTPS. Do the same for the `.mldsa.p7s` file to get
`mldsa-ca.pem`. The certificates in a signature are supplied with it, so the
chain is checked only against the CA certificate you download.

ECDSA signature (OpenSSL 3 or later; use `-purpose any` if yours does not
know `codesign`):

```bash
openssl cms -verify -binary -inform DER -in "$f.ecdsa.p7s" -content "$f" \
  -CAfile ecdsa-ca.pem -partial_chain -purpose codesign -no_check_time \
  -signer ecdsa-signer.pem -out /dev/null
```

ML-DSA signature: the ML-DSA key signs the file's SHA-384 digest, not the file,
so check it against the digest. This needs OpenSSL 4.0 or later. OpenSSL 3.5
and 3.6 cannot check ML-DSA CMS signatures without signed attributes, and
LibreSSL (the macOS default) has no ML-DSA.

```bash
openssl dgst -sha384 -binary "$f" > "$f.sha384"
openssl cms -verify -binary -inform DER -in "$f.mldsa.p7s" -content "$f.sha384" \
  -CAfile mldsa-ca.pem -partial_chain -purpose codesign -no_check_time \
  -signer mldsa-signer.pem -out /dev/null
```

Each prints `CMS Verification successful`.

Then check who signed. Every Wendy repository's signatures chain to the same
CAs, so a valid chain alone does not show that this repository's build made
the signature. Print the signing certificate's URI name:

```bash
openssl x509 -in mldsa-signer.pem -noout -ext subjectAltName
openssl x509 -in ecdsa-signer.pem -noout -ext subjectAltName
```

Accept the file only if each shows exactly one name, the line
`URI:spiffe://wendy.sh/tenant/00000000-0000-0000-0000-000000000000/signer/<name>`
with this `<name>`, and reject anything else:

| Build | ML-DSA signature | ECDSA signature |
|---|---|---|
| release (`X.Y.Z`) | `wendyos-builder-release` | `wendyos-builder-release-ec` |
| nightly | `wendyos-builder-nightly` | `wendyos-builder-nightly-ec` |

Signing certificates are valid for at most 30 days. Each signature embeds a
timestamp of when it was made, but `openssl cms` does not check it.
`-no_check_time` turns off the validity-date check for every certificate in
the chain, so an expired signing certificate is still accepted. What still
protects you is the chain to the CA certificate you downloaded and the signer
name check above. These commands check neither expiry nor revocation.

## USB Gadget Networking

When a Jetson running WendyOS is connected via USB-C, it exposes a composite USB gadget
(NCM network + ACM serial). The Jetson configures `usb0` as a **DHCP client** — it does
not assign its own address. The host must provide an IP via DHCP.

### Linux host

Use `scripts/manage-net-sharing.sh` from this repository:

```bash
# List detected WendyOS gadget devices:
./scripts/manage-net-sharing.sh list

# Auto-detect interface and enable internet sharing:
./scripts/manage-net-sharing.sh enable

# Check status (shows host IP and board IP once connected):
./scripts/manage-net-sharing.sh status

# Test connectivity:
./scripts/manage-net-sharing.sh test

# Disable sharing:
./scripts/manage-net-sharing.sh disable
```

The script auto-detects the Jetson by USB manufacturer/product string or USB ID
(`1d6b:0104`). It uses NetworkManager `method=shared`, which assigns `10.42.0.1` to the
host, starts dnsmasq for DHCP, and enables NAT so the Jetson can reach the internet
through the host.

### macOS host

Enable **Internet Sharing** in **System Settings → General → Sharing → Internet Sharing**:
- Share connection from: **Wi-Fi** (or whichever interface has internet)
- To computers using: the Jetson's USB NCM interface (shown as "RNDIS/Ethernet Gadget"
  or "Ethernet Adapter" depending on macOS version)

macOS assigns itself `192.168.2.1` and hands the Jetson an address in `192.168.2.x`.

For a detailed explanation of the full USB-C enumeration stack, see
[`docs/usb-gadget-vbus-notification-deep-dive.md`](docs/usb-gadget-vbus-notification-deep-dive.md).

## Mender OTA Updates

The system includes Mender for Over-The-Air updates with A/B partition redundancy.

### Partition Layout

Jetson Orin boards update with wendyos-update, not Mender. Every Orin disk has
the same layout; `<disk>` is `mmcblk0` (Orin Nano SD card or AGX Orin eMMC) or
`nvme0n1`:
- `/dev/<disk>p1` - APP, root filesystem slot A
- `/dev/<disk>p2` - APP_b, root filesystem slot B
- `/dev/<disk>p11` - esp
- `/dev/<disk>p15` - UDA (NVIDIA reserved, not used by WendyOS)
- `/dev/<disk>p16` - config
- `/dev/<disk>p17` - data (mounted at `/data`, grown to fill the disk on first boot)

### Manual Update

For testing or offline updates, you can manually install a `.mender` artifact without a Mender server:

**1. Transfer the artifact to the device:**

```bash
scp wendyos-image-*.mender root@<device-ip>:/tmp/
```

**2. Install the update:**

```bash
ssh root@<device-ip>
sudo mender-update install /tmp/wendyos-image-*.mender
```

**3. Reboot to apply:**

```bash
sudo reboot
```

**4. Verify the update:**

After reboot, check the new version:

```bash
cat /etc/os-release | grep VERSION_ID
mender-update show-artifact
```

**5. Commit the update:**

If the system boots successfully and you're satisfied with the new version:

```bash
sudo mender-update commit
```

**Note:** If you don't commit, Mender will automatically roll back to the previous version on the next reboot.

### Mender Server Update

For production deployments, use the Mender server for centralized OTA update management.

#### Setting Up Mender Server

#### 1. Install Dependencies

```bash
sudo apt install docker.io docker-compose-plugin git
sudo systemctl enable --now docker
```

#### 2. Install Mender Demo Server

```bash
cd <server_dir>
git clone https://github.com/mendersoftware/mender-server
cd mender-server
git checkout v4.0.1
```

#### 3. Configure DNS Resolution

On both the server and all Jetson devices, add the server IP to `/etc/hosts`:

```bash
echo '<server_ip> docker.mender.io s3.docker.mender.io' | sudo tee -a /etc/hosts
```

**Note**: Port `443/tcp` must be open on the server.

#### 4. Start Mender Server

```bash
docker compose up -d

# Create admin user (first run only)
docker compose exec useradm useradm create-user \
  --username "admin@docker.mender.io" \
  --password "password123"
```

#### 5. Verify Server Status

```bash
docker compose ps
docker compose logs -f api-gateway deployments deviceauth
```

#### Device Configuration

The Mender client on the Jetson device is pre-configured to connect to `https://docker.mender.io`. Ensure the `/etc/hosts` entry is set (see step 3 above).

The server's TLS certificate is already included in the image at `/etc/mender/server.crt`.

#### Deploy an Update

1. Open https://docker.mender.io/ in your browser
2. Log in with `admin@docker.mender.io` / `password123`
3. Go to **Devices → Pending** and accept your Jetson device
4. Upload a `.mender` artifact under **Artifacts**
5. Create a deployment under **Deployments → Create deployment**
6. Monitor the update progress on the device

#### Mender Configuration

- **Server URL**: `https://docker.mender.io`
- **Update poll interval**: 30 minutes
- **Inventory poll interval**: 8 hours
- **Artifact naming**: `${IMAGE_BASENAME}-${MACHINE}-${IMAGE_VERSION_SUFFIX}`

#### Tear Down Server

```bash
# Stop and remove containers + volumes (wipes all data)
docker compose down -v

# Optional: Remove server files
cd <server_dir>/..
rm -rf mender-server
```

## Advanced Configuration

### Custom Variables in bootstrap.sh

You can modify these variables in `bootstrap.sh` before running:
- `IMAGE_NAME` - Base name for the OS (default: "wendyos")
- `USER_NAME` - Docker container username (default: "dev")

### Build Configuration Variables

In `build/conf/local.conf`:
- `WENDYOS_DEBUG` - Enable debug packages and `debug-tweaks` (empty root password, passwordless root SSH) (default: 0)
- `WENDYOS_DEBUG_UART` - Enable UART debug output (default: 0)
- `WENDYOS_SSHD` - Include OpenSSH server (`sshd`) in the image (default: 0; set to `1` to enable sshd)
- `WENDYOS_USB_GADGET` - Enable USB gadget mode (default: 0)
- `WENDYOS_PERSIST_JOURNAL_LOGS` - Persist logs to storage (default: 0)
- `WENDYOS_GAME_CONTROLLER` - Guarantee the native game-controller kernel interfaces (default: 1; see [`docs/game-controller-support.md`](docs/game-controller-support.md))

### Runtime Identity

Runtime consumers (e.g. the wendy agent) read two files from `/etc/wendyos/`:

- **`/etc/wendyos/device-type`** — `KEY=value` lines, board + yocto machine.
  Example for Jetson Orin Nano:

  ```
  BOARD=jetson-orin-nano
  MACHINE=jetson-orin-nano-devkit-wendyos
  ```

  `BOARD` is the WendyOS board id (the value you pass to `bootstrap.sh` as
  `BOARD=`), set by `WENDYOS_BOARD_ID` in `conf/machine/<machine>.conf`.
  `MACHINE` is bitbake's full yocto machine name.

  On boards with a `/data` partition the file lives in `/data`, and
  `setup-etc-binds.sh` makes it a copy of the booted image's file on every
  boot. A unit therefore always has the lines of the image it runs. A unit
  installed from a release that still built one image per disk has that image's
  lines (an AGX Orin installed on eMMC has `BOARD=jetson-agx-orin-emmc`,
  `MACHINE=jetson-agx-orin-devkit-emmc-wendyos` and `STORAGE=emmc`) until it
  first boots a current image; that is why the AGX Orin OTA artifact accepts
  both board ids (`WENDYOS_EXTRA_BOARD_IDS`). From then on it has
  `BOARD=jetson-agx-orin` or `jetson-orin-nano`, the new `MACHINE` and no
  `STORAGE` line, whatever its disk: the agent reports the disk the unit booted
  from. Branch on `BOARD`, and treat `jetson-agx-orin-emmc` as
  `jetson-agx-orin`; never branch on `MACHINE`.

- **`/etc/wendyos/version.txt`** — the installed OS version, e.g.
  `WendyOS-0.14.0`. Reflects the currently running rootfs (always fresh after
  an OTA update).

Runtime consumers read the `BOARD=` line and branch on it without maintaining
their own board-to-machine lookup table. Parse the file as data, do not source
it: it lives on `/data` and is not validated as shell code.

#### Where these files live on disk

The `/etc/wendyos/` directory is bind-mounted from `/data/etc/wendyos/` on
every board with a `/data` partition (via `setup-etc-binds.sh`), so runtime-generated identity (`device-uuid`,
`device-name`) persists across OTA updates. The two build-time files
above are refreshed from the booted image on every boot:

| File | Installed by recipe to | Runtime lifecycle |
|---|---|---|
| `device-type` | `/etc/wendyos/device-type` (rootfs) | `setup-etc-binds.sh` copies the image's file to `/data` on every boot when the `/data` copy differs (missing, empty, damaged, or from another image) — stays current across OTA |
| `version.txt` | `/usr/lib/wendyos/version.txt` (authoritative) + `/etc/wendyos/version.txt` symlink | `setup-etc-binds.sh` overwrites `/etc/wendyos/version.txt` from `/usr/lib/` on every boot — stays current across OTA |

On images built without the OTA stack (`WENDYOS_OTA = "none"`)
there is no `/data` and `setup-etc-binds.sh` doesn't run. `device-type` lives
directly on rootfs and `version.txt` is a symlink to the `/usr/lib/` copy —
both always current.

### Per-Board Repo Overrides

The default upstream layer pinning (commit hashes for `bitbake`,
`openembedded-core`, `meta-tegra`, `meta-raspberrypi`, etc.) lives in
`scripts/upstream-repos.env` as `SRCREV_*` variables. That set is the
blacksail pin set: every board builds on blacksail against the same layer
commits, so no board needs to override it today.

Each board directory contains an optional `repos.overrides` file
(`conf/template/boards/<board-id>/repos.overrides`). When present, it is
`source`d by `bootstrap.sh` after the defaults are set and before the repos
list is built, letting a board override one or more layers without touching
the shared defaults or the other boards.

Three override shapes are supported:

- **Pin a different commit** — uncomment and edit the relevant line in the
  placeholder:
  ```sh
  SRCREV_TEGRA="<commit-hash>"
  ```
- **Replace a source URL** (e.g. to use a fork):
  ```sh
  URL_TEGRA="https://github.com/my-org/meta-tegra-fork.git"
  ```
- **Add an extra clone** that coexists with the defaults — useful when a
  board needs a parallel copy of a layer at a different branch:
  ```sh
  SRCREV_TEGRA_THOR="<commit-hash>"
  REPOS_EXTRA+=(
      "1|https://github.com/OE4T/meta-tegra.git|meta-tegra-thor|${SRCREV_TEGRA_THOR}"
  )
  ```
  The board's `bblayers.conf` then points at `${TOPDIR}/../repos/meta-tegra-thor`
  (via an appropriate include fragment) instead of the default `repos/meta-tegra`.

A `repos.overrides` file that sets no `SRCREV_*` is equivalent to no pin
overrides. The shared `repos/<tree>/` directory holds at most one clone per
folder name, so two boards that pin the same folder to different commits
cannot both be right — bootstrapping one drags the tree away from the other.
Run `scripts/check-repo-pins.sh` to catch that; it is a manual lint, not part
of CI, so run it after touching any pin. Use `REPOS_EXTRA` with a different
folder name when a board genuinely needs its own copy.

## Generic x86_64 PCs

WendyOS includes an experimental generic x86_64 PC target for Intel/AMD mini PCs,
NUC-class systems, and desktop PCs. It uses Yocto's `genericx86-64` reference BSP
from `meta-yocto-bsp` and produces a directly flashable `.wic` disk image.

This target is an MVP. Mender A/B updates, Secure Boot policy, and desktop NVIDIA
driver packaging are not enabled yet. When `WENDYOS_NVIDIA_DGPU = "1"`, the image
includes a lightweight CDI generation service that no-ops unless an NVIDIA driver
and `nvidia-ctk` are present.

ROCm is also optional on x86. The base image ships the open AMD graphics stack,
but ROCm userland is installed only from a configured WendyOS driver feed via
`packagegroup-wendyos-rocm`. The installer schedules ROCm automatically only for
AMD Ryzen AI / AI Max APUs that match AMD's current Ryzen ROCm support matrix,
such as Ryzen AI 9 HX 370-class and Ryzen AI Max+ 395-class systems. AMD's Ryzen
ROCm install guide currently requires a 6.14-1018 OEM-or-newer class kernel, so
older WendyOS x86 kernels will skip ROCm installation until the kernel is updated.

### x86 Build

```bash
cd /path/to/project
BOARD=generic-x86-64 ./meta-wendyos/bootstrap.sh
make build MACHINE=genericx86-64-wendyos
```

The build produces:
```
build/tmp/deploy/images/genericx86-64-wendyos/wendyos-image-genericx86-64-wendyos.rootfs.wic
build/tmp/deploy/images/genericx86-64-wendyos/wendyos-image-genericx86-64-wendyos.rootfs.wic.bmap
```

### x86 Flash the Image

Use the common flash helper:

```bash
make flash-to-external MACHINE=genericx86-64-wendyos
```

Or write the `.wic` image directly with `bmaptool` or `dd`:

```bash
sudo bmaptool copy wendyos-image-genericx86-64-wendyos.rootfs.wic /dev/sdX
sudo dd if=wendyos-image-genericx86-64-wendyos.rootfs.wic of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

Replace `/dev/sdX` with the target disk, such as `/dev/sdb` for a USB SSD or
`/dev/nvme0n1` for an NVMe drive.

## Raspberry Pi

WendyOS supports the **Raspberry Pi 3 (64-bit), Pi 4, and Pi 5** as alternative targets.
The RPi builds use [meta-raspberrypi](https://git.yoctoproject.org/meta-raspberrypi) as
their BSP layer. wendyos-update A/B OTA is supported on all three boards; the build
produces a `.wic` disk image (with a `.wendy` OTA artifact).

### Supported Machines

| Machine | Board id | Boot device | USB gadget |
|---------|----------|-------------|------------|
| `raspberrypi3-64-wendyos` | `rpi3` | SD card or USB disk | no (LAN9514 hub blocks DWC2 peripheral mode) |
| `raspberrypi4-64-wendyos` | `rpi4` | SD card or USB disk | yes (OTG-capable USB-C port) |
| `raspberrypi5-wendyos` | `rpi5` | SD card or NVMe | yes |

All machines include Wi-Fi and Bluetooth support. RPi4/5 also expose a USB gadget (NCM)
interface. UART console is enabled at 115200 baud (`ttyS0` on RPi3/4, `ttyAMA0` on RPi5).

### Build

1. **Bootstrap** the build environment for your Raspberry Pi:

   ```bash
   cd /path/to/project
   # Pi 3 (SD card or USB disk, yocto MACHINE = raspberrypi3-64-wendyos)
   BOARD=rpi3 ./meta-wendyos/bootstrap.sh
   # Pi 4 (SD card or USB disk, yocto MACHINE = raspberrypi4-64-wendyos)
   BOARD=rpi4 ./meta-wendyos/bootstrap.sh
   # Pi 5 (SD card or NVMe, yocto MACHINE = raspberrypi5-wendyos)
   BOARD=rpi5 ./meta-wendyos/bootstrap.sh
   ```

   The bootstrap script copies `build/conf/bblayers.conf` and
   `build/conf/local.conf` from the per-board directory
   `conf/template/boards/<board-id>/`. Those files `require` shared fragments
   from `conf/template/include/{local,bblayers}/`. Choose the right board id
   up front — there is no in-tree switch after bootstrap.

2. **Build the image** inside the Docker container:

   ```bash
   cd ./docker
   ./docker-util.sh run

   # Inside the container:
   cd ./wendyos
   . ./build/.wendyos-env
   . ./repos/$WENDYOS_LAYER_TREE/openembedded-core/oe-init-build-env build
   bitbake wendyos-image
   ```

   The build produces a disk image (A/B rootfs layout) and an OTA artifact:
   ```
   build/tmp/deploy/images/<machine>/wendyos-image-<machine>.rootfs.wic
   build/tmp/deploy/images/<machine>/wendyos-image-<machine>.rootfs.wendy   # OTA artifact
   ```

   > The easiest way to flash is `make flash-to-external` (works on macOS and
   > Linux), which auto-detects the RPi `.wic` and writes it to your chosen
   > drive. To flash manually, follow the steps below.

### Flash the Image

Use `bmaptool` (faster, recommended) or `dd` to write the `.wic` image to the target
storage device.

**With bmaptool:**
```bash
sudo bmaptool copy wendyos-image-<machine>.rootfs.wic /dev/sdX
```

**With dd:**
```bash
sudo dd if=wendyos-image-<machine>.rootfs.wic of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

Replace `/dev/sdX` with the actual device (e.g., `/dev/sdb` for SD card, `/dev/nvme0n1`
for NVMe).

**Warning**: This will erase all data on the target device!

Insert the flashed SD card into the Raspberry Pi and power on. The same image also boots
from a USB disk on a Pi 3 or Pi 4, and from an NVMe drive on a PCIe adapter on a Pi 5.
U-Boot tries the SD first, so remove a WendyOS SD card to boot the other disk. On the Pi 5
the board EEPROM is configured generically by the `rpi-eeprom-config` package (included on
every RPi5 image) to boot either SD or NVMe — it sets `BOOT_ORDER=0xf461` (SD then NVMe),
`PCIE_PROBE=1`, and `PSU_MAX_CURRENT`.

## Virtual Machines

A WendyOS image that behaves like a real device without hardware: the same
agent, the same app deployment flow, and the same A/B OTA stack. Input comes
from network-attached sensors (IP cameras and similar), so there is no GPU
acceleration and no peripheral passthrough.

These boot the real UEFI/GPT disk image through UEFI firmware and the A/B GRUB
chain. The guest takes the same boot path a physical device does, so an OTA
installed in the VM exercises the code that runs on hardware.

Two machines, one layout: `vm-x86-64` for x86_64 hosts and `vm-arm64` for arm64
hosts (Apple Silicon via UTM, or arm64 Linux). The sections below cover x86_64;
see [arm64 guests](#arm64-guests) for the differences.

<a name="vm-build"></a>
### Build

```bash
make setup BOARD=vm-x86-64
make build MACHINE=vm-x86-64-wendyos
```

The build produces a bootable UEFI disk image (about 6.9 GiB, sparse):

```
build/tmp/deploy/images/vm-x86-64-wendyos/wendyos-image-vm-x86-64-wendyos.rootfs-<ts>.wic
build/tmp/deploy/images/vm-x86-64-wendyos/wendyos-image-vm-x86-64-wendyos.rootfs-<ts>.wendy
```

The `.wic` is the disk. The `.wendy` is the OTA payload, the same artifact format
the hardware boards use.

<a name="vm-run"></a>
### Run

From the **host**, not inside the Docker container:

```bash
./scripts/run-vm.sh
```

That handles the parts that are easy to get wrong: it picks the newest build,
creates a copy-on-write overlay so the built image stays pristine, grows the
virtual disk so `/data` has room to expand on first boot, finds the host's OVMF
firmware, and selects a CPU model the image can actually run on.

```bash
./scripts/run-vm.sh --dry-run --verbose    # print the qemu command, run nothing
./scripts/run-vm.sh --memory 8192 --cpus 8 # a bigger guest
./scripts/run-vm.sh --recreate             # wipe back to a first boot
./scripts/run-vm.sh --help                 # all options
```

Log in on the serial console, or over SSH on the forwarded port the script
prints (2222 by default):

```bash
ssh -p 2222 wendy@localhost
```

**To shut down cleanly**, run `poweroff` in the guest, or press **Ctrl-A** then
**C** for the QEMU monitor and type `system_powerdown`. Do not use Ctrl-A X —
that kills the VM instantly and can leave an in-progress A/B update half
applied.

The guest reaches services on the host at **10.0.2.2** (QEMU user networking).
That address is virtual and will not appear in `ip addr` on the host. It is the
simplest way to serve an OTA payload to the VM:

```bash
# host, in the deploy directory
python3 -m http.server 8000

# guest
wendyos-update install http://10.0.2.2:8000/<image>.wendy
reboot
```

> **Requirements:** a host CPU with x86-64-v3 (Haswell/Excavator or newer), plus
> `qemu-system-x86_64`, `qemu-img` and OVMF firmware — on Debian/Ubuntu that is
> `sudo apt install qemu-system-x86 qemu-utils ovmf`, on macOS `brew install qemu`.
> Acceleration is KVM on Linux (when `/dev/kvm` is readable — add yourself to the
> `kvm` group) and Hypervisor.framework on macOS; the script falls back to software
> emulation otherwise, which works but is slow.

<a name="several-vms-at-once"></a>
### Several VMs at once

Each instance is a named copy-on-write overlay on one shared base image, so a
clone costs a few hundred KB rather than a full disk copy:

```bash
./scripts/run-vm.sh --name train-01
./scripts/run-vm.sh --name train-02
```

Instances are independent — separate disks, separate UEFI variables, separate
device identities — and each gets its own forwarded SSH port. State lives in
`<workspace>/vm/<machine>/<name>/`, namespaced by machine so the same instance
name can be used for each without collision. Delete that directory, or use
`--recreate`, to reset one to a first boot.

After a rebuild, existing instances stay bound to the image they were created
from. `run-vm.sh` warns when it notices this and `--recreate` moves an instance
to the newest build.

<a name="arm64-guests"></a>
### arm64 guests

```bash
make setup BOARD=vm-arm64
make build MACHINE=vm-arm64-wendyos
```

Same partition layout, same A/B OTA, same 3 GiB slots and ~6.9 GiB `.wic` as the
x86_64 machine. The differences are the kernel (`Image` rather than `bzImage`),
the console, and the firmware in front of GRUB.

The image boots on either UTM backend on an Apple Silicon Mac, and on bare QEMU
with `-machine virt`. It carries a getty on both `ttyAMA0` (the PL011 on a QEMU
`virt` guest) and `hvc0` (the virtio console under Apple's Virtualization
framework), so a login prompt appears whichever one the host provides. Bare QEMU
needs a UEFI implementation on the host (AAVMF); UTM supplies its own.

`scripts/run-vm.sh` runs it too — pass `-m vm-arm64-wendyos`. On an arm64 host
that is hardware-accelerated (KVM on Linux, Hypervisor.framework on macOS); on an
x86_64 host it falls back to TCG emulation, which is slow but exercises the same
boot chain, so the arm64 image can be tested without arm64 hardware. Firmware is
autodetected (`sudo apt install qemu-efi-aarch64 qemu-system-arm`, or
`brew install qemu`).

The script is written to run on macOS as well as Linux, but the macOS path has
not yet been exercised on a Mac — the Homebrew firmware locations and the `hvf`
accelerator are marked UNVERIFIED in the script and are the two things to check
first if it misbehaves there. `docs/howto/vm-arm64-utm-test.md` covers the UTM
route, which needs no command line at all.

> **Status:** validated on Linux under emulation — boot, GRUB menu on the serial
> console, and a full A/B OTA install/switch/commit cycle. Not yet run on UTM,
> which is what the howto above covers. U-Boot was evaluated as the guest
> firmware and rejected: it loads our boot chain correctly but hands the kernel a
> device tree with no disk buses, so root never appears. A real UEFI
> implementation (AAVMF, or UTM's own) is the supported path.

## Architecture Notes

- **Yocto Version**: `blacksail` (every board)
- **BSP Layers**: `meta-tegra` (NVIDIA Jetson) and `meta-raspberrypi` (Raspberry Pi)
- **Init System**: `systemd`
- **Package Manager**: `RPM`
- **Boot Method**: UEFI with extlinux (Jetson); U-Boot (Raspberry Pi)
- **OTA System**: `wendyos-update` A/B on every hardware board (Jetson, Raspberry Pi, x86-64)
- **Display Features**: Removed (headless embedded system)

## Building on macOS

### Overview

Building WendyOS on macOS is fully supported through Docker Desktop. The build process runs inside an Ubuntu 24.04 LTS container, making it identical to building on a Linux host.

### macOS-specific Considerations

1. **Docker Desktop Resources**: Yocto builds are resource-intensive. Configure Docker Desktop with:
   - At least 8GB RAM (16GB recommended)
   - 4+ CPUs
   - 150GB+ disk space

2. **Build Performance**: Builds on macOS may be slower than native Linux due to:
   - Docker's virtualization layer
   - File system performance differences (VirtioFS is recommended in Docker Desktop settings)

3. **Network Differences**: On macOS, `--network=host` doesn't work as it does on Linux. The build scripts automatically handle this by using Docker's default bridge networking, which is sufficient for the build process.

4. **X11 Support**: X11 forwarding (for GUI tools like `devtool`) is not available by default on macOS. If needed, install XQuartz and configure it manually. However, Yocto command-line builds work without X11.

### Flashing

For a Raspberry Pi or x86 build, use the interactive flash tool (works on both
macOS and Linux). For a Jetson, see [Install on a Jetson](#install-on-a-jetson).

```bash
make flash-to-external
```

This will:
1. Create a flashable `.img` file (if not already created)
2. List available external drives
3. Prompt you to select the target disk
   - macOS: e.g., `disk42`
   - Linux: e.g., `sdb` or `nvme0n1`
4. Flash the image and safely eject the drive

**Non-interactive mode** (for scripting):
```bash
# macOS
make flash-to-external FLASH_DEVICE=/dev/disk42 FLASH_CONFIRM=yes

# Linux
make flash-to-external FLASH_DEVICE=/dev/sdb FLASH_CONFIRM=yes
```

### Troubleshooting macOS Builds

**Issue: Docker build fails with network errors**
- Ensure Docker Desktop has internet access
- Try restarting Docker Desktop

**Issue: Build runs out of disk space**
- Increase Docker Desktop disk allocation in Preferences → Resources
- Clean up old images: `docker system prune -a`
- Clear the Yocto sstate-cache if needed

**Issue: Permission denied errors on mounted volumes**
- Ensure the project directory is in a location Docker Desktop can access
- Check Docker Desktop → Preferences → Resources → File Sharing

**Issue: Build is very slow**
- Use VirtioFS in Docker Desktop settings for better file system performance
- Increase allocated CPUs and memory
- Consider using a shared `sstate-cache` and `downloads` directory across builds

## License

TBD
