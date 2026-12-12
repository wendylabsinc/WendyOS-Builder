
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

# Install NetworkManager configuration files
SRC_URI += " \
    file://0001-policy-retry-saved-wifi-after-no-secrets.patch \
    file://0002-wifi-scan-slowly-without-profiles.patch \
    file://0003-wifi-report-first-scan-on-completion.patch \
    file://NetworkManager.conf \
    file://00-manage-usb0.conf \
    file://10-usb-gadget.conf \
    file://20-ethernet-dhcp.conf \
    file://usb-gadget.nmconnection \
    file://99-interface-metrics.conf \
    file://50-wendy-local-mesh.conf \
    file://30-connectivity.conf \
    file://wendyos-dhcp-ntp.sh \
    "

# Built in unconditionally; WENDYOS_NM_CONNECTIVITY_URI decides whether it runs.
PACKAGECONFIG:append = " concheck"

SRC_URI:append:unitree-go2-orin-nx = " file://unitree-go2.nmconnection"
PACKAGE_ARCH:unitree-go2-orin-nx = "${MACHINE_ARCH}"
SRC_URI:append:unitree-g1-pc2-orin-nx = " file://unitree-g1-pc2.nmconnection"
PACKAGE_ARCH:unitree-g1-pc2-orin-nx = "${MACHINE_ARCH}"

# NM accepts a malformed check config and failover then quietly degrades.
python () {
    import re
    uri = d.getVar('WENDYOS_NM_CONNECTIVITY_URI') or ''
    interval = d.getVar('WENDYOS_NM_CONNECTIVITY_INTERVAL') or ''
    if uri and not re.fullmatch(r'https?://[^\s"$`\\]+', uri):
        bb.fatal("WENDYOS_NM_CONNECTIVITY_URI must be an http(s) URL, got '%s'" % uri)
    if uri and not interval.isdigit():
        bb.fatal("WENDYOS_NM_CONNECTIVITY_INTERVAL must be whole seconds, got '%s'" % interval)
}

# Map WENDYOS_USB_NET_MODE to NetworkManager ipv4.method value
def usb_net_nm_method(d):
    mode = d.getVar('WENDYOS_USB_NET_MODE') or 'link-local'
    mapping = {'link-local': 'link-local', 'dhcp-client': 'auto', 'dhcp-server': 'shared'}
    if mode not in mapping:
        bb.warn("WENDYOS_USB_NET_MODE='%s' is not recognized, falling back to 'link-local'" % mode)
    return mapping.get(mode, 'link-local')

# NetworkManager needs dnsmasq for dhcp-server mode (method=shared). The base
# package group also installs it independently for the agent's mesh sharing.
RDEPENDS:${PN}-daemon += "${@'dnsmasq' if d.getVar('WENDYOS_USB_NET_MODE') == 'dhcp-server' else ''}"

# Remove dnsmasq from NM's weak recommendations when not in dhcp-server mode
RRECOMMENDS:${PN}-daemon:remove = "${@'' if d.getVar('WENDYOS_USB_NET_MODE') == 'dhcp-server' else 'dnsmasq'}"

# Install main NetworkManager configuration
do_install:append() {
    # Install main config
    install -d ${D}${sysconfdir}/NetworkManager
    install -m 0644 ${UNPACKDIR}/NetworkManager.conf ${D}${sysconfdir}/NetworkManager/NetworkManager.conf

    # Install NetworkManager config drop-ins
    install -d ${D}${sysconfdir}/NetworkManager/conf.d
    install -m 0644 ${UNPACKDIR}/00-manage-usb0.conf ${D}${sysconfdir}/NetworkManager/conf.d/00-manage-usb0.conf
    install -m 0644 ${UNPACKDIR}/10-usb-gadget.conf ${D}${sysconfdir}/NetworkManager/conf.d/10-usb-gadget.conf
    install -m 0644 ${UNPACKDIR}/20-ethernet-dhcp.conf ${D}${sysconfdir}/NetworkManager/conf.d/20-ethernet-dhcp.conf
    install -m 0644 ${UNPACKDIR}/99-interface-metrics.conf ${D}${sysconfdir}/NetworkManager/conf.d/99-interface-metrics.conf
    install -m 0644 ${UNPACKDIR}/50-wendy-local-mesh.conf ${D}${sysconfdir}/NetworkManager/conf.d/50-wendy-local-mesh.conf

    # Without a [connectivity] uri NM never checks and never penalises a link.
    if [ -n "${WENDYOS_NM_CONNECTIVITY_URI}" ]; then
        install -m 0644 ${UNPACKDIR}/30-connectivity.conf ${D}${sysconfdir}/NetworkManager/conf.d/30-connectivity.conf
        printf 'uri=%s\ninterval=%s\n' "${WENDYOS_NM_CONNECTIVITY_URI}" "${WENDYOS_NM_CONNECTIVITY_INTERVAL}" \
            >> ${D}${sysconfdir}/NetworkManager/conf.d/30-connectivity.conf
    fi

    # Install distro-managed connection profile to /usr/lib (read-only on rootfs).
    # NM 1.46+ natively reads /usr/lib/NetworkManager/system-connections/ as a
    # read-only keyfile path. User modifications via nmcli create a writable copy
    # in /etc/NetworkManager/system-connections/ (persisted on /data) which takes
    # priority. This ensures OTA updates always deliver the latest distro profile
    # without overwriting user customizations.
    install -d ${D}${nonarch_libdir}/NetworkManager/system-connections
    sed 's|@USB_NET_MODE@|${@usb_net_nm_method(d)}|' \
        ${UNPACKDIR}/usb-gadget.nmconnection \
        > ${D}${nonarch_libdir}/NetworkManager/system-connections/usb-gadget.nmconnection
    chmod 0600 ${D}${nonarch_libdir}/NetworkManager/system-connections/usb-gadget.nmconnection

    # Hand Ethernet DHCP NTP servers to timesyncd
    install -D -m 0755 ${UNPACKDIR}/wendyos-dhcp-ntp.sh \
        ${D}${nonarch_libdir}/NetworkManager/dispatcher.d/50-wendyos-dhcp-ntp
}

# Make sure our config files are packaged
# Note: usb-gadget.nmconnection and the dispatcher script are already covered
# by upstream FILES:${PN}-daemon
FILES:${PN} += " \
    ${sysconfdir}/NetworkManager/NetworkManager.conf \
    ${sysconfdir}/NetworkManager/conf.d/00-manage-usb0.conf \
    ${sysconfdir}/NetworkManager/conf.d/10-usb-gadget.conf \
    ${sysconfdir}/NetworkManager/conf.d/20-ethernet-dhcp.conf \
    ${sysconfdir}/NetworkManager/conf.d/99-interface-metrics.conf \
    ${sysconfdir}/NetworkManager/conf.d/50-wendy-local-mesh.conf \
    ${sysconfdir}/NetworkManager/conf.d/30-connectivity.conf \
    "

# Ensure NetworkManager starts after USB gadget is set up
SYSTEMD_AUTO_ENABLE = "enable"

do_install:append:unitree-go2-orin-nx() {
    install -D -m 0600 ${UNPACKDIR}/unitree-go2.nmconnection \
        ${D}${nonarch_libdir}/NetworkManager/system-connections/unitree-go2.nmconnection
}

do_install:append:unitree-g1-pc2-orin-nx() {
    install -D -m 0600 ${UNPACKDIR}/unitree-g1-pc2.nmconnection \
        ${D}${nonarch_libdir}/NetworkManager/system-connections/unitree-g1-pc2.nmconnection
}
