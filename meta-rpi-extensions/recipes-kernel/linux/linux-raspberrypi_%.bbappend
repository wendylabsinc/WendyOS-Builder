FILESEXTRAPATHS:prepend := "${THISDIR}/linux-raspberrypi:"

require ${@'recipes-kernel/linux/game-controller.inc' if d.getVar('WENDYOS_GAME_CONTROLLER') == '1' else ''}

# Add container support kernel config when WENDYOS_CONTAINER_RUNTIME is enabled
SRC_URI:append:rpi = "${@' file://container.cfg' if d.getVar('WENDYOS_CONTAINER_RUNTIME') == '1' else ''}"
# The RPi DTBs disable the memory controller; OTA can only fix it in the kernel
SRC_URI:append:rpi = "${@' file://0005-cgroup-ignore-cgroup_disable-memory.patch' if d.getVar('WENDYOS_CONTAINER_RUNTIME') == '1' else ''}"

# Add USB gadget kernel config when WENDYOS_USB_GADGET is enabled
SRC_URI:append:rpi = "${@' file://usb-gadget.cfg' if d.getVar('WENDYOS_USB_GADGET') == '1' else ''}"
# Pi 4: a usable CMA pool when the DT reservation fails (see cma-fallback.cfg)
SRC_URI:append:raspberrypi4-64 = " file://cma-fallback.cfg"
SRC_URI += "file://0001-dwc2-force-g_dma-false-for-BCM2712-in-peripheral-mod.patch"
SRC_URI += "file://0002-bluetooth-l2cap-release-ident-for-le-credits.patch"
SRC_URI += "file://0003-bluetooth-preserve-legacy-advertising-on-central-connect.patch"

# Driver add-ons: the kernel prerequisites (sysext/module-sign fragments plus module
# signing). Isolated so the kernel is untouched on boards that ship no add-ons. The
# file is board-neutral and lives in the wendyos layer, which is on BBPATH, so any
# other board's kernel bbappend enables the same thing with this one line.
require ${@'recipes-kernel/linux/driver-extensions.inc' if d.getVar('WENDYOS_DRIVER_EXTENSIONS') == '1' else ''}

require recipes-kernel/linux/mesh-local.inc
require recipes-kernel/linux/mesh-internet.inc
require recipes-kernel/linux/cve-2026-98432.inc

# Config changes alter exported kernel symbols. Give kernels and driver add-ons
# a new release key so an old sysext cannot masquerade as a matching build.
KERNEL_LOCALVERSION:append = "-wendy-mesh2"

# Retire the actual failed pending LE connection, including a second queued dial.
require recipes-kernel/linux/bluetooth-le-pending.inc

# Keep legacy active scans from re-enabling expired adverts or retaining stale RPA state.
SRC_URI += "file://0004-bluetooth-legacy-active-scan-retain-expiry.patch"

# Keep the serial Bluetooth transport alive until HCI and UART work drain.
# Apply the unregister fix and its follow-ups together.
SRC_URI += "file://0006-bluetooth-serdev-unregister.patch"
SRC_URI += "file://0007-bluetooth-serdev-flush.patch"
SRC_URI += "file://0008-bluetooth-serdev-close.patch"
SRC_URI += "file://0009-bluetooth-serdev-drain.patch"
