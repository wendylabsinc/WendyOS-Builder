# Intel BE202 Wi-Fi and Bluetooth driver add-on

This package supports Intel BE202 on Jetson and Raspberry Pi 5, and targets
BE200/BE202 on Dragonwing IQ8/IQ9. On Jetson it also drives the Intel AX210
(`8086:2725`), which has not been hardware-tested with this package yet.
Dragonwing hardware validation covers IQ8 with
BE202; BE200 and IQ9 remain untested. IQ packages supply native modules and
selected firmware from the matching kernel devkit. Jetson/Pi packages use the Intel backport pinned
in `driver.json` and replace the kernel's cfg80211/mac80211 stack; Bluetooth uses
their base `btusb`/`btintel` modules with firmware from the package.

## Installation

WendyOS images for the boards this README covers bundle the add-on, so there is
no install step: it loads when a BE202 is present, or on Jetson an AX210.
`wendy device drivers remove intel-be202` turns the bundled copy off, and
`wendy device drivers install intel-be202` turns it back on. A removal is kept
across reboots and OS updates, but a reflash brings the bundled driver back.

On an image that does not bundle it, use a WendyOS image with driver add-on
support and a published add-on matching its kernel. With the BE202 fitted and
wired management connected:

```sh
wendy device drivers list --available
wendy device drivers install intel-be202
wendy device wifi list
```

For a draft PR build, add `--pr <number>` to the driver install command after
installing its matching WendyOS PR image. An old image lacking the driver
runtime must be updated first. Future OS updates stage the add-on built for the
target kernel through the existing Wendy driver workflow.

Jetson build targets are AGX Thor developer kit (NVMe), AGX Orin developer kit
(NVMe or eMMC), and Orin Nano developer kit (SD or NVMe). They use a PCIe BE202
or AX210 with its USB Bluetooth function connected.
The same package is built for Raspberry Pi 5 (SD or NVMe boot). The Waveshare
PCIe TO M.2 E KEY HAT+ connects to the Pi 5 PCIe FPC connector; boot from SD
while its single M.2 slot holds the BE202. NVMe boot needs a carrier that
can host both devices. This HAT does not provide native PCIe on a standard Pi 4
Model B, whose PCIe lane is used by its USB 3 controller. A Pi 4 BE202 build
would require different hardware, such as a Compute Module 4 carrier exposing
native PCIe. A USB-attached Wi-Fi adapter does not satisfy the PCI hardware match.

The BE202's Bluetooth function needs a separate USB 2.0 connection from the M.2
socket. A PCIe-only HAT can provide Wi-Fi but cannot expose BE202 Bluetooth.
The Thor package applies a PCIe No-Snoop workaround limited to Intel `8086:272b`
behind NVIDIA root port `10de:22d8`.

## Dragonwing IQ8/IQ9

The IQ package installs native `iwlwifi`, `iwlmld`, `btusb` and `btintel` modules
and their dependencies without replacing cfg80211/mac80211. Its Wi-Fi firmware
and PNVM are fetched and hash-checked from the manifest's pinned linux-firmware
commit. IQ8 ships and loads c106. IQ9 ships c107 and c106, and the driver loads
c107; c106 is used only if c107 is missing or fails to parse, not after a
firmware crash. Known issue: on IQ9, c107 asserted twice (0x4100,
`ADVANCED_SYSASSERT`) during live Wi-Fi Aware schedule changes. The driver
restarted the firmware in about 1.2 s, which drops the data paths until they
form again. The cause is open; the iwlwifi error table and devcoredump from
such an assert are needed to report it to Intel. The shared BE200/BE202 Bluetooth firmware pair,
`intel/ibt-0291-0291.sfi` and `.ddc`, comes from the image's pinned recipe.
The IQ packages omit AX210/AX211 firmware and make no support claim for those cards.
The broad Intel firmware bundles stay out of the base OS.
The manifest's `variants_by_device` selects these build inputs; both the build
and pack steps require a device identity matching the devkit. The IQ kernel
backports the secure-NAN capability and cluster notification fixes needed by
`wendyos-nan` and the Wendy Net NAN carrier; it does not replace cfg80211/mac80211.
Carrier use also requires a compatible agent; see the validation notes below.

Both EVKs route M.2 Bluetooth through an internal USB hub. IQ8's base image
configures that hub and moves its Wendy USB gadget to USB2 (micro-USB); USB0
remains the recovery port. IQ9 uses its separate host controller and retains its
gadget selection. See [IQ8/IQ9 validation and wiring](../../docs/dragonwing-intel-wifi.md).

## Jetson/Pi firmware and activation

The firmware payload is fetched from the official linux-firmware repository and
verified by SHA-256. The driver loads Wi-Fi firmware c107; c106 is used only if
c107 is missing or fails to parse. The PNVM is retained for compatibility.

The Bluetooth payload is the `ibt-0291-0291` pair requested by the BE202's
`8087:0038` USB function on the AGX Thor developer kit. Verify the same USB
identity and firmware request on Orin Nano and each Pi carrier during hardware
testing.
Both firmware notices are included: `LICENCE.iwlwifi_firmware` for Wi-Fi and
`LICENCE.ibt_firmware` for Bluetooth, as identified by upstream `WHENCE`.

For the AX210 the package adds `iwlwifi-ty-a0-gf-a0-89.ucode`, its PNVM and the
`ibt-0041-0041` Bluetooth pair. API 89 is the only one the pinned backport
accepts for this card, so a backport update must move this file with it. The
AX210 runs on `iwlmvm` rather than `iwlmld`, so the backport is built with both;
`iwlwifi` loads the one its card needs. The Thor No-Snoop workaround covers
only `8086:272b`, so an AX210 on AGX Thor may still fail to probe.

On Jetson the add-on activates only when PCI endpoint `8086:272b` (BE200/BE202)
or `8086:2725` (AX210) is present. Because it
replaces the kernel's complete cfg80211/mac80211 stack, activation unloads that
stack in dependent-first order and enters through `iwlmld`; it also reloads
`btusb` after the extension's firmware becomes visible. While the add-on is
active, a Wi-Fi driver from the base kernel, such as a USB Wi-Fi adapter's,
cannot load against the replaced stack; if one is already loaded, activation
is refused. The global
supplicant is restarted after the cfg80211 replacement, and a NetworkManager
profile active before the reload is restored by UUID. Install and upgrade it
with wired management available because activation briefly removes the managed
Wi-Fi interface.

On Pi, the onboard Broadcom `brcmfmac_cyw` and `brcmfmac` modules must unload
before the backported `cfg80211` can replace the kernel's wireless stack. While
the BE202 add-on is active, the onboard Wi-Fi radio is unavailable. A BE202
station connection managed by NetworkManager is restored by its physical PCI
identity, even if its interface name changes during reload or rollback. The saved
station name is preferred on that card; after a rename there must be exactly one
managed station to select. Profiles restricted by `connection.interface-name` or
`match.interface-name` are rejected before unloading, because selecting the new
interface does not override those restrictions. Activation does not modify saved
profiles. Another card of the same model is not a substitute.
NAN, hotspot and other virtual interfaces are left to the software that creates
them. Multiple active station connections on one card are rejected before driver
unload because this mechanism does not recreate virtual stations. An onboard
Wi-Fi connection is intentionally not restored. Keep Ethernet or USB gadget
management connected for installation and removal.

The manifest's `activation_by_device` entry for `raspberry-pi-5` supplies the
complete Pi activation configuration for both SD and NVMe builds. It replaces
the default Jetson configuration rather than inheriting its `wlan0` restoration
or its AX210 match: the Pi package carries the AX210 files but activates only
for a BE200/BE202.
The packager reads the device ID from `devkit.json`; when using an older devkit,
pass `--device raspberry-pi-5` to `pack-sysext.sh` (the driver workflow does this
automatically). Missing device identity is an error when overrides are present.

The package uses WendyOS's existing NetworkManager and wpa_supplicant. It does
not change either userspace package or configure Wi-Fi Aware, internet sharing,
or mesh routing. The backported kernel has NAN capabilities, but using those
requires separate userspace integration.

Do not co-install another add-on replacing cfg80211/mac80211 (including the lab
`intel-be202-nan` package). Replacement unloads are never forced; if a module is
busy, activation reports failure and a reboot may be needed. Driver removal
also requires a reboot when the stack is in use.
