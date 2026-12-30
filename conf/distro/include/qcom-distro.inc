# Qualcomm-specific distro configuration, shared by every qcom board.

# The Hexagon DSP userspace comes unmodified from meta-qcom's hexagon-dsp-binaries.
# The signed DSP firmware only runs userspace builds it authorises. meta-qcom pins
# each DSP package to the matching linux-firmware version. With WENDYOS_QCOM_NPU on,
# packagegroup-wendyos-qcom makes those packages hard dependencies, so a mismatch
# fails the image build. We used to retarget the build (335bcea) while oe-core's
# linux-firmware lagged behind. That was removed when both reached 20260916. If they
# drift apart again, align the layers or bring the retarget back.

# Host-side USB peripheral drivers, as <kernel symbol>:<package>. A module is only
# installed when named; the kernel bbappend, the image and the test read this list.
WENDYOS_QCOM_USB_PERIPHERAL_MODULES = " \
    CONFIG_USB_ACM:kernel-module-cdc-acm \
    CONFIG_USB_SERIAL_CP210X:kernel-module-cp210x \
    CONFIG_USB_SERIAL_FTDI_SIO:kernel-module-ftdi-sio \
    CONFIG_USB_SERIAL_CH341:kernel-module-ch341 \
    CONFIG_USB_SERIAL_PL2303:kernel-module-pl2303 \
    CONFIG_USB_RTL8152:kernel-module-r8152 \
    CONFIG_SND_USB_AUDIO:kernel-module-snd-usb-audio \
    CONFIG_USB_VIDEO_CLASS:kernel-module-uvcvideo \
    "

# SocketCAN off: no Qualcomm board we ship has an on-board CAN controller Linux
# can drive. Turning it on later is this one line; the kernel side is wired.
WENDYOS_CAN ?= "0"

# Only Image is built, the form GRUB loads from the slot. meta-qcom's defaults
# also ask for Image.gz and vmlinux, which nothing reads. Each leaves a link in
# the slot's /boot whose file is not installed. vmlinux is a kernel debug file
# of several hundred MB: it goes into the flash package, is never written to a
# board, and does not match a kernel that has the initramfs built in.
#
# A plain "=" on purpose. meta-qcom sets both values with "?=" in the machine
# file (qcom-base.inc), which is read before this file, so a "?=" here would
# change nothing and both forms would be built again. The plain "=" also
# overwrites a plain line in local.conf. To get the debug file in a local
# build, write the line there in the strongest form:
#   KERNEL_ALT_IMAGETYPE:forcevariable = "vmlinux"
KERNEL_ALT_IMAGETYPE = ""
KERNEL_IMAGETYPES = "${KERNEL_IMAGETYPE}"

# The initramfs is built into the kernel. GRUB loads the kernel from the chosen
# A/B slot's own /boot, and an update never rewrites the GRUB files on the boot
# partition, so the initramfs must travel inside that kernel file.
# install_bundled_kernel in recipes-core/images/wendyos-image.bb puts the
# combined kernel into /boot.
INITRAMFS_IMAGE ?= "wendyos-initramfs"
INITRAMFS_IMAGE_BUNDLE ?= "1"
