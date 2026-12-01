# Keeps changes to /etc on /data with systemd-confext. At boot, when /data is
# mounted, systemd lays a writable overlay over /etc, and every write lands in
# /data/etc-overlay/etc. Both A/B slots use the same folder, so a change such
# as a password set with passwd survives updates. When /data is not mounted,
# no overlay is laid and /etc is the slot's own.
#
# Installed on every build with /data (packagegroup-wendyos-base). Needs
# systemd's sysext option, turned on in wendyos.conf.
#
# Relies on PAM ("pam" in DISTRO_FEATURES). Without PAM, shadow's passwd opens
# /etc/passwd for writing as well as /etc/shadow.
# The overlay copies a file to /data as soon as it is opened for writing.
# So it keeps a full copy of /etc/passwd on /data.
# That copy hides every later image change to /etc/passwd, for example a new
# system user. With PAM, a plain passwd writes only /etc/shadow.
SUMMARY = "Writable /etc overlay kept on /data, using systemd-confext"
DESCRIPTION = "Drop-in and data files that make systemd-confext lay a writable \
overlay over /etc. Writes land in /data/etc-overlay/etc, so changes such as a \
new password survive A/B updates."
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/Apache-2.0;md5=89aea4e17d99a7cacdbeed46a0096b10"

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI = " \
    file://10-data.conf \
    file://10-mutable.conf \
    file://extension-release.wendyos-etc \
    "
S = "${UNPACKDIR}"

RDEPENDS:${PN} = "systemd coreutils"

do_install() {
    install -d ${D}${systemd_system_unitdir}/systemd-confext.service.d
    install -m 0644 ${UNPACKDIR}/10-data.conf ${D}${systemd_system_unitdir}/systemd-confext.service.d/10-data.conf

    install -d ${D}${nonarch_libdir}/systemd/confext.conf.d
    install -m 0644 ${UNPACKDIR}/10-mutable.conf ${D}${nonarch_libdir}/systemd/confext.conf.d/10-mutable.conf

    install -d ${D}${nonarch_libdir}/confexts/wendyos-etc/etc/extension-release.d
    install -m 0644 ${UNPACKDIR}/extension-release.wendyos-etc ${D}${nonarch_libdir}/confexts/wendyos-etc/etc/extension-release.d/extension-release.wendyos-etc
}

FILES:${PN} += " \
    ${systemd_system_unitdir}/systemd-confext.service.d/10-data.conf \
    ${nonarch_libdir}/systemd/confext.conf.d/10-mutable.conf \
    ${nonarch_libdir}/confexts/wendyos-etc \
    "
