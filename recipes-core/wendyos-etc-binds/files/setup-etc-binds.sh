#!/bin/bash

# Setup bind mounts for persistent /etc files on /data partition
# This ensures device identity (UUID, hostname) persists across OTA updates

set -e

DATA_ETC="/data/etc"
LOG_TAG="wendyos-etc-binds"
NM_CONNECTIONS="NetworkManager/system-connections"

CONFIG_DIR="/config"
BACKUP_DIR="${CONFIG_DIR}/backup"

# The device identity a /data encryption conversion sealed to the TPM, left
# here when it rolled back or was cut short. Path and credential name are
# wendyos-data.sh's (PRESERVE_CRED, PRESERVE_CRED_NAME). Paths inside the
# archive are relative to /data and its list is that script's business.
IDENTITY_CRED="${BACKUP_DIR}/identity.cred"
IDENTITY_CRED_NAME="wendyos-identity"

# What else a conversion carries and is not secret, in a plain archive. The
# path is wendyos-data.sh's (PRESERVE_PLAIN_FILE). Paths inside the archive are
# relative to /data and its list is that script's business.
PLAIN_ITEMS_TAR="${BACKUP_DIR}/plain-items.tar"

# The plaintext identity archive older images left here. Never restored:
# nothing proves where it came from.
LEGACY_TAR="${BACKUP_DIR}/configuration.tar"

# 10-data.conf skips the /etc overlay while this file exists. The path must
# match the condition there.
RESTORE_FAILED="/run/wendyos/etc-restore-failed"

# The TPM that unseals IDENTITY_CRED; the Jetson fTPM appears seconds into boot.
TPM_DEV=/dev/tpmrm0
TPM_WAIT=90

# tmpfs: the unsealed identity never reaches a disk.
RUN_DIR=/run

# Where a block device's dm/uuid is read; tests point it elsewhere.
SYS_DEV_BLOCK=/sys/dev/block

log_info() {
    logger -t "${LOG_TAG}" -p user.info "$1"
    echo "[INFO] $1"
}

log_error() {
    logger -t "${LOG_TAG}" -p user.err "$1"
    echo "[ERROR] $1" >&2
}

# The BOARD a device-type file names, by the same rule wendyos-update uses:
# lines are trimmed and the first non-empty BOARD= wins. The file is data on a
# writable partition, so it is parsed, never sourced.
device_type_board() {
    local file="$1" line
    [ -f "$file" ] || return 1
    # bash drops NUL bytes when it reads; the updater keeps them.
    [ "$(tr -d '\0' < "$file" | wc -c)" -eq "$(wc -c < "$file")" ] || return 1
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line#"${line%%[![:space:]]*}"}"
        line="${line%"${line##*[![:space:]]}"}"
        case "$line" in
            BOARD=?*)
                printf '%s\n' "${line#BOARD=}"
                return 0
                ;;
        esac
    done < "$file"
    return 1
}

same_content() {
    [ -f "$1" ] && [ -f "$2" ] &&
        [ "$(sha256sum < "$1")" = "$(sha256sum < "$2")" ]
}

# The device type describes the booted image, so the persisted copy follows the
# image's own file: it is replaced whenever it differs (empty, cut short, from
# another board, or from an older image).
restore_device_type() {
    local image="$1" target="$2" stage="${2}.tmp"

    # Left behind when power was cut in the middle of an earlier restore.
    rm -f "$stage" || true

    if ! device_type_board "$image" > /dev/null; then
        log_error "Image device type ${image} is missing or names no board"
        # Nothing to copy from: the persisted file is usable if it names a board.
        if device_type_board "$target" > /dev/null; then
            return 0
        fi
        return 1
    fi

    if same_content "$image" "$target"; then
        return 0
    fi

    if [ -d "$target" ]; then
        log_error "Cannot restore device type: ${target} is a directory"
        return 1
    fi

    # Staged beside the target and renamed, so a power cut leaves either the
    # old file or the whole new one. Synced first: a rename can reach the disk
    # before the data it names.
    if cp "$image" "$stage" && chmod 0644 "$stage" &&
        same_content "$image" "$stage" &&
        sync "$stage" && mv -f "$stage" "$target"
    then
        sync "$(dirname "$target")" || true
        log_info "Device type set to $(device_type_board "$target") from ${image}"
        return 0
    fi
    rm -f "$stage" || true
    log_error "Failed to restore device type to ${target}"
    return 1
}

# 0 when the filesystem mounted at $1 is on dm-crypt: every such mapping's DM
# UUID starts with CRYPT-, and a partition has no DM UUID at all.
on_dm_crypt() {
    local majmin uuid
    majmin=$(mountpoint -d "$1" 2>/dev/null) || return 1
    uuid=$(cat "${SYS_DEV_BLOCK}/${majmin}/dm/uuid" 2>/dev/null) || return 1
    [[ "$uuid" == CRYPT-* ]]
}

# Put back the identity a conversion sealed on /config. $1 the mounted /data,
# $2 the sealed archive. Unpacked only if this device's TPM unseals it, and
# only into a plain /data, which anyone holding the disk can write anyway: an
# encrypted one already holds its identity, so a credential there is a replay.
restore_identity() {
    local data="$1" cred="$2" plain rc=0 sealed_uuid skip="--skip-old-files"

    [ -f "$cred" ] || return 0

    if on_dm_crypt "$data"; then
        log_info "Phase 0: /data is encrypted and holds its identity, so ${cred} is not restored"
        return 0
    fi

    if [ ! -e "$TPM_DEV" ]; then
        log_info "Phase 0: waiting up to ${TPM_WAIT} seconds for ${TPM_DEV} to unseal ${cred}"
        udevadm wait --timeout="${TPM_WAIT}" "$TPM_DEV" >/dev/null 2>&1 || true
    fi

    if ! plain=$(mktemp "${RUN_DIR}/wendyos-identity.XXXXXX"); then
        log_error "Phase 0: no room in /run to unseal ${cred}, keeping it for the next boot"
        return 1
    fi
    # --refuse-null: by default systemd-creds accepts a keyless credential when
    # Secure Boot is off, and forging one needs no TPM.
    if ! (umask 077 && systemd-creds decrypt --refuse-null --name="${IDENTITY_CRED_NAME}" "$cred" "$plain")
    then
        log_error "Phase 0: ${cred} does not unseal with this device's TPM, keeping it for the next boot"
        rc=1
    else
        # A sealed uuid other than the one on /data means /data's identity was
        # made after the wipe: the sealed files win, as in the conversion.
        sealed_uuid=$(tar -xOf "$plain" etc/wendyos/device-uuid 2>/dev/null) || sealed_uuid=""
        if [ -n "$sealed_uuid" ] &&
            [ "$sealed_uuid" != "$(cat "${data}/etc/wendyos/device-uuid" 2>/dev/null)" ]
        then
            skip="--overwrite"
        fi
        # The uuid goes last, once the rest is on the disk: a restore cut short
        # must not leave the uuid that makes the next one keep its files.
        # -v so the journal names every file, which is the only record that
        # the device kept its identity across the conversion.
        #
        # --xattrs and --xattrs-include are for the folder
        # /data/etc-overlay/etc, which the archive also holds. The overlay
        # records a folder that was deleted and made again in the attribute
        # trusted.overlay.opaque, and a renamed folder in
        # trusted.overlay.redirect. Without them the restore brings back files
        # of the image that the owner deleted, and empties a folder the owner
        # renamed. GNU tar 1.35 with --xattrs sets only user.* attributes when
        # it unpacks, unless --xattrs-include names others (xattrs_kw_included
        # in tar's src/xattrs.c). Setting a trusted.* attribute needs root with
        # CAP_SYS_ADMIN, which this unit has. Tested on a Thor on 2026-11-30
        # with a throwaway overlay: without these options a deleted file came
        # back and a renamed folder lost its contents. With them the restored
        # folder matched the original.
        #
        # This runs before systemd-confext lays the overlay (10-data.conf
        # orders it after this unit), so the folder is written while no
        # overlay uses it.
        if ! tar -C "$data" -xpvf "$plain" "$skip" --exclude=etc/wendyos/device-uuid \
                --xattrs --xattrs-include='trusted.overlay.*' ||
            ! sync ||
            { [ -n "$sealed_uuid" ] && ! tar -C "$data" -xpvf "$plain" "$skip" etc/wendyos/device-uuid \
                --xattrs --xattrs-include='trusted.overlay.*'; }
        then
            log_error "Phase 0: failed to extract ${cred}, keeping it for the next boot"
            rc=1

            if install -d -m 0755 "$(dirname "${RESTORE_FAILED}")" && touch "${RESTORE_FAILED}"
            then
                log_info "Phase 0: wrote ${RESTORE_FAILED}, the /etc overlay is skipped on this boot"
            else
                log_error "Phase 0: failed to write ${RESTORE_FAILED}, the /etc overlay will be laid over the partly restored /data/etc-overlay/etc"
            fi
        fi
    fi
    rm -f "$plain"
    [ "$rc" -eq 0 ] || return 1

    # The files reach the disk before their only other copy goes.
    sync
    if rm -f "$cred"
    then
        log_info "Phase 0: restore complete, removed ${cred}"
    else
        log_error "Phase 0: failed to remove ${cred} after a complete restore"
    fi
    return 0
}

# Put back what is not secret and a conversion left on /config in a plain
# archive. $1 the mounted /data, $2 the archive. Only into a plain /data: a file
# on /config proves no origin, and an encrypted /data must take nothing from it
# here.
#
# No list of allowed paths: the list stays in wendyos-data.sh alone, and a plain
# /data can be written by anyone holding the disk anyway.
#
# A file that /data already holds is replaced. Do not add --skip-old-files: the
# archive is what the device held before the wipe, and a file at the same path
# was made after it, or is what a power cut left of an earlier run of this
# function. Never add -P or --overwrite to the unpacking call: both write
# outside the place tar was given.
restore_plain() {
    local data="$1" archive="$2" names list refused=""

    if [ ! -e "$archive" ] && [ ! -L "$archive" ]
    then
        return 0
    fi

    if on_dm_crypt "$data"
    then
        log_info "Phase 0: /data is encrypted, so ${archive} is not restored. The next unlock of /data removes it"
        return 0
    fi

    if [ -L "$archive" ] || [ ! -f "$archive" ]
    then
        refused="it is not a regular file"
    elif ! names=$(tar -tf "$archive") || ! list=$(tar --numeric-owner -tvf "$archive")
    then
        refused="tar cannot read it"
    elif printf '%s\n' "$list" | grep -Evq '^[-d]'
    then
        refused="it holds something other than regular files and folders"
    elif printf '%s\n' "$names" | grep -Eq '(^|/)\.\.(/|$)'
    then
        refused="it holds a path with .."
    fi

    if [ -n "$refused" ]
    then
        # Removed, or every later boot would refuse it again.
        log_error "Phase 0: ${archive} is not restored, ${refused}. Removing it"
        rm -f "$archive" || log_error "Phase 0: failed to remove ${archive}"
        return 1
    fi

    # -v so the journal names every file. The files reach the disk before their
    # only other copy goes.
    if ! tar -C "$data" -xpvf "$archive" || ! sync
    then
        log_error "Phase 0: failed to extract ${archive}, keeping it for the next boot"
        return 1
    fi

    if rm -f "$archive"
    then
        log_info "Phase 0: restore complete, removed ${archive}"
    else
        log_error "Phase 0: failed to remove ${archive} after a complete restore"
    fi
    return 0
}

# Remove the plaintext archive an older image left: it holds the device key and
# the Wi-Fi passwords in the clear. A symlink is unlinked, never followed.
drop_legacy_archive() {
    local archive="$1"

    if [ -L "$archive" ]
    then
        rm -f "$archive"
    elif [ -f "$archive" ]
    then
        # Overwritten first: a plain rm leaves the secrets in free space.
        shred -u -n 1 "$archive" 2>/dev/null || rm -f "$archive"
    else
        return 0
    fi

    if [ -e "$archive" ] || [ -L "$archive" ]
    then
        log_error "Phase 0: failed to remove ${archive}, a plaintext identity archive"
        return 1
    fi
    log_info "Phase 0: removed ${archive}, a plaintext identity archive from an older image, without restoring it"
    return 0
}

# Tests source this file for the functions above.
if [ "${BASH_SOURCE[0]}" != "$0" ]; then
    return 0
fi

# Set when a step failed that does not stop the bind mounts. The mounts are
# still set up, then the unit fails so the fault is visible.
DEGRADED=0

# Verify /data is mounted
if ! mountpoint -q /data
then
    log_error "/data is not mounted, cannot setup bind mounts"
    exit 1
fi

log_info "Setting up persistent /etc bind mounts from /data"

# PHASE 0: put back what a /data encryption conversion carried across the wipe.
#
# Converting /data to LUKS destroys it, so wendyos-data.sh seals the device
# identity, the saved network connections, the agent's cloud enrollment and
# the changes made to /etc on the device (the folder /data/etc-overlay/etc) on
# /config first, and writes them into the new volume itself. A conversion that
# rolled back or was cut short leaves the sealed copy, and this puts it back.
# Without it the device comes back with a new uuid and a new name, a stranger
# to the fleet, no longer enrolled, and with no way onto the network. What is
# not secret, such as the sound settings, waits in a plain archive beside the
# sealed copy, and restore_plain puts it back.
#
# It has to run here, before Phase 1, and before the uuid and name generators
# this unit is ordered Before=, so the files are under /data/etc before
# anything binds them or decides they are missing and makes new ones.
#
# --skip-old-files keeps what /data already holds, unless the sealed uuid
# differs from /data's: then /data's identity was made after the wipe and the
# sealed files win (--overwrite). tar decides PER FILE,
# so Phase 2 creating an empty /etc/NetworkManager/system-connections cannot
# make a later run conclude the profiles inside it are already there. A check
# on the directory would have. Not --keep-old-files: that one treats an
# existing file as an error and would fail an otherwise good restore.
#
# -p puts back the modes recorded in the archive, and that is load-bearing for
# the network profiles: NetworkManager refuses to load a connection file that
# anyone but root can read. Carrying them in an archive rather than as loose
# files on /config is what makes those modes survive at all, because /config is
# FAT and FAT cannot hold them.
#
# /config carries nofail on every board, so an absent /config is a state we
# live with rather than an error. Skip the restore and leave the binds below
# untouched: /data does not depend on /config.
if ! mountpoint -q "${CONFIG_DIR}"
then
    log_info "Phase 0: ${CONFIG_DIR} is not mounted, so there is nothing to restore from it"
else
    # Not a reason to fail this unit: the uuid and name generators Require= it,
    # and the functions have said what went wrong.
    restore_identity /data "${IDENTITY_CRED}" || true
    restore_plain /data "${PLAIN_ITEMS_TAR}" || true
    drop_legacy_archive "${LEGACY_TAR}" || true
fi

# PHASE 1: identity files persistence (device-uuid, device-name)
log_info "Phase 1: Setting up identity files persistence"

# Create /data/etc/wendyos/ directory for identity files
if [ ! -d "${DATA_ETC}/wendyos" ]
then
    log_info "Creating ${DATA_ETC}/wendyos/ for persistent identity storage"
    mkdir -p "${DATA_ETC}/wendyos"
    chmod 755 "${DATA_ETC}/wendyos"
fi

# Until the bind below, /etc/wendyos/device-type is the image's own file. Once
# bound it is the /data copy, so a restart of this unit can only check it.
if mountpoint -q /etc/wendyos
then
    if ! device_type_board "${DATA_ETC}/wendyos/device-type" > /dev/null
    then
        log_error "Device type is unusable and /etc/wendyos is already mounted; a reboot restores it"
        DEGRADED=1
    fi
elif ! restore_device_type /etc/wendyos/device-type "${DATA_ETC}/wendyos/device-type"
then
    # Not fatal here: without the network and enrollment mounts below the
    # device could not be reached to diagnose it.
    log_error "Device type remains unusable; continuing with configuration mounts"
    DEGRADED=1
fi

# Bind-mount entire /etc/wendyos/ directory
# This persists device-uuid, device-name, device-type, and any other
# identity files
if ! mountpoint -q /etc/wendyos
then
    log_info "Bind-mounting ${DATA_ETC}/wendyos → /etc/wendyos"
    mount --bind "${DATA_ETC}/wendyos" /etc/wendyos

    if mountpoint -q /etc/wendyos
    then
        log_info "Successfully mounted /etc/wendyos"
    else
        log_error "Failed to bind-mount /etc/wendyos"
        exit 1
    fi
else
    log_info "/etc/wendyos already mounted, skipping"
fi

# Refresh version.txt from the authoritative rootfs copy on every boot.
# The bind mount redirects /etc/wendyos/ to /data, so this cp writes
# through to /data/etc/wendyos/version.txt and stays current across OTA.
# Gated on the bind mount being active so we never dereference the
# rootfs symlink and try to write to the read-only /usr/lib/ target.
if mountpoint -q /etc/wendyos && [ -f /usr/lib/wendyos/version.txt ]
then
    log_info "Refreshing /etc/wendyos/version.txt from /usr/lib/wendyos/"
    if ! cp -p /usr/lib/wendyos/version.txt /etc/wendyos/version.txt
    then
        log_error "Failed to refresh /etc/wendyos/version.txt"
        DEGRADED=1
    fi
fi

# Same OTA-freshness refresh for the builder commit stamp (see version.txt above).
if mountpoint -q /etc/wendyos && [ -f /usr/lib/wendyos/commit ]
then
    log_info "Refreshing /etc/wendyos/commit from /usr/lib/wendyos/"
    if ! cp -p /usr/lib/wendyos/commit /etc/wendyos/commit
    then
        log_error "Failed to refresh /etc/wendyos/commit"
        DEGRADED=1
    fi
fi

# [Note]
# /etc/hostname is NOT bind-mounted because file-level bind mounts prevent atomic
# writes. hostnamectl uses rename() for atomic updates, which fails with EBUSY on
# bind-mounted files. Instead, hostname is derived data that gets regenerated on
# every boot from the persistent device-name in /etc/wendyos/device-name.
# This approach matches industry patterns (Docker, CoreOS, Balena) where derived
# identities are computed from persisted seed data.
#

# PHASE 2:
log_info "Phase 2: Setting up NetworkManager user connections persistence"

# Create directory structure for NetworkManager user connections
# Note: distro-managed profiles (usb-gadget.nmconnection) live in
# /usr/lib/NetworkManager/system-connections/ (read-only, on rootfs).
# This directory is only for user-added connections (WiFi, VPN, etc.)
# which NM writes to /etc/NetworkManager/system-connections/.
if [ ! -d "${DATA_ETC}/${NM_CONNECTIONS}" ]
then
    log_info "Creating ${DATA_ETC}/${NM_CONNECTIONS}/ for persistent user connections"
    mkdir -p "${DATA_ETC}/${NM_CONNECTIONS}"
    chmod 755 "${DATA_ETC}/${NM_CONNECTIONS}"
fi

# Migration: sync distro-managed profiles between /usr/lib and /data.
#
# Distro profiles live in /usr/lib/NetworkManager/system-connections/ (rootfs,
# read-only, updated on every OTA). User-added/modified profiles live in
# /data/etc/NetworkManager/system-connections/ (persistent, bind-mounted to /etc).
# NM gives /etc priority over /usr/lib for same-named files.
#
# Problem: if /data has a stale distro copy, it shadows the /usr/lib version
# and blocks OTA updates from taking effect. But if the user intentionally
# modified the profile via nmcli, we must preserve their changes.
#
# Solution: track the distro version hash (like dpkg conffiles). On each boot:
#   - If /data file hash matches the stored distro hash → not user-modified → remove
#   - If /data file hash differs from stored hash → user modified → keep
#   - Update the stored hash from the current /usr/lib version
#
NM_LIB_CONNECTIONS="/usr/lib/NetworkManager/system-connections"
NM_HASH_DIR="${DATA_ETC}/${NM_CONNECTIONS}/.distro-hashes"

# Migration runs with set +e so failures (disk full, I/O error) never abort the
# script before the bind mounts below are established. Migration is best-effort;
# bind mounts are critical for device operation.
if [ -d "${NM_LIB_CONNECTIONS}" ] && [ -d "${DATA_ETC}/${NM_CONNECTIONS}" ]
then
    set +e
    mkdir -p "${NM_HASH_DIR}" 2>/dev/null

    for lib_file in "${NM_LIB_CONNECTIONS}"/*.nmconnection
    do
        [ -f "${lib_file}" ] || continue
        local_name=$(basename "${lib_file}")
        data_file="${DATA_ETC}/${NM_CONNECTIONS}/${local_name}"
        hash_file="${NM_HASH_DIR}/${local_name}.sha256"

        if [ -f "${data_file}" ]
        then
            stored_hash=""
            if [ -f "${hash_file}" ]
            then
                stored_hash=$(cat "${hash_file}" 2>/dev/null) || stored_hash=""
            fi

            if [ -n "${stored_hash}" ]
            then
                # Hash file exists and is valid: compare /data file against
                # the stored distro hash. If they match, the user never
                # modified it → safe to remove.
                data_hash=$(sha256sum "${data_file}" 2>/dev/null | awk '{print $1}') || data_hash=""
                if [ -n "${data_hash}" ] && [ "${data_hash}" = "${stored_hash}" ]
                then
                    log_info "Removing stale distro profile from /data: ${local_name}"
                    rm -f "${data_file}"
                    rm -f "${data_file}.backup" "${data_file}~" "${data_file}.un~" \
                          "${DATA_ETC}/${NM_CONNECTIONS}/.${local_name}.un~"
                else
                    log_info "Keeping user-modified profile in /data: ${local_name}"
                fi
            else
                # No valid hash: first migration from the old system, or
                # hash file was corrupted (e.g., power loss during write).
                # The /data copy was originally installed by setup-etc-binds
                # (not user-created), so it is safe to remove.
                log_info "First migration — removing old distro profile from /data: ${local_name}"
                rm -f "${data_file}"
                rm -f "${data_file}.backup" "${data_file}~" "${data_file}.un~" \
                      "${DATA_ETC}/${NM_CONNECTIONS}/.${local_name}.un~"
            fi
        fi

        # Update the stored hash from the current /usr/lib version so the next
        # boot can detect whether the user has modified the profile.
        # Atomic write: write to temp file then rename to avoid corruption on
        # power failure.
        if sha256sum "${lib_file}" 2>/dev/null | awk '{print $1}' > "${hash_file}.tmp" 2>/dev/null
        then
            mv "${hash_file}.tmp" "${hash_file}" 2>/dev/null || \
                log_error "Failed to update hash for ${local_name}"
        else
            log_error "Failed to compute hash for ${local_name} (disk full?)"
            rm -f "${hash_file}.tmp" 2>/dev/null
        fi
    done

    set -e
fi

# Bind-mount NetworkManager system-connections directory
# This persists user-added connections (WiFi, VPN) across OTA updates.
# Distro profiles in /usr/lib/NetworkManager/system-connections/ are not
# affected — they come from the rootfs and are updated on every OTA.
if ! mountpoint -q "/etc/${NM_CONNECTIONS}"
then
    log_info "Bind-mounting ${DATA_ETC}/${NM_CONNECTIONS} → /etc/${NM_CONNECTIONS}"
    mount --bind "${DATA_ETC}/${NM_CONNECTIONS}" "/etc/${NM_CONNECTIONS}"

    if mountpoint -q "/etc/${NM_CONNECTIONS}"
    then
        log_info "Successfully mounted /etc/${NM_CONNECTIONS}"
    else
        log_error "Failed to bind-mount /etc/${NM_CONNECTIONS}"
        exit 1
    fi
else
    log_info "/etc/${NM_CONNECTIONS} already mounted, skipping"
fi

# PHASE 3: agent identity/enrollment state persistence (/etc/wendy-agent)
log_info "Phase 3: Setting up agent state persistence"

# Device key, PEMs, provisioning.json, clock floor, and the hostname set by
# 'wendy device rename'. Per-slot on the rootfs, so an A/B OTA unenrolls the
# device and reverts its name (WDY-1884). Bound as a directory, not per-file:
# the agent's PEM writes use rename(), which fails EBUSY on a bound file.
AGENT_DIR="/etc/wendy-agent"
DATA_AGENT="${DATA_ETC}/wendy-agent"

if ! mountpoint -q "${AGENT_DIR}"
then
    SEED_OK=1
    if [ ! -d "${DATA_AGENT}" ] && [ -n "$(ls -A "${AGENT_DIR}" 2>/dev/null)" ]
    then
        # Binding over live rootfs state would mask the only copy, so the seed
        # is load-bearing: on failure, skip the bind. Staged and renamed so an
        # interrupted copy cannot leave a half-populated ${DATA_AGENT}.
        log_info "Migrating existing ${AGENT_DIR} state to ${DATA_AGENT}"
        STAGE="${DATA_ETC}/.wendy-agent.incoming"
        rm -rf "${STAGE}"
        if cp -a "${AGENT_DIR}" "${STAGE}" && sync
        then
            mv "${STAGE}" "${DATA_AGENT}" || SEED_OK=0
        else
            SEED_OK=0
        fi
        rm -rf "${STAGE}"

        if [ "${SEED_OK}" -eq 1 ]
        then
            log_info "Migrated agent state to ${DATA_AGENT}"
        else
            log_error "Failed to migrate ${AGENT_DIR} to ${DATA_AGENT}; NOT binding (state stays on the rootfs)"
        fi

        # Rootfs copy is left in place: a rollback to a pre-fix slot has no bind
        # mount and would find no state.
    fi

    if [ "${SEED_OK}" -eq 1 ]
    then
        if [ ! -d "${DATA_AGENT}" ]
        then
            log_info "Creating ${DATA_AGENT} for persistent agent state"
            mkdir -p "${DATA_AGENT}"
        fi
        # Not a reason to skip the bind: without it the device is unenrolled.
        if ! chmod 700 "${DATA_AGENT}"
        then
            log_error "Failed to set the mode of ${DATA_AGENT}"
            DEGRADED=1
        fi
        mkdir -p "${AGENT_DIR}"

        log_info "Bind-mounting ${DATA_AGENT} → ${AGENT_DIR}"
        mount --bind "${DATA_AGENT}" "${AGENT_DIR}"

        if mountpoint -q "${AGENT_DIR}"
        then
            log_info "Successfully mounted ${AGENT_DIR}"
        else
            log_error "Failed to bind-mount ${AGENT_DIR}"
        fi
    fi
else
    log_info "${AGENT_DIR} already mounted, skipping"
fi

# Verification...
log_info "Verifying all bind mounts are active"

MOUNT_CHECKS=(
    "/etc/wendyos"
    "/etc/${NM_CONNECTIONS}"
    "/etc/wendy-agent"
)

FAILED=0
for mount_point in "${MOUNT_CHECKS[@]}"
do
    if mountpoint -q "${mount_point}"
    then
        log_info "✓ ${mount_point} is mounted"
    else
        log_error "✗ ${mount_point} is NOT mounted"
        FAILED=1
    fi
done

if [ ${FAILED} -eq 0 ] && [ ${DEGRADED} -eq 0 ]
then
    log_info "All bind mounts successfully configured"
    exit 0
elif [ ${FAILED} -eq 0 ]
then
    log_error "Bind mounts are active, but an identity file could not be written, check logs"
    exit 1
else
    log_error "Some bind mounts failed, check logs"
    exit 1
fi
