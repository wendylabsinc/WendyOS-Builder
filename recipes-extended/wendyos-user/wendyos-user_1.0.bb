SUMMARY = "WendyOS Default User Configuration"
DESCRIPTION = "Creates the default 'wendy' user for WendyOS. \
The base package creates the user (sudo policy is shipped by the sudo \
recipe, which owns /etc/sudoers.d). The -data-setup package provides the \
first-boot service that initializes the home directory on the persistent /data \
partition (Tegra only)."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

inherit useradd systemd

SRC_URI = " \
    file://wendyos-user-setup.sh \
    file://wendyos-user-setup.service \
    "
S = "${UNPACKDIR}"

PACKAGES = "${PN}-data-setup ${PN}"

# Create wendy user - simplified group list (non-existent groups cause failures).
# The render group (GPU render-node access for amdgpu/ROCm) is added on x86
# only; the ARM fleet reaches the GPU via the nvidia nodes + video group and
# does not need it.
USERADD_PACKAGES = "${PN}"

WENDY_GROUPS = "dialout,video,audio,users"
WENDY_GROUPS:x86-wendyos = "dialout,video,audio,users,render"
GROUPADD_PARAM:${PN}:x86-wendyos = "-r render"

# Hash of "wendy": openssl passwd -6 -salt 5ixFr0sKRtsKKKhY wendy
# The $ signs are escaped because the useradd class puts the value inside
# double quotes in a shell script.
WENDY_DEBUG_HASH = "\$6\$5ixFr0sKRtsKKKhY\$5SyCVB9y95JEITWZ8AMcMCrMF4Rvq97ymUjEoUCBKfTl7vWHjTLEboowxWF6hIJgBUMOnJQfeIRPPwYCUaIwm."

# Images must not contain a shared login credential. Only a local debug build
# (WENDYOS_BUILD_KIND "local" and WENDYOS_DEBUG "1") gives wendy a password.
# CI debug builds (pr, nightly) do not.
# '*' means no password is set; passwd -l marks a set one with '!'.
# tests/local-credentials reads the default from the last return line below.
def wendy_password(d):
    if d.getVar('WENDYOS_BUILD_KIND') == 'local' and d.getVar('WENDYOS_DEBUG') == '1':
        return d.getVar('WENDY_DEBUG_HASH')
    return '*'

# An authenticated administrator can provision a unique password with passwd;
# the target shadow/PAM stack enforces the password quality policy.
# useradd -m creates /home/wendy on the rootfs; on Tegra, the first-boot service
# in wendyos-user-data-setup re-initializes it from persistent storage (/data/home)
USERADD_PARAM:${PN} = "-m -d /home/wendy -s /bin/bash -G ${WENDY_GROUPS} -p '${@wendy_password(d)}' wendy"

SYSTEMD_SERVICE:${PN}-data-setup = "wendyos-user-setup.service"
SYSTEMD_AUTO_ENABLE:${PN}-data-setup = "enable"

do_install() {
    # Install first-boot setup script (packaged in -data-setup)
    install -d ${D}${sbindir}
    install -m 0755 ${UNPACKDIR}/wendyos-user-setup.sh ${D}${sbindir}/wendyos-user-setup.sh

    # Install systemd service (packaged in -data-setup)
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/wendyos-user-setup.service ${D}${systemd_system_unitdir}/wendyos-user-setup.service
}

# Base package: user creation only (useradd class handles /etc/passwd). The
# sudoers grant is shipped by the sudo recipe (sudo-lib owns /etc/sudoers.d;
# co-owning that dir here caused an rpm dir-ownership conflict).
FILES:${PN} = ""
ALLOW_EMPTY:${PN} = "1"
RDEPENDS:${PN} = "sudo bash systemd shadow"

# Data setup package: first-boot /data/home initialization (Tegra only)
SUMMARY:${PN}-data-setup = "WendyOS User Home Directory Setup for /data Partition"
FILES:${PN}-data-setup = " \
    ${sbindir}/wendyos-user-setup.sh \
    ${systemd_system_unitdir}/wendyos-user-setup.service \
    "
RDEPENDS:${PN}-data-setup = "${PN} bash systemd-mount-home"

