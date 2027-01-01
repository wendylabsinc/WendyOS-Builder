
PR = "r0"
PACKAGE_ARCH = "${MACHINE_ARCH}"

inherit packagegroup

SUMMARY:${PN} = "Base support"
# Local mesh sharing starts its own scoped dnsmasq proxy when enabled. The
# system-wide dnsmasq service remains disabled by dnsmasq_%.bbappend.
RDEPENDS:${PN} = " \
    packagegroup-core-boot \
    bash \
    coreutils \
    findutils \
    libstdc++ \
    file \
    util-linux \
    iproute2 \
    lsof \
    networkmanager \
    networkmanager-nmcli \
    dnsmasq \
    vim \
    htop \
    usbutils \
    tree \
    util-linux-fdisk \
    avahi-daemon \
    avahi-wendyos-hostname \
    avahi-utils \
    jq \
    wendyos-identity \
    wendyos-agent \
    wendyos-user \
    wendyos-motd \
    containerd-config \
    xdg-dbus-proxy \
    usb-power-config \
    data-device \
    machine-id \
    "

# Recipes that bind-mount or otherwise depend on the /data partition the
# OTA stack provides. Gated on WENDYOS_OTA != "none" (set in wendyos.conf):
# with no OTA stack there is no /data partition and these
# services would fail at boot.
DATA_PART_PKGS = " \
    wendyos-user-data-setup \
    systemd-mount-containerd \
    systemd-mount-wendy \
    systemd-mount-timesync \
    swapfile-setup \
    wendyos-etc-binds \
    etc-overlay \
    avahi-wendyos-services \
    "
RDEPENDS:${PN}:append = " ${@'' if (d.getVar('WENDYOS_OTA') or 'none') == 'none' else d.getVar('DATA_PART_PKGS')}"

# The /config FAT32 -> ext4 conversion service. Gated on WENDYOS_CONFIG_EXT4
# (set in wendyos.conf), and also on WENDYOS_DATA_PART: the conversion stages a
# copy of /config's contents on /data while it reformats the partition, so a
# board with no /data partition (WENDYOS_OTA = "none") has nowhere
# to stage and the service would refuse on every boot.
#
# The WENDYOS_DATA_PART half currently excludes NO board we ship, and it is kept
# on purpose. Every machine CI builds resolves WENDYOS_OTA to "wendy" (see
# .github/workflows/build.yml).
RDEPENDS:${PN}:append = " ${@'wendyos-config-convert' if d.getVar('WENDYOS_CONFIG_EXT4') == '1' and d.getVar('WENDYOS_DATA_PART') == '1' else ''}"

RDEPENDS:${PN}:append = " \
    ${@oe.utils.ifelse( \
        d.getVar('WENDYOS_DEBUG') == '1', \
        ' \
            tcpdump \
            gzip \
        ', \
        '' \
        )} \
    "

# SocketCAN (kernel modules, plus can-utils in debug images). Gated on
# WENDYOS_CAN, which each board family sets; see conf/distro/wendyos.conf.
RDEPENDS:${PN}:append = " \
    ${@oe.utils.ifelse(d.getVar('WENDYOS_CAN') == '1', 'packagegroup-wendyos-can', '')} \
    "

# Include hardware-specific packagegroup configuration
require ${@'tegra-packagegroup-base.inc' if 'tegra'   in d.getVar('MACHINEOVERRIDES').split(':') else ''}
require ${@'packagegroup-base-rpi.inc'   if 'rpi'     in d.getVar('MACHINEOVERRIDES').split(':') else ''}
