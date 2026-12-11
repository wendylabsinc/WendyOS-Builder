# x86 base-files extensions.
# Included conditionally from base-files_%.bbappend — safe for non-x86 machines.

SRC_URI:append = " \
    file://x86-wendy-fstab \
    "

# x86 uses the wendyos-update A/B layout (two rootfs slots): the stock wic fstab
# update is disabled (WIC_CREATE_EXTRA_ARGS = "--no-fstab-update") because a baked
# "/" entry would be wrong on the other slot. Install our A/B fstab instead — no
# "/" entry (GRUB names the slot on the kernel command line, root=PARTLABEL= in
# grubAB.cfg, and the initramfs mounts it, or the kernel when it carries no
# initramfs), /boot stays mounted so the grubenv connector can edit
# EFI/BOOT/grubenv, /boot is referenced by the /dev/wendyos/boot link, /config by
# the /dev/wendyos/config link and /data by the /dev/wendyos/data alias, so there
# is nothing to substitute.
#
# Installed unconditionally for x86 (the generic x86 board is being converted to
# A/B). It does not depend on WENDYOS_OTA, so it is correct both in Phase 1
# (OTA=none, layout only) and Phase 2 (OTA=wendy, agent wired).
do_install:append() {
    install -m 0644 ${UNPACKDIR}/x86-wendy-fstab ${D}${sysconfdir}/fstab
}
