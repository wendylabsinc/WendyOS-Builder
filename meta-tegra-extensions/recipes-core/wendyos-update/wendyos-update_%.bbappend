FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI:append:class-target = " file://10-restart-after-crash.conf"

do_install:append:class-target() {
    install -d ${D}${systemd_system_unitdir}/wendyos-update-verify.service.d
    install -m 0644 ${UNPACKDIR}/10-restart-after-crash.conf ${D}${systemd_system_unitdir}/wendyos-update-verify.service.d/
}

FILES:${PN}:append:class-target = " ${systemd_system_unitdir}/wendyos-update-verify.service.d"
