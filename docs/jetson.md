# NVIDIA Jetson

How to install WendyOS on a Jetson Orin Nano or AGX Orin Developer Kit, from a
published image or from your own build. A local AGX Thor build can't be freshly
installed yet; see the [README](../README.md#nvidia-jetson).

- [Install with the Wendy CLI](#install-with-the-wendy-cli)
- [Write a local build to a drive](#write-a-local-build-to-a-drive)
- [Reflash over USB recovery (initrd-flash)](#reflash-over-usb-recovery-initrd-flash)

Your build makes a **flash bundle**,
`wendyos-image-<machine>.tegraflash-tar`. `wendy install` downloads a
**recovery flashpack**, which CI makes from the same bundle. For problems after
install, see [jetson-troubleshooting.md](jetson-troubleshooting.md).

## Install with the Wendy CLI

`wendy install` is the supported way to install WendyOS on a Jetson Orin. Each
Orin board has its own image. It boots from any of that board's disks: SD card
or NVMe on the Orin Nano, eMMC or NVMe on the AGX Orin. It does not boot from
USB. The CLI writes the image in one of two modes:

| Board | Full recovery over USB-C (boot firmware + OS) | OS image only (`--rootfs-only`) |
|-------|-----------------------------------------------|---------------------------------|
| Orin Nano Developer Kit (P3767-0005 on P3768-0000) | NVMe | NVMe (default) or SD card |
| AGX Orin Developer Kit (P3701-0005 on P3737-0000) | NVMe or onboard eMMC | NVMe |

Full recovery, with the board in recovery mode (see
[step 2](#2-put-the-device-in-recovery-mode)). Pick the line for your board and
disk:

```bash
wendy install --device-type jetson-orin-nano --rootfs-only=false
wendy install --device-type jetson-agx-orin --storage nvme --rootfs-only=false
wendy install --device-type jetson-agx-orin --storage emmc
```

OS image only, written to a drive attached to this computer:

```bash
wendy install --device-type jetson-orin-nano --rootfs-only --storage sd --drive /dev/sdX
wendy install --device-type jetson-orin-nano --rootfs-only --storage nvme --drive /dev/sdX
wendy install --device-type jetson-agx-orin --rootfs-only --drive /dev/sdX
```

- When you run it by hand, the CLI asks which mode you want, unless
  `--rootfs-only`, `--rootfs-only=false` or `--storage emmc` already says. In a
  script (no terminal), it uses full recovery. AGX Orin recovery also asks for
  NVMe or eMMC, and needs `--storage nvme` or `--storage emmc` in a script.
- Full recovery runs on macOS, Linux and Windows. It erases the boot firmware
  (stored in the board's QSPI flash) and every partition on the chosen disk,
  including `/data`.
- An OS-image-only install never updates the boot firmware. So the firmware
  and the OS can come from different releases of NVIDIA's Jetson Linux (L4T);
  see [jetson-troubleshooting.md](jetson-troubleshooting.md). eMMC has no
  OS-image-only mode.
- The OS image is 61.2 GB. `--rootfs-only` needs only a drive that holds its
  partitions (about 28 GB) and rewrites the partition table for that drive.
  Full recovery lays the partition table out for the actual disk. First boot
  grows `/data` to fill the disk.

> [!WARNING]
> `--storage emmc` overwrites the factory JetPack image on the AGX Orin's
> onboard 64 GB eMMC.

### Disk layout

Every Orin disk has the same layout. `<disk>` is `mmcblk0` (Orin Nano SD card or
AGX Orin eMMC) or `nvme0n1`:

| Partition | Name | Use |
|-----------|------|-----|
| `/dev/<disk>p1` | APP | Root file system, slot A |
| `/dev/<disk>p2` | APP_b | Root file system, slot B |
| `/dev/<disk>p11` | esp | EFI system partition |
| `/dev/<disk>p15` | UDA | NVIDIA reserved, not used by WendyOS |
| `/dev/<disk>p16` | config | First-boot settings (Wi-Fi, device name) |
| `/dev/<disk>p17` | data | Mounted at `/data`, grown to fill the disk on first boot |

## Write a local build to a drive

CI makes the published OS image from the flash bundle with
`scripts/make-jetson-disk-img.py`, and the same command works locally. It runs
on a Linux host and needs `python3`, `sgdisk` and `simg2img`. Run these from
the project folder.

First set `MACHINE` for your board: `jetson-orin-nano-devkit-wendyos` for the
Orin Nano, or `jetson-agx-orin-devkit-wendyos` for the AGX Orin.

```bash
MACHINE=jetson-orin-nano-devkit-wendyos
```

Then make the disk image:

```bash
mkdir -p ./deploy/bundle
tar -xf ./build/tmp/deploy/images/${MACHINE}/wendyos-image-${MACHINE}.tegraflash-tar -C ./deploy/bundle
python3 ./WendyOS-Builder/scripts/make-jetson-disk-img.py ./deploy/bundle ./deploy/wendyos-${MACHINE}-raw.img \
    --layout external-flash.xml.in --device-type external
```

The image is 61.2 GB, so you need a **64 GB or larger** SD card or NVMe drive.

> [!WARNING]
> The next command erases the whole drive. Replace `/dev/sdX` with your SD card
> or NVMe drive.

```bash
sudo dd if=./deploy/wendyos-${MACHINE}-raw.img of=/dev/sdX bs=4M status=progress conv=fsync
```

balenaEtcher or GNOME Disks can write the same file. Like `--rootfs-only`, this
does not update the boot firmware.

A local build cannot be freshly installed on the AGX Orin's onboard eMMC: the
bundle's `initrd-flash` installs to the NVMe only and erases the eMMC. Install
eMMC from a published flashpack with
`wendy install --device-type jetson-agx-orin --storage emmc` (`--pr <N>` for a
PR build). A device already running WendyOS on eMMC takes a local build as an
update, from the project folder:

```bash
wendy os update ./build/tmp/deploy/images/<machine>/wendyos-image-<machine>.wendy
```

## Reflash over USB recovery (initrd-flash)

For published images, use `wendy install`: it checks that the image matches
your board and waits until the flash has really finished. Use `initrd-flash` to
put **your own build** on a board over USB, for example to:

- reflash a board that is bricked or won't boot (a broken bootloader,
  partition table or update), with your build;
- flash the NVMe over USB, without taking it out;
- use NVIDIA's own recovery-mode flashing.

You don't need it when WendyOS is already installed (updates arrive through
wendyos-update), or to write an SD card or a drive attached to your computer
(use `wendy install --rootfs-only` or
[Write a local build to a drive](#write-a-local-build-to-a-drive)).

### What you need

- A Jetson Orin Nano or AGX Orin Developer Kit with an NVMe drive.
  `initrd-flash` installs WendyOS on the NVMe.
- A USB-C cable that carries data.
- A host PC running x86-64 Linux (Ubuntu 20.04 or newer). On macOS or Windows,
  use `wendy install`.

> [!WARNING]
> `initrd-flash` erases **all data** on the device, including `/data`. It also
> erases `/dev/mmcblk0`: the onboard eMMC on an AGX Orin, or the SD card in an
> Orin Nano. Remove the SD card first to keep it.

### 1. Unpack the flash bundle

Set `MACHINE` to the value you passed to `make build`
(`jetson-orin-nano-devkit-wendyos` or `jetson-agx-orin-devkit-wendyos`), then
run from the project folder. The last command checks that the flash script is
there:

```bash
MACHINE=jetson-orin-nano-devkit-wendyos
mkdir -p ./deploy/bundle
tar -xf ./build/tmp/deploy/images/${MACHINE}/wendyos-image-${MACHINE}.tegraflash-tar -C ./deploy/bundle
ls -la ./deploy/bundle/initrd-flash
```

### 2. Put the device in recovery mode

If the device runs WendyOS, put it in recovery mode with the CLI:

```bash
wendy device reboot --recovery
```

On a development image you can also run `sudo reboot --force forced-recovery`
on the device. Otherwise, follow the steps for your board.

**Jetson Orin Nano Developer Kit.** There is no Force Recovery button. Short
two pins on the button header instead:

1. Power off the Jetson completely.
2. Connect the USB-C port (next to the power jack) to your host PC.
3. Find the button header on the carrier board, a single row of pins usually
   near the GPIO header. Look for **FC REC** (Force Recovery, pin 9) and
   **GND** (pin 10).
4. Short FC REC and GND with a jumper wire or tweezers.
5. While they are shorted, press the **Power** button or plug in power.
6. Wait a couple of seconds, then remove the short.

**Jetson AGX Orin Developer Kit.** The P3737-0000 carrier has a **Force
Recovery** button, so no jumper is needed. The three front buttons are usually
labeled **POWER**, **FORCE RECOVERY** and **RESET**; check the silkscreen if the
labels are unclear.

1. Power off the device completely.
2. Connect the front USB-C port (next to the power button) to your host PC.
3. Press and hold **Force Recovery**.
4. While holding it, tap **Power**.
5. Release both buttons.

### 3. Check recovery mode

```bash
lsusb | grep -i nvidia
```

It should show `NVIDIA Corp. APX`.

If it is not there:

- Try another USB cable (it must carry data) or another USB port.
- Repeat the recovery steps. On the Orin Nano, keep FC REC and GND shorted
  during power-on. On the AGX Orin, hold **Force Recovery**, tap **Power**,
  then release both.
- Make sure your user is in the `dialout` group: `sudo usermod -aG dialout $USER`.

### 4. Turn off desktop automounting

While flashing, the Jetson's storage shows up on the host as a USB disk. Desktop
environments mount its partitions as they appear, and the flash then fails with
`ERR: unmount` or `udisks-error-quark`. Turn automounting off first. On GNOME:

```bash
gsettings set org.gnome.desktop.media-handling automount false
```

On KDE (Plasma 5+):

```bash
qdbus org.freedesktop.UDisks2 /org/freedesktop/UDisks2/Manager org.freedesktop.DBus.Properties.Set org.freedesktop.UDisks2.Manager AutomaticMountingEnabled false
```

Turn it back on after flashing (GNOME: same command with `true`).

### 5. Run initrd-flash

Flashing takes about 5 to 15 minutes. Do not disconnect USB or power while it
runs. From the project folder:

```bash
cd ./deploy/bundle
sudo ./initrd-flash
```

No arguments are needed. The script reads `.env.initrd-flash`, written by the
build, which holds the machine, the UEFI TnSpec name (such as
`jetson-orin-nano-wendyos`), the target device (NVMe) and the board ids.

| Option | What it does |
|--------|--------------|
| `--skip-bootloader` | Skip the boot partitions (OS only) |
| `--erase-nvme` | Erase the NVMe drive first |
| `--usb-instance <instance>` | Pick a device when several are connected |
| `-u <keyfile>` | PKC key file for signing |
| `-v <keyfile>` | SBK key file for signing |
| `-h`, `--help` | Show usage |

**What gets flashed.** Everything: the boot firmware in QSPI (MB1, MB2, PSC,
UEFI, OP-TEE and 20+ other components) and the NVMe (GPT, ESP, kernel, device
trees and both root file system slots, APP and APP_b). That is why it can fix a
corrupted bootloader, a failed firmware update or a broken partition table.

### 6. Watch the progress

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

When it finishes, unplug the USB cable. The device reboots into WendyOS on its
own. If it doesn't, power-cycle it.

### 7. Check that it boots

```bash
wendy discover
```

The device appears as `wendyos-<adjective>-<noun>.local`. Release images have
no SSH server. On a development image (built with `bootstrap.sh --debug`), you
can also log in with `ssh wendy@wendyos-<adjective>-<noun>.local` (password
`wendy`). Only an image built locally this way has that password. On any other
image, provision one first, as
[local credentials](security-local-credentials.md) describes.
