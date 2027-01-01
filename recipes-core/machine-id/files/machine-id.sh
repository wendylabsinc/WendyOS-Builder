#!/bin/sh
# Stores the running machine ID on /config. At the next boot a step in the
# initramfs hands it to systemd (the file machineid of this recipe).
#
# A valid stored ID is never replaced: it is the ID the device keeps.
#
# /config must be on the disk of the root. An fstab entry with LABEL= mounts it
# from any disk, and the ID must not go to the card of another device.
set -u

config_dir=/config
running_file=/etc/machine-id
stored_file=$config_dir/@@MACHINE_ID_FILE@@
tmp_file=$stored_file.tmp
dev_block=/sys/dev/block

log() {
    echo "machine-id: $*"
}

fail() {
    log "ERROR: $*"
    rm -f "$tmp_file" 2>/dev/null
    exit 1
}

# The same rule as machineid_valid in the initramfs step.
valid() {
    case "$1" in
        *[!0123456789abcdef]*)
            return 1
            ;;
        *[!0]*)
            ;;
        *)
            return 1
            ;;
    esac
    [ "${#1}" -eq 32 ]
}

# Sets disk to the /sys folder of the disk that holds the filesystem on $1.
# Never calls fail, which removes a file on /config: it may be another device's.
find_disk() {
    majmin=$(mountpoint -d "$1" 2>/dev/null)
    case "$majmin" in
        *[!0-9:]* | :* | *: | *:*:*)
            majmin=""
            ;;
        *:*)
            ;;
        *)
            majmin=""
            ;;
    esac
    if [ -z "$majmin" ]; then
        log "ERROR: cannot read the device number of $1: the machine ID is not stored"
        return 1
    fi

    part=$(readlink -f "$dev_block/$majmin" 2>/dev/null)
    if [ ! -d "$part" ]; then
        log "ERROR: cannot follow $dev_block/$majmin, the device of $1: the machine ID is not stored"
        return 1
    fi
    if [ ! -f "$part/partition" ]; then
        log "ERROR: $1 is on ${part##*/} ($majmin), which is not a disk partition: the machine ID is not stored"
        return 1
    fi

    disk=${part%/*}
}

if ! mountpoint -q "$config_dir"; then
    log "$config_dir is not mounted: the machine ID is not stored"
    exit 0
fi

find_disk / || exit 1
root_disk=$disk
find_disk "$config_dir" || exit 1
if [ "$disk" != "$root_disk" ]; then
    log "ERROR: $config_dir is on the disk ${disk##*/} and / is on ${root_disk##*/}: the machine ID is not stored"
    exit 1
fi

running=$(cat "$running_file" 2>/dev/null)
if ! valid "$running"; then
    log "ERROR: $running_file holds no valid machine ID: '$running'"
    exit 1
fi
log "running machine ID: $running"

if [ -e "$stored_file" ]; then
    # A file that cannot be read may hold a valid ID, so it stays. A folder goes
    # on to the rename, which reports it.
    if ! stored=$(cat "$stored_file" 2>/dev/null) && [ -f "$stored_file" ]; then
        log "ERROR: cannot read $stored_file: it is left as it is"
        exit 1
    fi

    if valid "$stored"; then
        if [ "$stored" = "$running" ]; then
            log "already stored in $stored_file"
        else
            log "WARNING: $stored_file holds $stored, the running ID is $running: the stored one is kept"
        fi
        exit 0
    fi
    log "$stored_file holds no valid machine ID: storing the running one"
else
    log "no $stored_file: storing the running machine ID"
fi

log "writing $tmp_file"
echo "$running" 2>/dev/null >"$tmp_file" || fail "cannot write $tmp_file"

# With a name: sync without one ends with 0 also after an error.
sync "$tmp_file" || fail "sync failed after writing $tmp_file"

# -T: a folder with the name of the target is an error, not a place to move into.
mv -fT "$tmp_file" "$stored_file" || fail "cannot rename $tmp_file to $stored_file"

# Both names: on FAT the folder alone leaves a file of size 0 after a power cut.
sync "$stored_file" "$config_dir" || fail "sync failed after the rename to $stored_file"
log "stored the running machine ID in $stored_file"
