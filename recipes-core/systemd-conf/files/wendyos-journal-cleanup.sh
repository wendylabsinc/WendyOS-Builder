#!/bin/sh
# wendyos-journal-cleanup <journal folder> <limit in MiB> [machine-id file]
# Every OS update starts a new machine ID, and journald limits only the folder of
# the current one. Keep the folder that was in use last, and more of them while they
# fit into the limit. Delete the rest.
set -eu
limit=$(($2 * 1024))
id=$(cat "${3:-/etc/machine-id}")
case $id in
'' | *[!0-9a-f]*)
    echo "This device has no machine ID, nothing deleted" >&2
    exit 1
    ;;
esac

cd "$1"
used=0
# journald writes to system.journal, which does not change the date of the folder.
for old in *; do
    echo "$(stat -c %Y "$old/system.journal" 2>/dev/null || echo 0) $old"
done | sort -rn | cut -d' ' -f2- | grep -xE '[0-9a-f]{32}' | grep -vxF "$id" | while read -r old; do
    size=$(du -sk "$old" | cut -f1)
    if [ "$used" -gt 0 ] && [ $((used + size)) -gt "$limit" ]; then
        rm -rf "./$old"
        echo "Deleted the logs of an older OS version: $old, $((size / 1024)) MiB"
        used=$limit # older ones must go too
    else
        used=$((used + size))
    fi
done
