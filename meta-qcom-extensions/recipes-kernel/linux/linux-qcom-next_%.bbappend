# WendyOS kernel deltas for the Dragonwing boards.
#
# USB configuration and board-scoped networking fixes. Other requirements are
# already in meta-qcom's defconfig: the container prerequisites (namespaces, cgroups,
# overlayfs, veth, bridge, netfilter masquerade, seccomp, BPF) are all present,
# and root-mount critical drivers (SCSI_UFSHCD, SCSI_UFS_QCOM, BLK_DEV_SD,
# EXT4_FS, EFI_PARTITION) are built in, so no fragment is needed for those.
FILESEXTRAPATHS:prepend := "${THISDIR}/${PN}:"

require ${@'recipes-kernel/linux/game-controller.inc' if d.getVar('WENDYOS_GAME_CONTROLLER') == '1' else ''}
require ${@'recipes-kernel/linux/driver-extensions.inc' if d.getVar('WENDYOS_DRIVER_EXTENSIONS') == '1' else ''}

SRC_URI:append = "${@' file://usb-gadget.cfg' if d.getVar('WENDYOS_USB_GADGET') == '1' else ''}"

# Each board's OTG connector node already declares its gpios and vbus-supply;
# only the driver is missing. This fragment alone gets you no host port, though:
# with WENDYOS_USB_GADGET = "0" nothing forces the dwc3 glue built in.
SRC_URI:append:qcom-wendyos = " file://usb-conn-gpio.cfg"

# monaco-only: the refgen supply its USB2 HS PHY needs, and the board wiring the
# patch fixes up.
SRC_URI:append:iq-8275-evk = " \
    file://usb-refgen.cfg \
    file://0001-arm64-dts-monaco-evk-usb-fixups.patch \
    "

# The QCA8081 switches its host interface with copper speed: phylink must offer
# both serial modes or a sub-2.5G partner never links, and must see a failed
# SerDes reconfiguration rather than a false link-up.
SRC_URI:append:qcom-wendyos = " file://0002-net-stmmac-qcom-ethqos-advertise-serdes-interfaces.patch file://0003-net-stmmac-propagate-platform-mac-finish-errors.patch"

# A remote whose QRTR HELLO beats ours is never told about our services, so the
# UNO Q modem waits for rmtfs until its watchdog fires. Upstream since v7.4.
SRC_URI:append:qcom-wendyos = " file://0009-net-qrtr-announce-local-services-again-once-our-HELLO-is-sent.patch"

require recipes-kernel/linux/yama.inc
require recipes-kernel/linux/mesh-local.inc
require recipes-kernel/linux/mesh-internet.inc
require recipes-kernel/linux/cve-2026-98432.inc
require recipes-kernel/linux/bluetooth-serdev.inc

# Crash logs must not go to UEFI variables (see efi-pstore-off.cfg).
SRC_URI:append:qcom-wendyos = " file://efi-pstore-off.cfg"

# Remote SensorLink camera and microphone endpoints need local loopback drivers.
SRC_URI:append:qcom-wendyos = " file://sensor-loopback.cfg"

# Serial adapters and other devices plugged into a host port need their drivers.
SRC_URI:append:qcom-wendyos = " file://usb-peripherals.cfg"

# Restart after a kernel panic (see panic.cfg)
SRC_URI:append:qcom-wendyos = " file://panic.cfg"

# Native Intel Wi-Fi 7 support for either card fitted to the EVK's M.2 Key-E
# slot. Keep the existing ath11k stack: no out-of-tree wireless replacement is
# needed on this kernel. Uno Q also uses qcom-wendyos, so scope this to the EVKs.
SRC_URI:append:iq-8275-evk-wendyos = " file://intel-be200.cfg file://0006-iwlwifi-mld-advertise-secure-nan.patch file://0007-iwlwifi-mld-update-nan-cluster.patch"
SRC_URI:append:iq-9075-evk-wendyos = " file://intel-be200.cfg file://0006-iwlwifi-mld-advertise-secure-nan.patch file://0007-iwlwifi-mld-update-nan-cluster.patch"

# NAN on the BE202, which both EVKs use: attach peer stations to newly active
# links before configuring rate control, clear NAN group keys before removing
# their stations, install a peer's schedule before its rates, and resend rates
# only when their inputs change.
SRC_URI:append:iq-8275-evk-wendyos = " file://0010-iwlwifi-mld-configure-tlc-after-nan-station-attach.patch file://0011-iwlwifi-mld-remove-nan-keys-before-stations.patch"
SRC_URI:append:iq-9075-evk-wendyos = " file://0010-iwlwifi-mld-configure-tlc-after-nan-station-attach.patch file://0011-iwlwifi-mld-remove-nan-keys-before-stations.patch"
SRC_URI:append:iq-8275-evk-wendyos = " file://0012-iwlwifi-mld-set-nan-peer-schedule-before-tlc.patch file://0013-wifi-preserve-nan-peer-rates-on-slot-updates.patch"
SRC_URI:append:iq-9075-evk-wendyos = " file://0012-iwlwifi-mld-set-nan-peer-schedule-before-tlc.patch file://0013-wifi-preserve-nan-peer-rates-on-slot-updates.patch"
# IQ9 only: a workaround whose cause is unknown, measured only on IQ9.
SRC_URI:append:iq-9075-evk-wendyos = " file://0014-iwlwifi-mld-order-NAN-TLC-by-width.patch"
# A NAN link has no BSS channel: size its A-MSDUs without warning on each update.
SRC_URI:append:iq-8275-evk-wendyos = " file://0015-iwlwifi-mld-size-NAN-aggregates-for-scheduled-PHYs.patch"
SRC_URI:append:iq-9075-evk-wendyos = " file://0015-iwlwifi-mld-size-NAN-aggregates-for-scheduled-PHYs.patch"
# arm64 could read stale RX descriptors ("Invalid rxb from HW") and restart the firmware.
SRC_URI:append:iq-8275-evk-wendyos = " file://0016-iwlwifi-pcie-order-RX-reads-after-the-write-pointer.patch"
SRC_URI:append:iq-9075-evk-wendyos = " file://0016-iwlwifi-pcie-order-RX-reads-after-the-write-pointer.patch"
# Tell user space when the firmware fails a deferred NAN schedule update.
SRC_URI:append:iq-8275-evk-wendyos = " file://0017-iwlwifi-mld-report-failed-deferred-NAN-schedule-updates.patch"
SRC_URI:append:iq-9075-evk-wendyos = " file://0017-iwlwifi-mld-report-failed-deferred-NAN-schedule-updates.patch"

# IQ8's M.2 Bluetooth USB path needs the internal hub selected and enabled;
# the external USB1 host connector also needs its Type-C controller and VBUS.
SRC_URI:append:iq-8275-evk-wendyos = " file://0005-arm64-dts-monaco-evk-enable-m2-usb-bluetooth.patch file://0008-arm64-dts-monaco-evk-enable-usb1-host-port.patch"

python __anonymous() {
    if d.getVar('MACHINE') in ('iq-8275-evk-wendyos', 'iq-9075-evk-wendyos'):
        d.appendVarFlag('do_configure', 'postfuncs', ' wendyos_check_intel_be200')
}

wendyos_check_intel_be200() {
    config="${B}/.config"
    [ -f "$config" ] || bbfatal "Intel BE200/BE202: no resolved kernel config at $config"
    for symbol in CONFIG_IWLWIFI CONFIG_IWLMLD CONFIG_BT_HCIBTUSB CONFIG_BT_INTEL; do
        grep -q "^$symbol=m$" "$config" || \
            bbfatal "Intel BE200/BE202: $symbol must be modular for ${MACHINE}"
    done
}

python __anonymous() {
    if 'qcom-wendyos' in (d.getVar('MACHINEOVERRIDES') or '').split(':'):
        d.appendVarFlag('do_configure', 'postfuncs', ' wendyos_check_sensor_loopback')
        d.appendVarFlag('do_configure', 'postfuncs', ' wendyos_check_usb_peripherals')
}

wendyos_check_sensor_loopback() {
    config="${B}/.config"
    [ -f "$config" ] || bbfatal "SensorLink loopback: no resolved kernel config at $config"
    for symbol in CONFIG_VIDEO_DEV; do
        grep -Eq "^$symbol=(y|m)$" "$config" || \
            bbfatal "SensorLink loopback: $symbol is disabled for ${MACHINE}"
    done
    # Match the required module package and the agent's on-demand modprobe.
    grep -q '^CONFIG_SND_ALOOP=m$' "$config" || \
        bbfatal "SensorLink loopback: CONFIG_SND_ALOOP must be modular for ${MACHINE}"
}

wendyos_check_usb_peripherals() {
    config="${B}/.config"
    [ -f "$config" ] || bbfatal "USB peripherals: no resolved kernel config at $config"
    # An empty list would walk the loop below without checking anything.
    set -- ${WENDYOS_QCOM_USB_PERIPHERAL_MODULES}
    [ $# -gt 0 ] || bbfatal "USB peripherals: the driver list is empty"
    for entry in ${WENDYOS_QCOM_USB_PERIPHERAL_MODULES}; do
        symbol="${entry%%:*}"
        # The image installs each driver's package, and only a module emits one.
        grep -q "^$symbol=m$" "$config" || \
            bbfatal "USB peripherals: $symbol must be modular for ${MACHINE}"
    done
}

# SocketCAN, shared with the other kernel bbappends. Off on Qualcomm boards
# (see qcom-distro.inc).
require ${@'recipes-kernel/linux/can.inc' if d.getVar('WENDYOS_CAN') == '1' else ''}
