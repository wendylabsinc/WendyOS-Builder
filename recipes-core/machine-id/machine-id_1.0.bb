SUMMARY = "Keep one machine ID per device on /config"
DESCRIPTION = "Stores systemd's machine ID on the /config partition and hands it \
    back at every later boot, so the ID survives A/B updates. A service in the \
    running system writes the running ID to /config when no valid one is there. \
    A step in the initramfs, in a package of its own, reads the stored ID and \
    writes it to /run/machine-id before systemd starts."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://machineid \
    file://machine-id.sh \
    file://machine-id.service \
    "

S = "${UNPACKDIR}"

inherit systemd

SYSTEMD_SERVICE:${PN} = "machine-id.service"

# The name of the file on /config, for the initramfs step and the service.
MACHINE_ID_FILE = "machine-id"

do_install() {
    # initramfs-framework runs the modules in name order: after the root is
    # mounted (90-rootfs) and before /run moves into it (99-finish).
    install -d ${D}/init.d
    install -m 0755 ${UNPACKDIR}/machineid ${D}/init.d/95-machineid

    install -d ${D}${sbindir}
    install -m 0755 ${UNPACKDIR}/machine-id.sh ${D}${sbindir}/machine-id.sh

    for script in ${D}/init.d/95-machineid ${D}${sbindir}/machine-id.sh; do
        sed -i -e "s#@@MACHINE_ID_FILE@@#${MACHINE_ID_FILE}#g" $script
        if grep -q '@@' $script; then
            bbfatal "unsubstituted @@ token left in $script"
        fi
    done

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/machine-id.service ${D}${systemd_system_unitdir}/machine-id.service
}

PACKAGE_BEFORE_PN = "${PN}-initramfs"

FILES:${PN} = " \
    ${sbindir}/machine-id.sh \
    ${systemd_system_unitdir}/machine-id.service \
    "

SUMMARY:${PN}-initramfs = "initramfs step that hands the stored machine ID to systemd"
FILES:${PN}-initramfs = "/init.d/95-machineid"

RDEPENDS:${PN} = "coreutils util-linux-mountpoint"

# Never initramfs-framework-base: it ships /init, and so does tegra-minimal-init
# in Jetson's initramfs, which installs this package too.
RDEPENDS:${PN}-initramfs = "${VIRTUAL-RUNTIME_base-utils}"
