
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

inherit ${@bb.utils.contains('DISTRO_FEATURES', 'systemd', 'systemd', '', d)}

# Add persistent journal configuration if enabled
SRC_URI += " \
    ${@'file://journald-persistent.conf file://var-log.mount file://journal-flush-after-clock.conf file://wendyos-journal-cleanup.sh file://wendyos-journal-cleanup.service file://wendyos-journal-cleanup.timer' if d.getVar('WENDYOS_PERSIST_JOURNAL_LOGS') == '1' else ''} \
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
    file://ctrl-alt-del.conf \
    file://no-core-dumps.conf \
    file://tmp-mount-noexec.conf \
    ${@'file://networkd-networkmanager-unmanaged.conf' if d.getVar('WENDYOS_NET_MANAGER') == 'networkmanager' else ''} \
    ${@'file://networkd-wait-online-any.conf' if d.getVar('WENDYOS_NET_MANAGER') == 'systemd-networkd' else ''} \
    "

# Enable the log units when journal persistence is enabled
SYSTEMD_SERVICE:${PN} += "${@'var-log.mount wendyos-journal-cleanup.timer' if d.getVar('WENDYOS_PERSIST_JOURNAL_LOGS') == '1' else ''}"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

do_install:append() {
    # networkd remains available for explicitly configured links on NM images.
    # Keep externally created policy rules; their creators own their cleanup.
    install -D -m0644 ${UNPACKDIR}/wendyos-agent-policy.conf \
        ${D}${systemd_unitdir}/networkd.conf.d/50-wendyos-agent-policy.conf

    install -D -m0644 ${UNPACKDIR}/ctrl-alt-del.conf \
        ${D}${systemd_unitdir}/system.conf.d/10-wendyos-ctrl-alt-del.conf
    install -D -m0644 ${UNPACKDIR}/no-core-dumps.conf \
        ${D}${systemd_unitdir}/coredump.conf.d/10-wendyos-no-core-dumps.conf
    install -D -m0644 ${UNPACKDIR}/tmp-mount-noexec.conf \
        ${D}${systemd_system_unitdir}/tmp.mount.d/10-wendyos-noexec.conf

    if [ "${WENDYOS_PERSIST_JOURNAL_LOGS}" = "1" ]; then
        # Install persistent journal configuration
        # systemd-journald will automatically create /var/log/journal
        # with correct permissions when Storage=persistent is set
        install -D -m0644 ${UNPACKDIR}/journald-persistent.conf ${D}${systemd_unitdir}/journald.conf.d/10-wendyos-persistent.conf

        # Install var-log.mount unit to bind mount /data/log to /var/log
        # The x-systemd.mkdir option auto-creates /data/log if needed
        install -D -m0644 ${UNPACKDIR}/var-log.mount ${D}${systemd_system_unitdir}/var-log.mount
        install -D -m0644 ${UNPACKDIR}/journal-flush-after-clock.conf \
            ${D}${systemd_system_unitdir}/systemd-journal-flush.service.d/10-wendyos-clock.conf

        install -D -m0755 ${UNPACKDIR}/wendyos-journal-cleanup.sh ${D}${libexecdir}/wendyos-journal-cleanup
        install -m0644 ${UNPACKDIR}/wendyos-journal-cleanup.service ${D}${systemd_system_unitdir}/
        install -m0644 ${UNPACKDIR}/wendyos-journal-cleanup.timer ${D}${systemd_system_unitdir}/
        sed -i 's/@JOURNAL_MAX_MB@/${WENDYOS_JOURNAL_MAX_MB}/' \
            ${D}${systemd_unitdir}/journald.conf.d/10-wendyos-persistent.conf \
            ${D}${systemd_system_unitdir}/wendyos-journal-cleanup.service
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
}

# Package the net-online policy files (paths absent for the other manager are
# harmless to list).
FILES:${PN} += " \
    ${systemd_unitdir}/networkd.conf.d/50-wendyos-agent-policy.conf \
    ${systemd_unitdir}/coredump.conf.d \
    ${libexecdir}/wendyos-journal-cleanup \
    ${systemd_system_unitdir}/wendyos-journal-cleanup.service \
    ${systemd_system_unitdir}/systemd-journal-flush.service.d \
    ${systemd_system_unitdir}/tmp.mount.d \
    ${systemd_system_unitdir}/systemd-networkd-wait-online.service.d \
    ${systemd_system_unitdir}/NetworkManager-wait-online.service.d \
    ${systemd_unitdir}/network/80-wired.network.d \
    ${systemd_unitdir}/network/80-wifi-adhoc.network.d \
    "
