# Every Jetson: mount the root from the disk UEFI booted (BootCurrent), not only from the
# build-time TNSPEC_BOOTDEV disk, and never slot A's APP while the firmware runs slot B.
FILESEXTRAPATHS:prepend := "${THISDIR}/tegra-minimal-init:"
SRC_URI:append:tegra = " \
    file://0001-init-reboot.patch \
    file://0002-preboot-find-root.patch \
    file://wendyos-find-root.sh \
    file://platform-pre-switchroot \
    "

# platform-pre-switchroot runs /init.d/95-machineid from this package.
RDEPENDS:${PN}:append:tegra = " machine-id-initramfs"

do_install:append:tegra() {
    # Only a whole disk, as meta-tegra derives it: a partition here silently drops the bootdrive fallback.
    case "${TEGRA_MINIMAL_INIT_BOOTDRIVE}" in
        "" | /dev/mmcblk[0-9] | /dev/mmcblk[0-9][0-9] | /dev/nvme[0-9]n[0-9] | /dev/nvme[0-9]n[0-9][0-9] | /dev/sd[a-z]) ;;
        *) bbfatal "TEGRA_MINIMAL_INIT_BOOTDRIVE must be empty or a whole disk such as /dev/nvme0n1" ;;
    esac

    # A patch dropped from SRC_URI would install meta-tegra's own script without any error.
    if ! grep -q 'RootfsRedundancyLevel' ${D}/init; then
        bbfatal "0001-init-reboot.patch is not applied: /init does not reboot on a failed root mount"
    fi

    # 0001 needs two meta-tegra lines that it does not change, so a change to them applies cleanly.
    if ! grep -q 'mount -t efivarfs' ${D}/init; then
        bbfatal "/init no longer mounts efivarfs: 0001-init-reboot.patch reads RootfsRedundancyLevel from it"
    fi

    if ! grep -qF '. /etc/platform-preboot' ${D}/init; then
        bbfatal "/init no longer runs /etc/platform-preboot: the root lookup of 0002-preboot-find-root.patch is skipped"
    fi

    if ! grep -qF '. /etc/platform-pre-switchroot' ${D}/init; then
        bbfatal "/init no longer runs /etc/platform-pre-switchroot: the stored machine ID is not handed to systemd"
    fi

    if ! grep -q '@@FINDROOT@@' ${D}${sysconfdir}/platform-preboot; then
        bbfatal "0002-preboot-find-root.patch is not applied: platform-preboot does not call wendyos-find-root"
    fi

    sed -i -e "s#@@FINDROOT@@#${base_sbindir}/wendyos-find-root#g" ${D}${sysconfdir}/platform-preboot
    if grep -q '@@' ${D}${sysconfdir}/platform-preboot; then
        bbfatal "unsubstituted @@ token left in platform-preboot"
    fi

    install -m 0644 ${UNPACKDIR}/platform-pre-switchroot ${D}${sysconfdir}/platform-pre-switchroot

    if [ -z "${WENDYOS_RUN_MOUNT_OPTS}" ]; then
        bbfatal "WENDYOS_RUN_MOUNT_OPTS is empty; conf/distro/wendyos.conf sets it"
    fi

    sed -i -e 's|@WENDYOS_RUN_MOUNT_OPTS@|${WENDYOS_RUN_MOUNT_OPTS}|g' ${D}${sysconfdir}/platform-pre-switchroot
    if grep -q '@[A-Z_]*@' ${D}${sysconfdir}/platform-pre-switchroot; then
        bbfatal "platform-pre-switchroot still has an unsubstituted placeholder"
    fi

    install -d ${D}${base_sbindir}
    install -m 0755 ${UNPACKDIR}/wendyos-find-root.sh ${D}${base_sbindir}/wendyos-find-root
}
