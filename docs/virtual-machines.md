# Virtual machines

The VM images let you run WendyOS like a real device, with no hardware: the
same agent, the same app deployment, and the same A/B updates. There is no GPU
acceleration and no passthrough of USB or other devices. Apps get their input
from network sensors, such as IP cameras.

A VM boots the same kind of disk image as an x86 PC, through UEFI and GRUB. So
an update you install in the VM runs the same code as on real hardware.

There are two VM targets with the same disk layout: `vm-x86-64` for x86-64
hosts and `vm-arm64` for arm64 hosts (an Apple Silicon Mac, or arm64 Linux).
This guide covers x86-64 first. See [arm64 guests](#arm64-guests) for the
differences.

## Requirements

- **Build on Linux.** On macOS, the build output stays inside a Docker volume
  that `run-vm.sh` can't read (see
  [Building on macOS](../README.md#building-on-macos)).
- **With KVM, a host CPU with x86-64-v3** (Intel Haswell or AMD Excavator, or
  newer) for x86-64 guests. Without KVM, any CPU works, slowly.
- **QEMU and UEFI firmware**, which `run-vm.sh` uses to run the VM. On
  Debian/Ubuntu: `sudo apt install qemu-system-x86 qemu-utils ovmf`.
- **For speed, hardware acceleration:** KVM on Linux (add yourself to the `kvm`
  group so you can use `/dev/kvm`). Without it, the script falls back to
  software emulation, which works but is slow.

`run-vm.sh` is written to run on macOS too (`brew install qemu`, with
Hypervisor.framework acceleration), but that path has not been tried on a Mac
yet.

## Build

From the repository folder:

```bash
make setup BOARD=vm-x86-64
make build MACHINE=vm-x86-64-wendyos
```

The build makes a bootable UEFI disk image (about 6.9 GiB, sparse) and a
`.wendy` update file, in `../build/tmp/deploy/images/vm-x86-64-wendyos/`:

```
wendyos-image-vm-x86-64-wendyos.rootfs-<timestamp>.wic     # the disk
wendyos-image-vm-x86-64-wendyos.rootfs-<timestamp>.wendy   # the update file
```

## Run

On the host, from the repository folder (not inside the build container):

```bash
./scripts/run-vm.sh
```

The script handles the parts that are easy to get wrong:

- It picks the newest build.
- It creates a copy-on-write overlay, so the built image stays untouched.
- It grows the virtual disk, so `/data` has room to expand on first boot.
- It finds the host's UEFI firmware and picks a CPU model the image can run on.

Useful options:

| Option | What it does |
|--------|--------------|
| `--dry-run --verbose` | Print the command, run nothing |
| `--memory 8192 --cpus 8` | A bigger guest |
| `--recreate` | Wipe back to a first boot |
| `--pty` | Serial console on a link, for tio |
| `--help` | All options |

With `--pty` the guest's serial console is on the link `<workspace>/vm/console`.
A serial terminal such as tio can attach to it and log it:
`tio <workspace>/vm/console`. The QEMU monitor stays in the terminal that
started the script. Start the serial terminal first: the guest starts at once,
and what it prints before the terminal is attached is lost. Only one VM at a
time can use `--pty`, because the link is one fixed path. It needs QEMU 9.2 or
newer.

The `wendy` password is locked on a fresh image. See
[local credentials](security-local-credentials.md) for how one is provisioned.
An image built with `bootstrap.sh --debug` has the password `wendy` instead.
Log in as `wendy` on the serial console. An image built with
`WENDYOS_SSHD = "1"`, which `bootstrap.sh --debug` sets, also takes SSH on the
forwarded port the script prints (2222 by default):

```bash
ssh -p 2222 wendy@localhost
```

**To shut down cleanly**, run `sudo poweroff` in the guest, or press
**Ctrl-A** then **C** for the QEMU monitor and type `system_powerdown`. Do not
use Ctrl-A X: it kills the VM at once and can leave an update half applied.

### Update the VM

The guest reaches the host at **10.0.2.2**. That address is virtual and does
not appear in `ip addr` on the host. It is the simplest way to give the VM an
update file:

On the host, from the repository folder:

```bash
cd ../build/tmp/deploy/images/vm-x86-64-wendyos
python3 -m http.server 8000
```

In the guest:

```bash
sudo wendyos-update install http://10.0.2.2:8000/<image>.wendy
sudo reboot
```

## Several VMs at once

Each VM is a named copy-on-write overlay on one shared base image, so a new one
costs a few hundred KB rather than a full disk copy:

```bash
./scripts/run-vm.sh --name train-01
./scripts/run-vm.sh --name train-02
```

- **They are independent:** separate disks, separate UEFI settings, separate
  device identities, and each gets its own forwarded SSH port.
- **State lives in** `vm/<machine>/<name>/` in the project folder. It is
  grouped by machine, so the x86-64 and arm64 VMs can use the same name.
- **To reset one** to a first boot, delete its folder or use `--recreate`.
- **Only one of them** can run with `--pty`.
- **After a rebuild,** existing VMs keep the image they were created from.
  `run-vm.sh` warns you, and `--recreate` moves a VM to the newest build.

## arm64 guests

If you already set up the x86-64 VM, first delete `../build/conf/local.conf`
and `../build/conf/bblayers.conf` (see
[Switching boards](../README.md#switching-boards)). Otherwise the build makes the
x86-64 VM again.

```bash
make setup BOARD=vm-arm64
make build MACHINE=vm-arm64-wendyos
./scripts/run-vm.sh -m vm-arm64-wendyos
```

It has the same partition layout, A/B updates and disk size as the x86-64 VM.
Only the kernel format, the console and the firmware before GRUB differ.

- **Host packages:** `sudo apt install qemu-efi-aarch64 qemu-system-arm` (or
  `brew install qemu`). The script then finds the firmware on its own.
- **Speed:** on an arm64 host it is hardware-accelerated. On an x86-64 host it
  falls back to emulation, which is slow but runs the same boot chain, so you
  can test the arm64 image without arm64 hardware.
- **Consoles:** the image runs a login prompt on both `ttyAMA0` and `hvc0`, so
  one appears whichever console the host provides.
- **UTM on Apple Silicon:** the image is built to boot under UTM (both
  backends), but this is not tested yet.

> [!NOTE]
> **Status:** tested on Linux under emulation: boot, the GRUB menu on the
> serial console, and a full A/B update (install, switch, commit).

<details>
<summary>Notes for maintainers</summary>

- The Homebrew firmware paths and the `hvf` accelerator in `run-vm.sh` are
  marked UNVERIFIED. Check those first if the script misbehaves on a Mac.
- U-Boot was tried as the arm64 guest firmware and rejected: it loads the boot
  chain but hands the kernel a device tree with no disk buses, so the root file
  system never appears. A real UEFI implementation (AAVMF, or UTM's own) is the
  supported path.

</details>
