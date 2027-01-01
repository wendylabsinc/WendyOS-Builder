SUMMARY = "Systemd mount units for state that must survive an A/B OTA swap"
DESCRIPTION = "Bind mounts state that must outlive an A/B OTA swap from the /data \
partition instead of the small A/B rootfs: /var/lib/wendy for persistent app volumes \
(created under /var/lib/wendy/volumes by the agent), /var/lib/bluetooth for BlueZ \
pairing state, which the device would otherwise forget on every update, \
/var/lib/NetworkManager for NetworkManager's state, such as its key and the DHCP leases, \
and /var/lib/systemd/rfkill for the radio switch state."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

inherit systemd

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI = " \
    file://var-lib-wendy.mount \
    file://var-lib-bluetooth.mount \
    file://var-lib-NetworkManager.mount \
    file://var-lib-systemd-rfkill.mount \
    file://wendyos-bluetooth-state.service \
    file://bluetooth-persist-state.conf \
    "
S = "${UNPACKDIR}"

SYSTEMD_SERVICE:${PN} = " \
    var-lib-wendy.mount \
    var-lib-bluetooth.mount \
    var-lib-NetworkManager.mount \
    var-lib-systemd-rfkill.mount \
    wendyos-bluetooth-state.service \
    "
SYSTEMD_AUTO_ENABLE = "enable"

do_install() {
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/var-lib-wendy.mount ${D}${systemd_system_unitdir}/var-lib-wendy.mount
    install -m 0644 ${UNPACKDIR}/var-lib-bluetooth.mount ${D}${systemd_system_unitdir}/var-lib-bluetooth.mount
    install -m 0644 ${UNPACKDIR}/var-lib-NetworkManager.mount ${D}${systemd_system_unitdir}/var-lib-NetworkManager.mount
    install -m 0644 ${UNPACKDIR}/var-lib-systemd-rfkill.mount ${D}${systemd_system_unitdir}/var-lib-systemd-rfkill.mount
    install -m 0644 ${UNPACKDIR}/wendyos-bluetooth-state.service \
        ${D}${systemd_system_unitdir}/wendyos-bluetooth-state.service

    # Drop-in rather than a bbappend on bluez5: the ordering requirement comes
    # from this recipe's mount unit, so it belongs with it.
    install -d ${D}${systemd_system_unitdir}/bluetooth.service.d
    install -m 0644 ${UNPACKDIR}/bluetooth-persist-state.conf \
        ${D}${systemd_system_unitdir}/bluetooth.service.d/persist-state.conf

    # The mounts need their mount points in the image: systemd cannot create them
    # on a read-only root. bluetooth.service wants its state folder with mode 0700
    # (StateDirectoryMode=). The mount point /var/lib/NetworkManager comes with
    # NetworkManager's own package, and the build check check_mount_points stops a
    # build without it. No package ships /var/lib/systemd/rfkill, and
    # systemd-rfkill.service wants it with mode 0755.
    install -d -m 0755 ${D}${localstatedir}/lib/wendy
    install -d -m 0700 ${D}${localstatedir}/lib/bluetooth
    install -d -m 0755 ${D}${localstatedir}/lib/systemd/rfkill
}

FILES:${PN} += " \
    ${systemd_system_unitdir}/var-lib-wendy.mount \
    ${systemd_system_unitdir}/var-lib-bluetooth.mount \
    ${systemd_system_unitdir}/var-lib-NetworkManager.mount \
    ${systemd_system_unitdir}/var-lib-systemd-rfkill.mount \
    ${systemd_system_unitdir}/wendyos-bluetooth-state.service \
    ${systemd_system_unitdir}/bluetooth.service.d/persist-state.conf \
    ${localstatedir}/lib/wendy \
    ${localstatedir}/lib/bluetooth \
    ${localstatedir}/lib/systemd/rfkill \
    "

RDEPENDS:${PN} = "systemd"
