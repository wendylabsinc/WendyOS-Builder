SUMMARY = "Intel BE200/BE202 Wi-Fi and Bluetooth add-on, bundled in the image"
DESCRIPTION = "Builds the intel-be202 driver add-on from drivers/intel-be202 and \
installs it dormant: it is merged at boot only when the card is present."

# Licence names as linux-firmware uses them for the same files.
LICENSE = "GPL-2.0-only AND LicenseRef-Firmware-iwlwifi-firmware AND LicenseRef-Firmware-ibt-firmware"
# The class sets these to the files driver.json pins. Each NO_GENERIC_LICENSE path must
# match its LIC_FILES_CHKSUM entry exactly.
WENDYOS_BUILTIN_LICENCE[IWLWIFI_LICENCE] = "LICENCE.iwlwifi_firmware"
WENDYOS_BUILTIN_LICENCE[IBT_LICENCE] = "LICENCE.ibt_firmware"
LIC_FILES_CHKSUM = " \
    file://COPYING;md5=6bc538ed5bd9a7fc9398086aedcd7e46 \
    file://${IWLWIFI_LICENCE};md5=2ce6786e0fc11ac6e36b54bb9b799f1b \
    file://${IBT_LICENCE};md5=fdbee1ddfe0fb7ab0b2fcd6b454a366b \
    "
# Native modules (IQ8/IQ9) build no source tree. The Bluetooth licence they ship is
# linux-firmware's; the pinned copy is checksummed as do_create_spdx may lack a sysroot.
LIC_FILES_CHKSUM:builtin-kernel-modules = " \
    file://${COMMON_LICENSE_DIR}/GPL-2.0-only;md5=801f80980d171dd6425610833a22dbe6 \
    file://${IWLWIFI_LICENCE};md5=2ce6786e0fc11ac6e36b54bb9b799f1b \
    file://${IBT_LICENCE};md5=fdbee1ddfe0fb7ab0b2fcd6b454a366b \
    "
NO_GENERIC_LICENSE[Firmware-iwlwifi-firmware] = "${IWLWIFI_LICENCE}"
NO_GENERIC_LICENSE[Firmware-ibt-firmware] = "${IBT_LICENCE}"

WENDYOS_BUILTIN_DRIVER = "intel-be202"
WENDYOS_DRIVERS_DIR := "${THISDIR}/../../drivers"
inherit wendyos-builtin-driver
