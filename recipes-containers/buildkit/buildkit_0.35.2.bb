SUMMARY = "BuildKit for the Wendy build-host role"
DESCRIPTION = "buildkitd and buildctl, so `wendy run --build-host <device>` can \
build container images on the device."
HOMEPAGE = "https://github.com/moby/buildkit"
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/Apache-2.0;md5=89aea4e17d99a7cacdbeed46a0096b10"

BUILDKIT_ARCH:aarch64 = "arm64"
BUILDKIT_ARCH:x86-64 = "amd64"
COMPATIBLE_HOST = "(aarch64|x86_64).*-linux"

SRC_URI = " \
    https://github.com/moby/buildkit/releases/download/v${PV}/buildkit-v${PV}.linux-${BUILDKIT_ARCH}.tar.gz;name=${BUILDKIT_ARCH} \
    file://wendyos-buildkit.service \
    file://buildkitd.toml \
    "
SRC_URI[arm64.sha256sum] = "57def7822b3159b49843bcce41adde80f5622d0f28352acd5779a082b6ab9eb1"
SRC_URI[amd64.sha256sum] = "4c4f173e211d644cc02b04f6af5701d570888edcc28509e2b2835fa1cff49b67"

S = "${UNPACKDIR}"

inherit systemd

SYSTEMD_SERVICE:${PN} = "wendyos-buildkit.service"
# The agent starts it when the role is on.
SYSTEMD_AUTO_ENABLE = "disable"

do_configure[noexec] = "1"
do_compile[noexec] = "1"

# The archive's runc, CNI and QEMU binaries are not needed: the image has crun.
do_install() {
    install -d ${D}${bindir}
    install -m 0755 ${S}/bin/buildkitd ${D}${bindir}/buildkitd
    install -m 0755 ${S}/bin/buildctl ${D}${bindir}/buildctl

    # Not /etc/buildkit, where any other buildkitd would pick it up.
    install -d ${D}${datadir}/wendyos
    install -m 0644 ${UNPACKDIR}/buildkitd.toml ${D}${datadir}/wendyos/buildkitd.toml

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/wendyos-buildkit.service ${D}${systemd_system_unitdir}/wendyos-buildkit.service
}

FILES:${PN} += "${datadir}/wendyos"

RDEPENDS:${PN} = "ca-certificates ${VIRTUAL-RUNTIME_container_runtime}"
