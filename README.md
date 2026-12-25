<p align="center">
  <img src="docs/media/demo.gif" alt="WendyOS running on an NVIDIA Jetson" width="360">
</p>

<h1 align="center">WendyOS Builder</h1>

<p align="center">
  The Yocto layer and build tooling for <b>WendyOS</b>, the Linux OS for Wendy edge devices and robots.
</p>

WendyOS is a small Linux for devices that run without a screen. It runs your
apps in containers and updates itself safely: if an update goes wrong, the
device rolls back on its own. You manage it with the
[Wendy CLI](https://docs.wendy.dev/latest/). This repository builds WendyOS for
every supported board, from Raspberry Pi to NVIDIA Jetson Thor.

> [!TIP]
> **Just want to run WendyOS?** You don't need to build it. Install the Wendy
> CLI and run `wendy install`. It downloads a published image and walks you
> through flashing your board. See the
> [installation guide](https://docs.wendy.dev/latest/installation/).
>
> Build it yourself when you want to change WendyOS: add a driver, change a
> setting, or test a fix.

## Contents

- [Supported hardware](#supported-hardware)
- [What's in the image](#whats-in-the-image)
- [Quick start](#quick-start)
- [Building](#building): [requirements](#requirements), [folders](#folder-layout),
  [make targets](#make-targets), [build options](#build-options),
  [macOS](#building-on-macos)
- [Installing your build](#installing-your-build)
- [After the first boot](#after-the-first-boot)
- [Checking a downloaded image's signatures](#checking-a-downloaded-images-signatures)
- [Repository layout](#repository-layout)
- [More documentation](#more-documentation)
- [License](#license)

## Supported hardware

| Board | SoC | Boots from | `BOARD` (setup) | `MACHINE` (build) |
|-------|-----|------------|-----------------|-------------------|
| NVIDIA Jetson Orin Nano Developer Kit | Tegra234 | SD card or NVMe | `jetson-orin-nano` | `jetson-orin-nano-devkit-wendyos` |
| NVIDIA Jetson AGX Orin Developer Kit | Tegra234 | eMMC or NVMe | `jetson-agx-orin` | `jetson-agx-orin-devkit-wendyos` |
| NVIDIA Jetson AGX Thor Developer Kit | Tegra264 | NVMe | `jetson-agx-thor` | `jetson-agx-thor-devkit-nvme-wendyos` |
| Raspberry Pi 3 (B/B+) | BCM2837 | SD card or USB disk | `rpi3` | `raspberrypi3-64-wendyos` |
| Raspberry Pi 4 | BCM2711 | SD card or USB disk | `rpi4` | `raspberrypi4-64-wendyos` |
| Raspberry Pi 5 | BCM2712 | SD card or NVMe | `rpi5` | `raspberrypi5-wendyos` |
| Orange Pi 5 Pro | RK3588S | microSD, eMMC or NVMe | `orange-pi-5-pro` | `orangepi-5-pro-wendyos` |
| Qualcomm Dragonwing IQ-8275 EVK | QCS8275 | UFS | `dragonwing-iq8275` | `iq-8275-evk-wendyos` |
| Qualcomm Dragonwing IQ-9075 EVK | QCS9075 | UFS | `dragonwing-iq9075` | `iq-9075-evk-wendyos` |
| Arduino UNO Q | Qualcomm QRB2210 | eMMC | `arduino-uno-q` | `arduino-uno-q-wendyos` |
| Generic x86-64 PC *(experimental)* | Intel or AMD | internal disk or USB | `generic-x86-64` | `genericx86-64-wendyos` |
| Virtual machine, x86-64 host | virtual | virtual disk | `vm-x86-64` | `vm-x86-64-wendyos` |
| Virtual machine, arm64 host | virtual | virtual disk | `vm-arm64` | `vm-arm64-wendyos` |

Every board gets the same A/B over-the-air (OTA) updates.

> [!NOTE]
> Each board has two names in this repository. `BOARD` picks the board for
> `make setup`. `MACHINE` is the Yocto machine name for `make build`. Always
> use both from the same row.
>
> The `wendy` CLI uses a third name, the *device type*
> (`wendy install --device-type`). It is the same as `BOARD`, except on
> Raspberry Pi (`raspberry-pi-5`, not `rpi5`) and Dragonwing
> (`dragonwing-iq-9075`, not `dragonwing-iq9075`).

## What's in the image

| Part | What WendyOS uses |
|------|-------------------|
| **Base** | Yocto 6.1 "blacksail", systemd, NetworkManager, Avahi (mDNS) |
| **Apps** | The Wendy agent, plus containerd and nerdctl, with crun as the container runtime |
| **Updates** | wendyos-update with A/B slots, plus `/data` and `/config` partitions |
| **Board support** | `meta-tegra` (L4T R39.2.1), `meta-raspberrypi`, `meta-rockchip`, `meta-qcom`, `meta-yocto-bsp` (x86) |
| **Boot** | Jetson: UEFI and L4TLauncher. Raspberry Pi and Orange Pi: U-Boot. Dragonwing, UNO Q, x86 and VMs: UEFI and GRUB |
| **Display** | None (no X11 or Wayland) |
| **Packages** | Built as RPM. No package manager on the device. |

## Quick start

You need Linux or macOS, Docker, Git, the
[Wendy CLI](https://docs.wendy.dev/latest/installation/) and about 150 GB of
free disk space. Check the [requirements](#requirements) first: Linux needs one
`docker` group step, and macOS needs a newer bash.

This example builds for a Raspberry Pi 5. For another board, use the `BOARD`
and `MACHINE` from its row in the [table](#supported-hardware).

First, make an empty project folder and clone this repository into it:

```bash
mkdir wendyos && cd wendyos
git clone https://github.com/wendylabsinc/WendyOS-Builder.git
cd WendyOS-Builder
```

Then set up once, build, and write the image to an SD card or USB drive. The
first build takes a few hours; later builds are much faster.

```bash
make setup BOARD=rpi5
make build MACHINE=raspberrypi5-wendyos
make flash-to-external MACHINE=raspberrypi5-wendyos
```

Put the card in the board, connect it to your network with an Ethernet cable,
and power it on. Then find it with `wendy discover`.

The last step works for Raspberry Pi, Orange Pi and x86 PCs on Linux. For
Jetson, Dragonwing, Arduino UNO Q and virtual machines, see
[Installing your build](#installing-your-build). On macOS, see
[Building on macOS](#building-on-macos).

## Building

### Requirements

- **Linux or macOS**, with **Docker** and **Git**. The build itself runs in an
  Ubuntu 24.04 container, so the host needs little else.
- **The Wendy CLI**, to find, update and manage your device. See the
  [installation guide](https://docs.wendy.dev/latest/installation/).
- **At least 150 GB** of free disk space and a good internet connection.
- **On Linux**, add yourself to the `docker` group, then log out and back in:
  ```bash
  sudo usermod -aG docker $USER
  ```
- **On macOS**, install a newer bash. See [Building on macOS](#building-on-macos).

### Folder layout

`make setup` creates its working folders *next to* this repository, not inside
it. Clone the repository into an empty project folder:

```
wendyos/                  <- project folder
├── WendyOS-Builder/      <- this repository
├── repos/                <- Yocto layers, pinned (created by setup)
├── build/                <- build config and output (created by setup)
├── docker/               <- build container files (created by setup)
├── downloads/            <- source download cache (created by the build)
├── sstate-cache/         <- sstate cache that makes rebuilds fast (created by the build)
├── deploy/               <- images copied out for flashing (created by make deploy and the flash tools)
└── vm/                   <- virtual machine disks and state (created by run-vm.sh)
```

The commands in this README run from the repository folder. Images land in
`build/tmp/deploy/images/<machine>/` in the project folder, which is
`../build/tmp/deploy/images/<machine>/` from the repository folder.

> [!NOTE]
> On macOS, `build/tmp/` lives inside a Docker volume, so the
> `../build/tmp/...` paths exist on Linux only. See
> [Building on macOS](#building-on-macos) for how to get files out.

### Make targets

| Command | What it does |
|---------|--------------|
| `make setup BOARD=<board>` | Clones the Yocto layers, writes `build/conf/` if it isn't there yet, and builds the Docker image. |
| `make build MACHINE=<machine>` | Builds the WendyOS image. |
| `make shell` | Opens a shell in the build container, for running `bitbake` yourself. |
| `make build-sdk MACHINE=<machine>` | Builds an SDK for cross-compiling apps. |
| `make flash-to-external MACHINE=<machine>` | Writes a Raspberry Pi, Orange Pi or x86 image to a drive. On macOS, x86 only. |
| `make deploy MACHINE=<machine>` | macOS only: copies the `.wic` disk image out of Docker to `../deploy/`. |
| `make clean` | Deletes build output. Keeps downloads and the sstate cache. On Linux only; see the macOS section. |
| `make distclean` | Also deletes downloads, the sstate cache and `build/conf/`. Run `make setup` again after it. |
| `make help` | Lists the targets and main options. |

#### Switching boards

`make setup` never overwrites `build/conf/local.conf` or
`build/conf/bblayers.conf`, so your edits survive. To build a different board,
delete those two files first (your edits go with them), then run
`make setup BOARD=<board>`.

### Build options

#### Development image

Images have no SSH server, and only VM images have a login prompt, on the
serial console. A development image turns on SSH (`WENDYOS_SSHD`), login
prompts on the serial console and on a screen, debugging tools
(`WENDYOS_DEBUG`) and boot messages on the serial console
(`WENDYOS_DEBUG_UART`). Built locally, it gives the `wendy` account the
password `wendy`.

To build one, run the setup script with `--debug` instead of `make setup`.
It runs from the project folder, so go up one level first:

```bash
cd ..
BOARD=rpi5 ./WendyOS-Builder/bootstrap.sh --debug
cd WendyOS-Builder
make build MACHINE=raspberrypi5-wendyos
```

The switches go into `build/conf/auto.conf`. Every setup run rewrites that
file, so a later `make setup` without `--debug` turns them off again.
`bootstrap.sh` also takes `--history`, which keeps a record of what changed in
each build (Yocto's buildhistory).

#### Settings

To change a setting, add a line to `build/conf/local.conf`, for example
`WENDYOS_USB_NET_MODE = "dhcp-client"`, then run `make build` again.

| Variable | Default | What it does |
|----------|---------|--------------|
| `WENDYOS_SSHD` | `0` | Adds the OpenSSH server. `1` needs `WENDYOS_DEBUG = "1"`, or the build fails. |
| `WENDYOS_ENABLE_UART_LOGIN` | `0`; `1` on VMs | Login prompt on the serial console. |
| `WENDYOS_ENABLE_VT_LOGIN` | `0` | Login prompt on a connected screen. |
| `WENDYOS_DEBUG` | `0` | Adds debugging tools. |
| `WENDYOS_CONSOLE_AUTOLOGIN` | `0` | Opens a root shell without a login on the enabled serial console and screen. CI pull-request builds only. See [local credentials](docs/security-local-credentials.md). |
| `WENDYOS_DEBUG_UART` | `0` | Kernel and boot messages on the serial console. |
| `WENDYOS_USB_GADGET` | per board | Networking and a serial port over the board's USB device port. |
| `WENDYOS_USB_NET_MODE` | `link-local` | How the USB network gets addresses: `link-local`, `dhcp-client` or `dhcp-server`. |
| `WENDYOS_PERSIST_JOURNAL_LOGS` | `1` | Keeps logs on `/data` across reboots. |
| `WENDYOS_JOURNAL_MAX_MB` | `512`; `128` on Raspberry Pi and Orange Pi | Size limit of these logs, in MiB. See [logs](docs/logs.md). |
| `WENDYOS_DATA_ENCRYPTED` | `1` on Jetson and x86 | Adds support for encrypting `/data` (LUKS2, key sealed to the TPM). See below. |
| `WENDYOS_NVIDIA_DGPU` | `1` on x86 | Adds the NVIDIA GPU driver stack. |
| `WENDYOS_BUILDKIT` | `1`; `0` on Pi 3, UNO Q and VMs | Adds BuildKit, so the device can be a build host. |
| `WENDYOS_GAME_CONTROLLER` | `1` | Kernel support for game controllers ([details](docs/game-controller-support.md)). |
| `WENDYOS_CAN` | `1` on Jetson, RPi and x86 | CAN bus support: USB-CAN adapter drivers and the CAN kernel modules, plus `can-utils` in debug images. |

A few things to know:

- **Some boards fix a value** in their machine config, which `local.conf`
  cannot change. For example, Dragonwing and UNO Q always have the USB gadget
  on and `/data` encryption support off.
- **`WENDYOS_DATA_ENCRYPTED` encrypts nothing by itself.** A device stays
  unencrypted until `/config/data.conf` sets `data_encryption=1`.

#### Layer versions

Every Yocto layer is pinned to a known commit in
[`scripts/upstream-repos.env`](scripts/upstream-repos.env). A board can
override a pin; see [Layer pins](docs/layer-pins.md).

### Building on macOS

The build runs in Docker Desktop, the same as on Linux. Give Docker Desktop
at least **8 GB of RAM** (16 GB is better), **4 CPUs** and **150 GB of disk**,
and turn on **VirtioFS** for faster file access.

The setup scripts need bash 4 or newer, and macOS ships bash 3.2. Install a
newer one with [Homebrew](https://brew.sh/):

```bash
brew install bash
```

macOS file systems are case-insensitive, which Yocto does not support. So the
build output stays inside Docker volumes (`wendyos-build-tmp` holds the
images), not in `../build/tmp/`. After a build:

- **Disk images** (Raspberry Pi, Orange Pi, x86):
  `make deploy MACHINE=<machine>` copies the `.wic` to `../deploy/`. Write it
  with `wendy install ../deploy/<image>.wic /dev/diskN`, with
  [balenaEtcher](https://etcher.balena.io/), or with `dd`.
  `make flash-to-external` does this for you on x86 only.
- **Other files**, such as `.wendy` update files and Jetson or Qualcomm flash
  bundles, stay in the volume. Copy one out like this:
  ```bash
  mkdir -p ../deploy
  docker run --rm -v wendyos-build-tmp:/build:ro -v "$(dirname "$PWD")/deploy":/out \
      wendyos-build:latest bash -c 'rsync -ahL /build/deploy/images/<machine>/<file> /out/'
  ```
- **Cleaning:** `make clean` can't reach the volumes. Run
  `docker volume rm wendyos-build-tmp wendyos-build-cache`, or
  `make volumes-remove`, which also deletes downloads and the sstate cache.

<details>
<summary>Troubleshooting macOS builds</summary>

- **Network errors while building the container:** make sure Docker Desktop
  has internet access, then restart it.
- **Out of disk space:** raise the disk limit in Docker Desktop settings, or
  run `docker system prune -a`.
- **Permission denied on mounted folders:** make sure the project folder is
  shared under Docker Desktop → Settings → Resources → File Sharing.
- **Slow builds:** use VirtioFS and give Docker more CPUs and memory.

</details>

### Building without `make`

`make` wraps a few plain steps. To run them yourself:

From the project folder, run the setup script (the same as `make setup`) and
start the build container:

```bash
cd ..
BOARD=rpi5 ./WendyOS-Builder/bootstrap.sh
cd docker && ./docker-util.sh run
```

Then, inside the container:

```bash
cd ./wendyos
. ./build/.wendyos-env
. ./repos/$WENDYOS_LAYER_TREE/openembedded-core/oe-init-build-env build
bitbake wendyos-image
```

To skip Docker and build on the host, set `WENDYOS_HOST_BUILD=1` for both
`make setup` and `make build`. CI builds this way. The host then needs the Yocto
build dependencies from
[`scripts/install-build-deps.sh`](scripts/install-build-deps.sh).

## Installing your build

`wendy install` installs published releases, nightlies (`--nightly`) and pull
request builds (`--pr <N>`). This section is for an image you built yourself.

### Raspberry Pi and Orange Pi

```bash
make flash-to-external MACHINE=raspberrypi5-wendyos
```

It lists drives, asks which one to use, and asks you to type `yes` before it
erases anything. Check the drive carefully: on Linux the list can include
internal disks. To skip the questions, add
`FLASH_DEVICE=/dev/sdX FLASH_CONFIRM=yes`.

You can also write the `.wic` image yourself, with
`wendy install <image>.wic <drive>` or with `dd`. Both erase the whole drive:

```bash
sudo dd if=../build/tmp/deploy/images/<machine>/wendyos-image-<machine>.rootfs.wic \
    of=/dev/sdX bs=4M status=progress conv=fsync
```

If a `.wic.bmap` file sits next to the image, `sudo bmaptool copy <image>.wic /dev/sdX`
is faster.

- **Raspberry Pi 3 and 4** also boot the same image from a USB disk.
  **Raspberry Pi 5** also boots it from an NVMe drive. U-Boot tries the SD
  card first, so remove a WendyOS SD card to boot from the other disk.
- **Raspberry Pi 5 EEPROM:** on the first boot, WendyOS sets the boot order to
  SD, then NVMe, then USB. If the EEPROM needs a change, the board reboots
  once.
- **Serial console:** 115200 baud, on `ttyS0` (Pi 3 and 4) or `ttyAMA0`
  (Pi 5). It shows a login prompt only on a development image.
- **Orange Pi 5 Pro:** see [docs/orange-pi-5-pro.md](docs/orange-pi-5-pro.md).

### NVIDIA Jetson

**Orin Nano and AGX Orin.** To install your own build, either turn its flash
bundle into a disk image and write it to a drive, or reflash the board over USB
recovery. [docs/jetson.md](docs/jetson.md) covers both, plus the
`wendy install` options for published images.

**AGX Thor.** A local build can't be freshly installed yet: `wendy install`
flashes only published Thor images over USB recovery. Install a published image
first, then move it to your build with an [update](#updates).

### Dragonwing and Arduino UNO Q

These boards are flashed over USB in Qualcomm's EDL (Emergency Download) mode.
`wendy install` detects a board in EDL mode, but it only flashes published
builds (including `--nightly` and `--pr <N>`), not a local one.

> [!NOTE]
> A local flash skips the first-boot settings (Wi-Fi, device name) that
> `wendy install` writes, and it keeps the old `/config` and `/data`.

To flash a local build:

1. Put the board in EDL mode. Start with it unplugged.
   - **Dragonwing IQ-8275 / IQ-9075:** connect your computer to the **USB0
     (USB-C)** port; EDL works only there. In the MODE bank of DIP switches,
     move only switch 3 to ON and leave switches 1, 2 and 4 as they are. Then
     power on.
   - **Arduino UNO Q:** connect your computer to its USB-C port. Short the two
     pins of the 10-pin JCTL header that are farthest from the USB-C socket,
     and keep them shorted while you plug in USB-C.
2. Go into the bundle folder,
   `../build/tmp/deploy/images/<machine>/wendyos-image-<machine>.rootfs.qcomflash/`.
3. Flash it with Qualcomm's [qdl](https://github.com/linux-msm/qdl) tool. On
   Linux, use `sudo` or a udev rule for USB device `05c6:9008`.

   Dragonwing IQ-8275 / IQ-9075 (UFS storage):
   ```bash
   qdl --storage ufs prog_firehose_ddr.elf rawprogram*.xml patch*.xml
   ```
   Arduino UNO Q (eMMC storage):
   ```bash
   qdl --storage emmc prog_firehose_ddr.elf rawprogram*.xml patch*.xml
   ```
4. Leave EDL mode. On Dragonwing, move switch 3 back to OFF and power-cycle the
   board. On the UNO Q, unplug it, remove the short and plug it back in.

For Intel Wi-Fi cards on the IQ-8275 and IQ-9075, see
[docs/dragonwing-intel-wifi.md](docs/dragonwing-intel-wifi.md).

### x86-64 PC

The build makes a UEFI disk image. Write it to a USB drive or disk with:

```bash
make flash-to-external MACHINE=genericx86-64-wendyos
```

Or write `../build/tmp/deploy/images/genericx86-64-wendyos/wendyos-image-genericx86-64-wendyos.rootfs.wic`
yourself, as shown for the Raspberry Pi.

### Virtual machine

A VM behaves like a real device, OTA updates included, with no hardware needed.
Build it on Linux, and check the
[requirements](docs/virtual-machines.md#requirements) for the host packages.
If you already set up another board, see [Switching boards](#switching-boards)
first.

```bash
make setup BOARD=vm-x86-64
make build MACHINE=vm-x86-64-wendyos
```

Then start it on the host, not inside the build container:

```bash
./scripts/run-vm.sh
```

Running several VMs and arm64 guests: see
[docs/virtual-machines.md](docs/virtual-machines.md).

## After the first boot

### Find your device

```bash
wendy discover
```

Each device announces itself over mDNS as `wendyos-<adjective>-<noun>.local`,
for example `wendyos-brave-dolphin.local`.

### USB networking

Jetson, Raspberry Pi 4 and 5, Dragonwing and UNO Q boards show up as a USB
network adapter and a serial port when you plug them into your computer. Use the
USB-C port; on the IQ-8275, use the USB2 (micro-USB) port. By default, the
board gives itself a link-local address (`169.254.x.x`), so no DHCP server is
needed.

- **macOS and Windows** give their side a link-local address on their own.
- **Linux:** run this once, so the host does the same:
  ```bash
  sudo ./scripts/setup-host-usb-link-local.sh install
  ```

To share your computer's internet with the board, build with
`WENDYOS_USB_NET_MODE = "dhcp-client"` ([settings](#settings)). Then:

- **Linux:** run `./scripts/manage-net-sharing.sh enable`. It needs
  NetworkManager. `status`, `test` and `disable` do what they say.
- **macOS:** turn on **Internet Sharing** in System Settings → General →
  Sharing, sharing your internet connection to the board's USB network
  adapter.

Problems on a Raspberry Pi 5? See
[docs/rpi5-usb-gadget-troubleshooting.md](docs/rpi5-usb-gadget-troubleshooting.md).

### Logging in

You manage a device with the `wendy` CLI, so images have no SSH server, and
only VM images have a login prompt, on the serial console. A
[development image](#development-image) has both.

Log in as `wendy`. The `wendy` password is locked on new images. The one
exception is an image built locally with `bootstrap.sh --debug`: there the
password is `wendy`. Before using password login on any other image, provision
a unique password through an authenticated Agent host shell. See
[local credentials](docs/security-local-credentials.md) for provisioning,
password requirements, and the effect of an A/B update.

Root login is always disabled. For how `sudo` works, see
[docs/security-sudo.md](docs/security-sudo.md).

### Updates

Every board uses **wendyos-update**, with two root file system slots, A and B.
An update goes to the slot that is not running. If the new slot does not boot
cleanly, the board goes back to the old one. Your data lives on a separate
`/data` partition that updates do not touch.

Each build also makes a `.wendy` update file. To put your build on a running
device, connect to it over your local network or USB (not through Wendy Cloud,
and not to a VM through `localhost`; for VMs, see
[Update the VM](docs/virtual-machines.md#update-the-vm)) and run:

```bash
wendy os update ../build/tmp/deploy/images/<machine>/wendyos-image-<machine>.rootfs.wendy
```

On Jetson, the file name has no `.rootfs`. This name always points to the
newest build. The files with a timestamp in the name are the individual builds.

## Checking a downloaded image's signatures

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
chain is checked only against the CA certificate you download: `-no-CApath
-no-CAstore` stop openssl from also trusting the CAs installed on your system.

ECDSA signature (OpenSSL 3 or later; use `-purpose any` if yours does not
know `codesign`):

```bash
openssl cms -verify -binary -inform DER -in "$f.ecdsa.p7s" -content "$f" \
  -CAfile ecdsa-ca.pem -no-CApath -no-CAstore -partial_chain -purpose codesign -no_check_time \
  -signer ecdsa-signer.pem -out /dev/null
```

ML-DSA signature: the ML-DSA key signs the file's SHA-384 digest, not the file,
so check it against the digest. This needs OpenSSL 4.0 or later. OpenSSL 3.5
and 3.6 cannot check ML-DSA CMS signatures without signed attributes, and
LibreSSL (the macOS default) has no ML-DSA.

```bash
openssl dgst -sha384 -binary "$f" > "$f.sha384"
openssl cms -verify -binary -inform DER -in "$f.mldsa.p7s" -content "$f.sha384" \
  -CAfile mldsa-ca.pem -no-CApath -no-CAstore -partial_chain -purpose codesign -no_check_time \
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

## Repository layout

| Path | What's there |
|------|--------------|
| `Makefile`, `bootstrap.sh` | Set up and run the build |
| `conf/template/boards/` | One folder per `BOARD`, with its `local.conf`, `bblayers.conf` and `repos.overrides` |
| `conf/machine/`, `conf/distro/` | Yocto machine configs and the `wendyos` distro |
| `recipes-*/` | Recipes shared by every board |
| `meta-*-extensions/` | One layer per board family: `tegra`, `tegra-jp7`, `rpi`, `rockchip`, `qcom`, `arduino`, `x86`, `vm` |
| `classes/` | The `.wendy` image type and build-time checks |
| `drivers/` | Driver add-ons, shipped as systemd-sysext images |
| `scripts/` | Helper scripts, layer pins and unit tests |
| `tests/` | Test harnesses for Bluetooth, Wi-Fi, `sudo` and the UNO Q microcontroller |
| `tools/` | The release publisher and mesh tools |
| `ci/` | Notes on CI. The runner image lives in [`wendylabsinc/ci`](https://github.com/wendylabsinc/ci). |
| `docs/` | Guides and deep dives |

### Adding a board

A board needs two things:

- A folder `conf/template/boards/<board>/` with a `local.conf`, a
  `bblayers.conf` and, if it needs different layer pins, a `repos.overrides`
  ([Layer pins](docs/layer-pins.md)). The files pull in shared pieces from
  `conf/template/include/`.
- A machine config, `conf/machine/<machine>.conf`, that sets
  `WENDYOS_BOARD_ID` to the device type
  ([Runtime identity](docs/runtime-identity.md)).

`bootstrap.sh` needs no change.

## More documentation

| Guide | What it covers |
|-------|----------------|
| [Jetson](docs/jetson.md) | Install modes, writing a local build, USB recovery flashing |
| [Jetson troubleshooting](docs/jetson-troubleshooting.md) | Firmware mismatches, slot repair |
| [Virtual machines](docs/virtual-machines.md) | Running the VM images on your computer |
| [Orange Pi 5 Pro](docs/orange-pi-5-pro.md) | Boot, OTA and console on the Orange Pi |
| [Intel Wi-Fi on Dragonwing](docs/dragonwing-intel-wifi.md) | BE200/BE202 cards on IQ-8275 and IQ-9075 |
| [Raspberry Pi 5 USB gadget](docs/rpi5-usb-gadget-troubleshooting.md) | Fixing USB-C networking |
| [Runtime identity](docs/runtime-identity.md) | `/etc/wendyos/device-type` and `version.txt` |
| [Layer pins](docs/layer-pins.md) | Pinned layer commits and per-board overrides |
| [Build cache](docs/build-cache.md) | How CI caches downloads and sstate |
| [sudo](docs/security-sudo.md) | Local administrator authentication |
| [Kernel settings](docs/security-kernel-settings.md) | What unprivileged processes cannot read |
| [Kernel crashes](docs/kernel-crashes.md) | Automatic restart |
| [Features turned off](docs/security-unused-features.md) | Ctrl-Alt-Del, core dumps, unused protocols |
| [Network settings](docs/security-network-settings.md) | Redirects, router advertisements, forwarding |
| [Temporary folders](docs/security-temp-filesystems.md) | No programs from `/tmp`, `/var/tmp` and `/dev/shm` |
| [Logs](docs/logs.md) | Where logs are, and how long they stay |
| [Security check](docs/security-check.md) | Check these settings on a running device |
| [Game controllers](docs/game-controller-support.md) | Native controller support |
| [V4L2 and ALSA loopback](docs/v4l2loopback-support.md) | Virtual camera and audio devices |
| [CI](ci/README.md) | Where the CI runner image lives |

For using WendyOS (apps, devices, cloud), see
[docs.wendy.dev](https://docs.wendy.dev/latest/).

## License

Apache License 2.0. See [LICENSE](LICENSE).
