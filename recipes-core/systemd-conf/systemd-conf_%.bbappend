
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

inherit ${@bb.utils.contains('DISTRO_FEATURES', 'systemd', 'systemd', '', d)}

# Add persistent journal configuration if enabled
SRC_URI += " \
    ${@'file://journald-persistent.conf file://var-log.mount' if d.getVar('WENDYOS_PERSIST_JOURNAL_LOGS') == '1' else ''} \
    "

# --- network-online.target provider hygiene (net-manager aware) ---
# Only one wait-online service should gate network-online.target. We pick it
# based on the active net manager so a future switch flips the policy
# automatically (see the shipped *-wait-online-*.conf drop-ins for the full
# rationale):
#   - networkmanager:    skip systemd-networkd-wait-online (NM provides it) and
#                        make NM's wait-online succeed on any connection
#   - systemd-networkd:  make networkd's wait-online succeed on --any link
WENDYOS_NET_MANAGER ?= "${@d.getVar('VIRTUAL-RUNTIME_net_manager') or ''}"

SRC_URI += " \
    ${@'file://networkd-wait-online-skip.conf file://networkmanager-wait-online-any.conf' if d.getVar('WENDYOS_NET_MANAGER') == 'networkmanager' else ''} \
    file://wendyos-agent-policy.conf \
    ${@'file://networkd-networkmanager-unmanaged.conf' if d.getVar('WENDYOS_NET_MANAGER') == 'networkmanager' else ''} \
    ${@'file://networkd-wait-online-any.conf' if d.getVar('WENDYOS_NET_MANAGER') == 'systemd-networkd' else ''} \
    "

# Enable var-log.mount unit when journal persistence is enabled
SYSTEMD_SERVICE:${PN} += "${@'var-log.mount' if d.getVar('WENDYOS_PERSIST_JOURNAL_LOGS') == '1' else ''}"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

do_install:append() {
    # networkd remains available for explicitly configured links on NM images.
    # Keep externally created policy rules; their creators own their cleanup.
    install -D -m0644 ${UNPACKDIR}/wendyos-agent-policy.conf \
        ${D}${systemd_unitdir}/networkd.conf.d/50-wendyos-agent-policy.conf

    if [ "${WENDYOS_PERSIST_JOURNAL_LOGS}" = "1" ]; then
        # Install persistent journal configuration
        # systemd-journald will automatically create /var/log/journal
        # with correct permissions when Storage=persistent is set
        install -D -m0644 ${UNPACKDIR}/journald-persistent.conf ${D}${systemd_unitdir}/journald.conf.d/10-wendyos-persistent.conf

        # Install var-log.mount unit to bind mount /data/log to /var/log
        # The x-systemd.mkdir option auto-creates /data/log if needed
        install -D -m0644 ${UNPACKDIR}/var-log.mount ${D}${systemd_system_unitdir}/var-log.mount
    fi

    # network-online.target provider hygiene (see the shipped files)
    if [ "${WENDYOS_NET_MANAGER}" = "networkmanager" ]; then
        install -D -m0644 ${UNPACKDIR}/networkd-wait-online-skip.conf \
            ${D}${systemd_system_unitdir}/systemd-networkd-wait-online.service.d/10-wendyos-skip.conf
        install -D -m0644 ${UNPACKDIR}/networkmanager-wait-online-any.conf \
            ${D}${systemd_system_unitdir}/NetworkManager-wait-online.service.d/10-wendyos-any.conf

        # Keep networkd available for explicitly configured links, including
        # container links, but do not let its broad defaults also run DHCP/RA
        # on NetworkManager's physical, USB or VLAN links and the mesh dummy.
        # Earlier, specific .network files retain their existing precedence.
        # Use drop-ins so the upstream recipe still owns its default files.
        for network in 80-wired.network 80-wifi-adhoc.network; do
            install -D -m0644 ${UNPACKDIR}/networkd-networkmanager-unmanaged.conf \
                ${D}${systemd_unitdir}/network/$network.d/50-wendyos-networkmanager.conf
        done
    elif [ "${WENDYOS_NET_MANAGER}" = "systemd-networkd" ]; then
        install -D -m0644 ${UNPACKDIR}/networkd-wait-online-any.conf \
            ${D}${systemd_system_unitdir}/systemd-networkd-wait-online.service.d/10-wendyos-any.conf
    fi

    # Mask the unit that gives networkd a folder for its DHCP server's lease
    # file. No link here runs a networkd DHCP server that keeps its leases on
    # disk, and the unit fails on a read-only root. While it is masked, a
    # networkd DHCP server with the default PersistLeases=yes does not start and
    # logs no error: set PersistLeases=runtime or remove the mask.
    install -d ${D}${sysconfdir}/systemd/system
    ln -sf /dev/null ${D}${sysconfdir}/systemd/system/systemd-networkd-persistent-storage.service

    # Mask the unit that writes a machine ID kept in RAM into /etc/machine-id.
    # The machine ID is kept on /config and handed to systemd through
    # /run/machine-id (recipe machine-id). On a read-only root this unit, when
    # it starts after the /etc overlay is laid, would write a second copy of
    # the ID into the overlay on /data. Remove the mask only when
    # /etc/machine-id becomes the place where the ID is kept.
    ln -sf /dev/null ${D}${sysconfdir}/systemd/system/systemd-machine-id-commit.service
}

# Package the net-online policy files (paths absent for the other manager are
# harmless to list).
FILES:${PN} += " \
    ${systemd_unitdir}/networkd.conf.d/50-wendyos-agent-policy.conf \
    ${systemd_system_unitdir}/systemd-networkd-wait-online.service.d \
    ${systemd_system_unitdir}/NetworkManager-wait-online.service.d \
    ${systemd_unitdir}/network/80-wired.network.d \
    ${systemd_unitdir}/network/80-wifi-adhoc.network.d \
    ${sysconfdir}/systemd/system/systemd-networkd-persistent-storage.service \
    ${sysconfdir}/systemd/system/systemd-machine-id-commit.service \
    "
