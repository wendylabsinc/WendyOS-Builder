#!/bin/bash
#
# Hostname Generation Script
# Generates a unique hostname based on device UUID (fallback to serial/MAC)
#

set -Eeuo pipefail

UUID_FILE="/etc/wendyos/device-uuid"
DEVICE_NAME_FILE="/etc/wendyos/device-name"
# Explicit, literal hostname set at runtime via the agent's SetHostname RPC
# (wendy device rename). When present and valid it is used verbatim, with no
# "wendyos-" prefix, taking precedence over the device-name and UUID sources.
EXPLICIT_HOSTNAME_FILE="/etc/wendy-agent/hostname"
PREFIX="wendyos"
STATE_DIR="/etc/wendyos"
STATE_HOSTNAME_FILE="${STATE_DIR}/hostname"

# Logging
log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    logger -t wendyos-hostname "$*" || true
}

# Shared identity helpers, one source of truth with update-mdns-uuid.sh.
IDENTITY_LIB="${IDENTITY_LIB:-/usr/share/wendyos/wendyos-identity-lib.sh}"
# shellcheck source=/dev/null
. "$IDENTITY_LIB" || { echo "Cannot source identity helpers: $IDENTITY_LIB" >&2; exit 1; }

# Validate UUID (accepts with/without dashes, case-insensitive)
is_valid_uuid() {
    local v="${1,,}"
    [[ "$v" =~ ^[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}$ ]]
}


# Primary source: device UUID
get_device_uuid() {
    local uuid=""
    if [ -r "$UUID_FILE" ]; then
        uuid="$(tr -d '[:space:]' < "$UUID_FILE" 2>/dev/null || true)"
    fi
    echo "$uuid"
}

# Fallback legacy ID (serial/MAC/machine-id) – used only if UUID is missing/invalid
# or /data is not mounted. Prints its last eight characters, in lower case.
get_legacy_id() {
    local device_id=""
    # Raspberry Pi serial
    if [ -f /proc/cpuinfo ]; then
        device_id=$(grep -m1 '^Serial' /proc/cpuinfo 2>/dev/null | cut -d':' -f2 | tr -d ' ' || true)
    fi
    # machine-id (partial)
    if [ -z "${device_id}" ] && [ -f /etc/machine-id ]; then
        device_id=$(head -c 16 /etc/machine-id || true)
    fi
    # first MAC
    if [ -z "${device_id}" ]; then
        device_id=$(ip link show | awk '/ether/ {gsub(":","",$2); print $2; exit}')
    fi
    # random fallback
    if [ -z "${device_id}" ]; then
        device_id=$(tr -dc 'a-f0-9' < /dev/urandom | head -c 16)
    fi
    device_id="${device_id//-/}"
    device_id="${device_id,,}"
    echo "${device_id: -8}"
}

# Generate hostname from an explicit literal hostname (preferred), the
# human-readable device name, or a UUID/legacy ID (fallback)
generate_hostname() {
    local explicit device_name uuid short_id

    # An explicit hostname set via 'wendy device rename' wins and is used
    # verbatim, with no "wendyos-" prefix.
    if [ -f "$EXPLICIT_HOSTNAME_FILE" ]; then
        explicit=$(read_name_file "$EXPLICIT_HOSTNAME_FILE")
        if [ -n "$explicit" ] && is_valid_hostname "$explicit"; then
            echo "$explicit"
            return
        fi
    fi

    # Try to use the human-readable device name first
    if [ -f "$DEVICE_NAME_FILE" ]; then
        device_name=$(read_name_file "$DEVICE_NAME_FILE")
        if [ -n "$device_name" ]; then
            echo "${PREFIX}-${device_name}"
            return
        fi
    fi

    # Fallback to UUID-based hostname
    uuid="$(get_device_uuid)"
    if [ -n "$uuid" ] && is_valid_uuid "$uuid"; then
        uuid="${uuid//-/}"
        uuid="${uuid,,}"
        short_id="${uuid: -8}"
    else
        short_id="$(get_legacy_id)"
    fi

    echo "${PREFIX}-${short_id}"
}

# Set hostname
set_hostname() {
    local new_hostname="$1"
    local current_hostname
    current_hostname=$(hostname || echo "")

    log "Wanted hostname: ${new_hostname}, running hostname: ${current_hostname}, /etc/hostname: $(head -n 1 /etc/hostname 2>/dev/null || echo "missing")"

    if [ "${current_hostname}" = "${new_hostname}" ] \
        && [ "$(head -n 1 /etc/hostname 2>/dev/null || true)" = "${new_hostname}" ]; then
        log "Hostname already set to ${new_hostname}"
        return 0
    fi

    log "Setting hostname to ${new_hostname}"

    # The running name comes first. The write below fails on a read-only root
    # in a boot without the /etc overlay, and the device must still get its
    # name.
    if [ "${current_hostname}" != "${new_hostname}" ]; then
        hostname "${new_hostname}"
        log "Set the running hostname to ${new_hostname}"
    fi

    # The image ships no /etc/hostname, so this script writes the static name
    # as well as the running name. NetworkManager sends the static name in its
    # DHCP requests. With the /etc overlay, the write lands in
    # /data/etc-overlay/etc and is kept across updates.
    if [ "$(head -n 1 /etc/hostname 2>/dev/null || true)" != "${new_hostname}" ]; then
        echo "${new_hostname}" > /etc/hostname
        log "Wrote ${new_hostname} to /etc/hostname"
    fi

    log "Hostname set successfully to ${new_hostname}"
}

main() {
    log "Starting WendyOS hostname generation"

    local new current_hostname

    # With the override file, the first line of /etc/hostname is used as
    # written, with only the spaces around it removed, and no name is
    # generated. systemd reads /etc/hostname before the /etc overlay is
    # mounted, so a name kept on /data must be set here. Nothing is written.
    if [ -f /etc/wendyos-hostname-override ]; then
        log "Hostname override found, using the name in /etc/hostname"
        new=""
        if [ -f /etc/hostname ]; then
            new=$(head -n 1 /etc/hostname | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//') || new=""
        fi
        if [ -z "${new}" ]; then
            log "/etc/hostname is missing or empty, leaving the hostname unchanged"
            exit 0
        fi
        log "Name in /etc/hostname: ${new}"
        if [ "$(hostname || echo "")" = "${new}" ]; then
            log "Running hostname already set to ${new}"
            exit 0
        fi
        if hostname "${new}"; then
            log "Set the running hostname to ${new} from /etc/hostname"
        else
            log "hostname refused '${new}', leaving the hostname unchanged"
        fi
        exit 0
    fi

    # Without /data the running host name is a stand-in, also when the root
    # partition holds an older copy of the real name. Only the host name: the
    # mDNS records and the USB product name still come from the files of the
    # root partition. An image with no mount for /data keeps its names on the
    # root partition and has no such boot.
    # Write no file here. Without /data there is no /etc overlay, so a write
    # goes to the root partition. It fails on a read-only root. On a writable
    # root it leaves the stand-in name in /etc/hostname, where systemd reads it
    # early in the next boot.
    if [ "$(systemctl show -p LoadState --value data.mount 2>/dev/null)" = "loaded" ] \
        && ! mountpoint -q /data; then
        new="${PREFIX}-nodata-$(get_legacy_id)"
        current_hostname=$(hostname || echo "")
        log "/data is not mounted, using the stand-in hostname ${new}, running hostname: ${current_hostname}"
        if [ "${current_hostname}" != "${new}" ]; then
            hostname "${new}"
            log "Set the running hostname to ${new}"
        fi
        exit 0
    fi

    mkdir -p "${STATE_DIR}"

    new="$(generate_hostname)"
    set_hostname "${new}"

    echo "${new}" > "${STATE_HOSTNAME_FILE}"

    # Note: avahi-daemon starts AFTER this service (Before=avahi-daemon.service)
    # so it will pick up the hostname from gethostname() when it starts.

    log "WendyOS hostname generation completed: ${new}"
}

main "$@"
