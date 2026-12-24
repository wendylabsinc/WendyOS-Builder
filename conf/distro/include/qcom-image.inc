# Qualcomm Dragonwing image configuration.
# Required from wendyos-image.bb when MACHINEOVERRIDES contains 'qcom-wendyos'.

inherit sensor-loopback-check
inherit native-driver-check
inherit wendyos-links-check

# SensorLink mounts remote cameras and microphones as local V4L2/ALSA devices.
# Hard image requirements apply to every qcom-wendyos target, including boards
# such as Uno Q which select a different hardware packagegroup below.
IMAGE_INSTALL:append = " v4l2loopback kernel-module-snd-aloop"

# Host-side USB peripheral drivers, required the same way. qcom-distro.inc owns
# the list.
IMAGE_INSTALL:append = " ${@' '.join(entry.split(':', 1)[1] for entry in d.getVar('WENDYOS_QCOM_USB_PERIPHERAL_MODULES').split())}"

# wendyos-image.bb pairs these with WENDYOS_USB_GADGET for every board, but both
# live in meta-tegra-extensions. IMAGE_INSTALL resolves at task-scheduling time, so
# an absent package must be removed explicitly or the build fails on it. Neither is
# needed here: the gadget stack is built into the kernel (see usb-gadget.cfg).
IMAGE_INSTALL:remove = " \
    usb-gadget-modules \
    usb-network-tuning \
    "

# The flashable output is the qcomflash package via image_types_qcom. Deliberately
# no wic/WKS_FILE: the layout comes from a partitions.conf compiled by qcom-ptool.

# wendy OTA deltas, gated on WENDYOS_OTA == "wendy".
#  - wendyos-update-config pins the OTA connector to grubenv.
#  - grub-editenv lets that connector edit EFI/BOOT/grubenv from Linux.
#  - Nothing is listed for the /data grow. The flash tool already grew the
#    partition (patch0.xml rewrites the last partition's end LBA from the real
#    disk size), and wendyos-data.service (the data-device recipe, fleet-wide via
#    packagegroup-wendyos-base) re-checks it on every boot and no-ops.
WENDYOS_QCOM_OTA_INSTALL = " \
    wendyos-update-config \
    grub-editenv \
    wendyos-config-setup \
    "

# The DTB must travel with the kernel, inside the rootfs slot. Supplied with none,
# the kernel inherits the one UEFI installs from dtb_a -- the vendor DTB for
# Qualcomm Linux's 6.6 kernel, which lacks the UFS regulator bindings this 7.2
# kernel expects, so the controller never probes and the root partition never
# appears: the initramfs waits 60 seconds for it and then restarts the board.
# In the slot rather than the ESP also keeps an OTA a single-partition write.
IMAGE_INSTALL:append = " kernel-devicetree"

# meta-qcom's kernel builds the Wi-Fi, EEPROM and Ethernet PHY modules but installs
# none of them, and each absence surfaces only as a missing interface. A board
# whose hardware is not an EVK's names its own packagegroup in its machine conf.
WENDYOS_QCOM_BOARD_PACKAGEGROUP ?= "packagegroup-wendyos-qcom"
IMAGE_INSTALL:append = " ${WENDYOS_QCOM_BOARD_PACKAGEGROUP}"
IMAGE_INSTALL:append = "${@' ' + d.getVar('WENDYOS_QCOM_OTA_INSTALL') if d.getVar('WENDYOS_OTA') == 'wendy' else ''}"

# data-mount is KEPT, unlike the wic boards (rpi/x86) which create and label the
# filesystems at image-build time. /data is left out of qcom-wendy-fstab, so
# without this package there is no data.mount at all: systemd-fstab-generator has
# no entry to build one from. Tegra keeps it for the same reason. Putting the
# filesystem on the partition is a separate job, done on every board by
# wendyos-data.service (the data-device recipe).

# /config and /data need mount points in the rootfs to mount onto, and the /data
# bind targets must exist or the binds fail and the agent never starts.
create_wendyos_qcom_dirs() {
    install -d -m 0755 ${IMAGE_ROOTFS}/config
    install -d -m 0755 ${IMAGE_ROOTFS}/data
    install -d -m 0755 ${IMAGE_ROOTFS}/var/lib/wendy
    install -d -m 0755 ${IMAGE_ROOTFS}/var/lib/containerd
}
ROOTFS_POSTPROCESS_COMMAND:append = " create_wendyos_qcom_dirs"

# MACHINE_FEATURES has "efi", so packagegroup-core-boot RDEPENDS ${EFI_PROVIDER}
# (unremovable) and grub-efi drops bootaa64.efi, grub.cfg and a writable grubenv
# into every rootfs slot. /boot is nofail, so an unmounted ESP would leave
# grub-editenv writing a shadow grubenv the bootloader never reads; with no payload
# there, that failure is loud instead. The real ESP is built by wendyos-esp-image.
prune_wendyos_qcom_shadow_esp() {
    rm -rf ${IMAGE_ROOTFS}/boot/EFI
}
ROOTFS_POSTPROCESS_COMMAND:append = " prune_wendyos_qcom_shadow_esp"
