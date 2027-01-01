SUMMARY = "WendyOS initramfs that mounts the root from the boot disk"
DESCRIPTION = "Small initramfs built into the kernel. It finds the root \
    partition named by root=, on the disk GRUB was loaded from when GRUB \
    reports that disk, mounts it and starts its init program. A root= given as \
    a device path (/dev/...) is waited for and taken as it is, with no boot \
    disk lookup. When that fails, the device reboots. Before init starts, the \
    initramfs hands the machine ID stored on /config to systemd."
LICENSE = "MIT"

# No udev module: initramfs-module-rootwait finds the root from /sys and an EFI
# variable. The udev module would bring systemd's udev and the libraries it
# pulls in.
PACKAGE_INSTALL = "initramfs-framework-base initramfs-module-rootfs initramfs-module-rootwait machine-id-initramfs ${VIRTUAL-RUNTIME_base-utils} base-passwd"

# The MBR table of the Pi 3 has no partition names, so machine-id-initramfs finds
# /config by its label there. busybox blkid cannot print a label alone.
PACKAGE_INSTALL:append:raspberrypi3-64 = " util-linux-blkid"

# Ensure the initramfs only contains the bare minimum
IMAGE_FEATURES = ""
IMAGE_LINGUAS = ""

# Don't allow the initramfs to contain a kernel, as kernel modules will depend
# on the kernel image.
PACKAGE_EXCLUDE = "kernel-image-*"

IMAGE_FSTYPES = "${INITRAMFS_FSTYPES}"
IMAGE_NAME_SUFFIX ?= ""
IMAGE_ROOTFS_SIZE = "8192"
IMAGE_ROOTFS_EXTRA_SPACE = "0"

inherit image
