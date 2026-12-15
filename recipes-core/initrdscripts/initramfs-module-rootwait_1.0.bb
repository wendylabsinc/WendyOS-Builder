SUMMARY = "initramfs support for finding the root partition on the boot disk"
DESCRIPTION = "An initramfs-framework module that runs before the root module. \
    It finds the root partition named by root= and gives its device path to \
    the root module. It reads /sys and the EFI variable in which GRUB reports \
    the partition it was loaded from. With that report it takes only a \
    candidate on the disk that holds the reported partition. Without it, it \
    takes a candidate only when it is the only one, after a short wait. When \
    several candidates, or several disks with the reported partition, are seen \
    at the same time, it takes none. A root= given as a device path (/dev/...) \
    is waited for and taken as it is, with no boot disk lookup. When no root \
    can be taken, or the root has no init program, the device reboots."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://rootwait"

S = "${UNPACKDIR}"

inherit allarch

do_install() {
    install -d ${D}/init.d
    install -m 0755 ${S}/rootwait ${D}/init.d/80-rootwait
}

FILES:${PN} = "/init.d/80-rootwait"

# The root module mounts the device this module finds.
RDEPENDS:${PN} = "initramfs-framework-base initramfs-module-rootfs ${VIRTUAL-RUNTIME_base-utils}"
