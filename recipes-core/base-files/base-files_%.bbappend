
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

# Provide our profile.d defaults, console branding, and sysctl
SRC_URI += " \
    file://profile.d/wendyos-defaults.sh \
    file://issue \
    file://issue.net \
    file://sysctl.d/99-quiet-console.conf \
    file://sysctl.d/99-tiocsti.conf \
    file://sysctl.d/99-arp-own-interface.conf \
    file://sysctl.d/99-wendyos-hardening.conf \
    file://modprobe.d/wendyos-unused-protocols.conf \
    "

do_install:append() {
    # Install profile.d defaults
    install -d ${D}${sysconfdir}/profile.d
    install -m 0755 ${UNPACKDIR}/profile.d/wendyos-defaults.sh ${D}${sysconfdir}/profile.d/wendyos-defaults.sh

    # Install console login branding (displayed before login prompt)
    install -m 0644 ${UNPACKDIR}/issue ${D}${sysconfdir}/issue
    install -m 0644 ${UNPACKDIR}/issue.net ${D}${sysconfdir}/issue.net

    # Install sysctl config to quiet console (reduce kernel/audit messages)
    install -d ${D}${sysconfdir}/sysctl.d
    install -m 0644 ${UNPACKDIR}/sysctl.d/99-quiet-console.conf ${D}${sysconfdir}/sysctl.d/

    # Deny the legacy TIOCSTI ioctl to unprivileged callers. Required by
    # shadow >= 4.20.0 for su(1) to keep a controlling terminal; see the file.
    install -m 0644 ${UNPACKDIR}/sysctl.d/99-tiocsti.conf ${D}${sysconfdir}/sysctl.d/
    install -m 0644 ${UNPACKDIR}/sysctl.d/99-arp-own-interface.conf ${D}${sysconfdir}/sysctl.d/
    install -m 0644 ${UNPACKDIR}/sysctl.d/99-wendyos-hardening.conf ${D}${sysconfdir}/sysctl.d/

    install -d ${D}${sysconfdir}/modprobe.d
    install -m 0644 ${UNPACKDIR}/modprobe.d/wendyos-unused-protocols.conf ${D}${sysconfdir}/modprobe.d/

    # Suppress the upstream Poky /etc/motd disclaimer.
    # Dynamic MOTD comes from update-motd via /etc/profile.d/motd.sh
    # (see recipes-core/wendyos-motd).
    : > ${D}${sysconfdir}/motd
}

# Ship no /etc/hostname. Then base-files also adds no 127.0.1.1 line to
# /etc/hosts. The boot script (wendyos-hostname.service) sets each device's
# own name. Until it runs, systemd uses DEFAULT_HOSTNAME from os-release. A
# fixed name in /etc/hosts would be wrong once the device has its own name.
# The "myhostname" entry in nsswitch.conf answers for the running name.
hostname:pn-base-files = ""

# RPi5-specific extensions — isolated so other builds are unaffected
require ${@'rpi-base-files.inc' if 'rpi' in d.getVar('MACHINEOVERRIDES').split(':') else ''}

# x86 A/B fstab — isolated so other boards are unaffected
require ${@'x86-base-files.inc' if 'x86-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}

# VM A/B fstab — isolated so other boards are unaffected
require ${@'vm-base-files.inc' if 'vm-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}

# Dragonwing A/B fstab — isolated so other boards are unaffected
require ${@'qcom-base-files.inc' if 'qcom-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}

# Rockchip A/B fstab — isolated so other boards are unaffected
require ${@'rockchip-base-files.inc' if 'rockchip-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}

# Programs must not run from /var/tmp (a link into /var/volatile) and /dev/shm.
# systemd mounts /dev/shm itself and then applies this line. Keep this after the
# board files above: they install the fstab.
do_install:append() {
    sed -i '/^[^#].*[[:space:]]\/var\/volatile[[:space:]]/d' ${D}${sysconfdir}/fstab
    echo "tmpfs  /var/volatile  tmpfs  nodev,nosuid,noexec  0 0" >> ${D}${sysconfdir}/fstab
    echo "tmpfs  /dev/shm  tmpfs  nodev,nosuid,noexec  0 0" >> ${D}${sysconfdir}/fstab
}
