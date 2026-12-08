# systemd skips a mount point that is already mounted, so the options that /init passes
# are the ones the booted system keeps. They must equal systemd's own mount table
# (src/shared/mount-setup.c). Compare them with it again when systemd is upgraded.
# On /dev the kernel ignores mode and size: a mount of devtmpfs takes the mount the kernel
# already has. Both stay in the patch so the line equals the table.
FILESEXTRAPATHS:prepend := "${THISDIR}/initramfs-framework:"
SRC_URI:append = " file://0001-init-mount-options.patch"

do_install:append() {
    # A patch dropped from SRC_URI would install oe-core's own script without any error.
    if ! grep -qF 'mount -t tmpfs -o mode=0755,nosuid,nodev,strictatime,size=20%,nr_inodes=800k tmpfs /run' ${D}/init; then
        bbfatal "0001-init-mount-options.patch is not applied: /init would mount /run without options"
    fi
}
