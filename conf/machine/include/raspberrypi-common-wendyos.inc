# Common WendyOS settings for all 64-bit RPi machines (RPi3/4/5).
# Required after the upstream raspberrypiN-64.conf include in each
# machine conf so machine-specific overrides come last where needed.

# The wendy A/B wks layouts handle the disk image; rpi-sdimg from
# meta-raspberrypi would compete. Tegra/UEFI types don't apply.
IMAGE_FSTYPES:remove = "tegraflash dataimg uefiimg uefiimg.bmap uefiimg.bz2 rpi-sdimg"

# The flashable wic of the A/B layout. Each machine conf names its WKS_FILE.
# Only the product image gets the wic. On a Pi the wic waits for the kernel,
# and the kernel waits for the initramfs image, so a wic of the initramfs image
# would wait for itself.
IMAGE_FSTYPES:append:pn-wendyos-image = " wic"

# The initramfs is built into the kernel. The boot script loads the kernel from
# the chosen A/B slot's own /boot, and an update never rewrites the boot script
# on the boot partition, so the initramfs must travel inside that kernel file.
# install_bundled_kernel in recipes-core/images/wendyos-image.bb puts the
# combined kernel into /boot.
INITRAMFS_IMAGE ?= "wendyos-initramfs"
INITRAMFS_IMAGE_BUNDLE ?= "1"

LICENSE_FLAGS_ACCEPTED += "synaptics-killswitch"

# All RPi machines run the wendyos-update OTA stack (the wendyos.conf
# default); the A/B disk layout comes from the per-machine rpi-wendy-ab*.wks
# (config partition before /data, /data last so it can grow to fill the
# medium on first boot via wendyos-data.service). The FAT32 "config" partition is
# seeded by `wendy os install` with first-boot provisioning; wendy-agent
# consumes and erases the seed files (configpartition.Apply) but the
# partition itself persists as a re-seed/recovery channel.

# U-Boot provides the A/B slot selection (the boot.scr boot script).
WENDYOS_RPI_UBOOT ?= "1"
RPI_USE_U_BOOT = "${@'1' if d.getVar('WENDYOS_RPI_UBOOT') == '1' else '0'}"

# The most memory the kernel may need after U-Boot loads it, in bytes. U-Boot
# loads the kernel at 0x00080000 and moves it to the next 2 MiB boundary,
# 0x00200000. The next buffer starts at 0x05400000 (scriptaddr in U-Boot's
# board/raspberrypi/rpi/rpi.env), so the kernel may need at most the space
# between the two. An update never rewrites the boot partition, so a device
# keeps the U-Boot it was flashed with. A newer U-Boot cannot raise this limit
# for devices already flashed.
WENDYOS_KERNEL_MEM_MAX ?= "${@'0x05200000' if d.getVar('WENDYOS_RPI_UBOOT') == '1' else ''}"

# No UEFI capsule on RPi (the A/B swap covers the rootfs; RPi firmware blobs
# ride in the boot FAT).
WENDYOS_UPDATE_BOOTLOADER ?= "0"
WENDYOS_EFI_DEBUG ?= "0"
# Persistent journal can be turned on once /data is verified to be mounted
# correctly; default off for now to preserve existing behavior.
WENDYOS_PERSIST_JOURNAL_LOGS ?= "0"
WENDYOS_MDNS_INTERFACES ?= ""
WENDYOS_DEBUG ?= "0"

# RPi boot config (consumed by rpi-config_%.bbappend)
ENABLE_UART = "1"
ENABLE_DWC2_PERIPHERAL = "${@oe.utils.ifelse(d.getVar('WENDYOS_USB_GADGET') == '1', '1', '0')}"
DISABLE_RPI_BOOT_LOGO = "1"
DISABLE_SPLASH = "1"
DISABLE_OVERSCAN = "1"

SERIAL_CONSOLES_CHECK = ""
EXTRADEPS = ""
