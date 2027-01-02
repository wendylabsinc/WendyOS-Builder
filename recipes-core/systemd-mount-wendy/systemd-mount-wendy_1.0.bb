SUMMARY = "Systemd mount units for state that must survive an A/B OTA swap"
DESCRIPTION = "Bind mounts state that must outlive an A/B OTA swap from the /data \
partition instead of the small A/B rootfs: /var/lib/wendy for persistent app volumes \
(created under /var/lib/wendy/volumes by the agent), /var/lib/bluetooth for BlueZ \
pairing state, which the device would otherwise forget on every update, \
/var/lib/NetworkManager for NetworkManager's state, such as its key and the DHCP leases, \
/var/lib/systemd/rfkill for the radio switch state, /var/lib/nerdctl for the state \
and the named volumes of containers made with nerdctl, /var/lib/alsa for the sound \
settings, and on Jetson boards /var/lib/nvpmodel for the power mode."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

inherit systemd

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

# The source of a new bind is /data plus the real path of the folder, such as
# /data/var/lib/NetworkManager. No other name is made up for it. A bind that
# devices in use already hold keeps its source: after a rollback the other
# slot looks for the folder there.
SRC_URI = " \
    file://var-lib-wendy.mount \
    file://var-lib-bluetooth.mount \
    file://var-lib-NetworkManager.mount \
    file://var-lib-systemd-rfkill.mount \
    file://var-lib-nerdctl.mount \
    file://var-lib-alsa.mount \
    file://wendyos-bluetooth-state.service \
    file://wendyos-alsa-setup.service \
    file://bluetooth-persist-state.conf \
    "

# The bind of the power mode folder of nvpmodel, NVIDIA's program for it. The
# :tegra parts below belong to it. The other boards have no nvpmodel.
SRC_URI:append:tegra = " file://var-lib-nvpmodel.mount"

# The Jetson power mode bind is in Jetson builds only, so the package differs by machine.
PACKAGE_ARCH = "${MACHINE_ARCH}"

S = "${UNPACKDIR}"

SYSTEMD_SERVICE:${PN} = " \
    var-lib-wendy.mount \
    var-lib-bluetooth.mount \
    var-lib-NetworkManager.mount \
    var-lib-systemd-rfkill.mount \
    var-lib-nerdctl.mount \
    var-lib-alsa.mount \
    wendyos-bluetooth-state.service \
    wendyos-alsa-setup.service \
    "
SYSTEMD_SERVICE:${PN}:append:tegra = " var-lib-nvpmodel.mount"
SYSTEMD_AUTO_ENABLE = "enable"

do_install() {
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/var-lib-wendy.mount ${D}${systemd_system_unitdir}/var-lib-wendy.mount
    install -m 0644 ${UNPACKDIR}/var-lib-bluetooth.mount ${D}${systemd_system_unitdir}/var-lib-bluetooth.mount
    install -m 0644 ${UNPACKDIR}/var-lib-NetworkManager.mount ${D}${systemd_system_unitdir}/var-lib-NetworkManager.mount
    install -m 0644 ${UNPACKDIR}/var-lib-systemd-rfkill.mount ${D}${systemd_system_unitdir}/var-lib-systemd-rfkill.mount
    install -m 0644 ${UNPACKDIR}/var-lib-nerdctl.mount ${D}${systemd_system_unitdir}/var-lib-nerdctl.mount
    install -m 0644 ${UNPACKDIR}/var-lib-alsa.mount ${D}${systemd_system_unitdir}/var-lib-alsa.mount
    install -m 0644 ${UNPACKDIR}/wendyos-bluetooth-state.service \
        ${D}${systemd_system_unitdir}/wendyos-bluetooth-state.service
    install -m 0644 ${UNPACKDIR}/wendyos-alsa-setup.service \
        ${D}${systemd_system_unitdir}/wendyos-alsa-setup.service

    # Drop-in rather than a bbappend on bluez5: the ordering requirement comes
    # from this recipe's mount unit, so it belongs with it.
    install -d ${D}${systemd_system_unitdir}/bluetooth.service.d
    install -m 0644 ${UNPACKDIR}/bluetooth-persist-state.conf \
        ${D}${systemd_system_unitdir}/bluetooth.service.d/persist-state.conf

    # The mounts need their mount points in the image: systemd cannot create them
    # on a read-only root. bluetooth.service wants its state folder with mode 0700
    # (StateDirectoryMode=). The mount point /var/lib/NetworkManager comes with
    # NetworkManager's own package, and the build check check_mount_points stops a
    # build without it. /var/lib/alsa comes with the package alsa-states in the
    # same way. No package ships /var/lib/systemd/rfkill, and
    # systemd-rfkill.service wants it with mode 0755. No package ships
    # /var/lib/nerdctl either, and nerdctl makes it with mode 0700.
    install -d -m 0755 ${D}${localstatedir}/lib/wendy
    install -d -m 0700 ${D}${localstatedir}/lib/bluetooth
    install -d -m 0755 ${D}${localstatedir}/lib/systemd/rfkill
    install -d -m 0700 ${D}${localstatedir}/lib/nerdctl
}

do_install:append:tegra() {
    install -m 0644 ${UNPACKDIR}/var-lib-nvpmodel.mount ${D}${systemd_system_unitdir}/var-lib-nvpmodel.mount

    # The mount point. No package ships it.
    install -d -m 0755 ${D}${localstatedir}/lib/nvpmodel
}

FILES:${PN} += " \
    ${systemd_system_unitdir}/var-lib-wendy.mount \
    ${systemd_system_unitdir}/var-lib-bluetooth.mount \
    ${systemd_system_unitdir}/var-lib-NetworkManager.mount \
    ${systemd_system_unitdir}/var-lib-systemd-rfkill.mount \
    ${systemd_system_unitdir}/var-lib-nerdctl.mount \
    ${systemd_system_unitdir}/var-lib-alsa.mount \
    ${systemd_system_unitdir}/wendyos-bluetooth-state.service \
    ${systemd_system_unitdir}/wendyos-alsa-setup.service \
    ${systemd_system_unitdir}/bluetooth.service.d/persist-state.conf \
    ${localstatedir}/lib/wendy \
    ${localstatedir}/lib/bluetooth \
    ${localstatedir}/lib/systemd/rfkill \
    ${localstatedir}/lib/nerdctl \
    "
FILES:${PN}:append:tegra = " \
    ${systemd_system_unitdir}/var-lib-nvpmodel.mount \
    ${localstatedir}/lib/nvpmodel \
    "

# coreutils: the two units that prepare a bind call install, cp, sync and mv.
RDEPENDS:${PN} = "systemd coreutils"
