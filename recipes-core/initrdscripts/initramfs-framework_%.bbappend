# systemd skips a mount point that is already mounted, so the options that /init passes
# are the ones the booted system keeps. They must equal systemd's own mount table
# (src/shared/mount-setup.c). Compare them with it again when systemd is upgraded.
# The options for /proc, /sys and /dev are in the patch. The ones for /run come from
# WENDYOS_RUN_MOUNT_OPTS, which Jetson's initramfs also uses.
# On /dev the kernel ignores mode and size: a mount of devtmpfs takes the mount the kernel
# already has. Both stay in the patch so the line equals the table.
FILESEXTRAPATHS:prepend := "${THISDIR}/initramfs-framework:"
SRC_URI:append = " file://0001-init-mount-options.patch"

do_install:append() {
    if [ -z "${WENDYOS_RUN_MOUNT_OPTS}" ]; then
        bbfatal "WENDYOS_RUN_MOUNT_OPTS is empty; conf/distro/wendyos.conf sets it"
    fi

    # A patch dropped from SRC_URI would install oe-core's own script without any error.
    if ! grep -qF -e '-o @WENDYOS_RUN_MOUNT_OPTS@ tmpfs /run' ${D}/init; then
        bbfatal "0001-init-mount-options.patch is not applied: /init would mount /run without options"
    fi

    sed -i -e 's|@WENDYOS_RUN_MOUNT_OPTS@|${WENDYOS_RUN_MOUNT_OPTS}|g' ${D}/init
    if grep -q '@[A-Z_]*@' ${D}/init; then
        bbfatal "/init still has an unsubstituted placeholder"
    fi
}
