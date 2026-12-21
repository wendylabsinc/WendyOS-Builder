SUMMARY = "The /data device: what it is, preparing it, and when it is ready to mount"
DESCRIPTION = "Owns the whole life of the /data device up to the mount: naming it, \
    deciding what it is, preparing it, and the ordering around the mount itself. \
    The udev rules give it one name, the /dev/wendyos/data alias, which points at \
    the persistent /data device whether it is a plain partition or an unlocked \
    LUKS mapper. A .mount unit's What= is a fixed string, so one image can only \
    mount /data both ways if the device path itself varies. The alias provides \
    that, and being a udev symlink it also gets a .device unit the mount can wait \
    on. Beside the rules it holds the /data resolver, which decides on every boot \
    whether /data is plain, encrypted or about to be converted, grows the \
    partition to fill the disk and makes sure a plain one carries a filesystem \
    the kernel can mount; root-disk-part, which names the partition called data \
    on the disk / is mounted from, so the rules and the resolver never pick a \
    second disk's /data; rules that use the same check to give the /config \
    and /boot partitions on that disk the /dev/wendyos/config and \
    /dev/wendyos/boot links; the online resize2fs that finishes the grow \
    after the mount; and the data.mount drop-in that \
    keeps the mount out of the way while a conversion runs. All of it but the \
    /boot link rule ships on every board, so it cannot live in data-crypt, \
    which is installed only when WENDYOS_DATA_ENCRYPTED is 1, nor in \
    wendyos-data-setup, which the x86, RPi and VM images remove."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

# 99-wendyos-boot.rules is installed only on a board that states
# WENDYOS_BOOT_PARTNAME, the GPT name of its boot partition. A board that
# states none gets no rule.
SRC_URI = " \
    file://99-wendyos-data.rules \
    file://99-wendyos-config.rules \
    file://99-wendyos-boot.rules \
    file://wendyos-data.sh \
    file://root-disk-part \
    file://wendyos-data.service \
    file://wendyos-data-resize.service \
    file://10-conversion.conf \
    file://10-device.conf \
    "

# MBR has no partition names, so the GPT rule cannot match on rpi3. Its extra
# rule matches the filesystem label instead, which is weaker, so it ships only
# on the board that needs it. The service drop-in beside it is the same story
# one layer up: the device the GPT drop-in waits for cannot exist on MBR, so
# that board waits on the alias instead (see 10-device-mbr.conf). Both pinned
# to :raspberrypi3-64 to mirror the override used in rpi-base-files.inc (see
# the comment there).
SRC_URI:append:raspberrypi3-64 = " \
    file://99-wendyos-data-mbr.rules \
    file://10-device-mbr.conf \
    "

# The package contents differ per machine. Without this the package is shared
# across every board of the same tune, and sstate could hand an rpi4/rpi5 build
# the rpi3 variant, or the other way round.
PACKAGE_ARCH = "${MACHINE_ARCH}"

S = "${UNPACKDIR}"

inherit systemd

# The resolver is pulled in by data.mount through its own [Install] section
# (WantedBy=data.mount), never by a Requires= on the mount, so all this does is
# create that symlink at image build time. The online resize is WantedBy=
# multi-user.target, so each A/B slot wants it in the ordinary way.
SYSTEMD_SERVICE:${PN} = "wendyos-data.service wendyos-data-resize.service"

# The name goes into a udev match, where * ? [ ] and | are patterns, and into
# shell command lines: here, in wendyos-partition-conf and in wic. So only plain
# characters are accepted, and no more than the 36 a GPT name holds, because the
# partition tools cut a longer name short without an error. This is the only
# check of the value, also for those other readers. It runs when the recipe is
# read and not in a task: there the shell has already run a $(...) in the value
# before any test sees it.
python () {
    import re
    name = d.getVar('WENDYOS_BOOT_PARTNAME') or ''
    if not re.fullmatch('[A-Za-z0-9_-]{0,36}', name):
        bb.fatal("WENDYOS_BOOT_PARTNAME '%s' may hold only letters, digits, '_' and '-', and 36 of them at most" % name)
}

do_install() {
    install -d ${D}${sysconfdir}/udev/rules.d
    install -m 0644 ${UNPACKDIR}/99-wendyos-data.rules ${D}${sysconfdir}/udev/rules.d/
    install -m 0644 ${UNPACKDIR}/99-wendyos-config.rules ${D}${sysconfdir}/udev/rules.d/

    if [ -n "${WENDYOS_BOOT_PARTNAME}" ]; then
        sed 's|@WENDYOS_BOOT_PARTNAME@|${WENDYOS_BOOT_PARTNAME}|g' \
            ${UNPACKDIR}/99-wendyos-boot.rules \
            > ${D}${sysconfdir}/udev/rules.d/99-wendyos-boot.rules
        chmod 0644 ${D}${sysconfdir}/udev/rules.d/99-wendyos-boot.rules
    fi

    install -d ${D}${sbindir}
    install -m 0755 ${UNPACKDIR}/wendyos-data.sh ${D}${sbindir}/wendyos-data.sh
    install -m 0755 ${UNPACKDIR}/root-disk-part ${D}${sbindir}/root-disk-part

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${UNPACKDIR}/wendyos-data.service ${D}${systemd_system_unitdir}/wendyos-data.service
    install -m 0644 ${UNPACKDIR}/wendyos-data-resize.service ${D}${systemd_system_unitdir}/wendyos-data-resize.service

    install -d ${D}${systemd_system_unitdir}/data.mount.d
    install -m 0644 ${UNPACKDIR}/10-conversion.conf ${D}${systemd_system_unitdir}/data.mount.d/10-conversion.conf

    install -d ${D}${systemd_system_unitdir}/wendyos-data.service.d
    install -m 0644 ${UNPACKDIR}/10-device.conf ${D}${systemd_system_unitdir}/wendyos-data.service.d/10-device.conf
}

do_install:append:raspberrypi3-64() {
    install -m 0644 ${UNPACKDIR}/99-wendyos-data-mbr.rules ${D}${sysconfdir}/udev/rules.d/

    # MBR has no GPT partition name, so the device the GPT drop-in waits for
    # can never appear here and the wait would only stall the boot. Replace it
    # rather than drop it: with no drop-in at all the service has no device
    # wait of any kind and races udev's coldplug, which is the race WDY-1888
    # came out of. Overrides are additive, so "this board gets the other file"
    # has to be written as install, remove, install.
    rm -f ${D}${systemd_system_unitdir}/wendyos-data.service.d/10-device.conf
    install -m 0644 ${UNPACKDIR}/10-device-mbr.conf ${D}${systemd_system_unitdir}/wendyos-data.service.d/10-device-mbr.conf
}

FILES:${PN} = " \
    ${sysconfdir}/udev/rules.d/99-wendyos-data.rules \
    ${sysconfdir}/udev/rules.d/99-wendyos-config.rules \
    ${sysconfdir}/udev/rules.d/99-wendyos-boot.rules \
    ${sbindir}/wendyos-data.sh \
    ${sbindir}/root-disk-part \
    ${systemd_system_unitdir}/wendyos-data.service \
    ${systemd_system_unitdir}/wendyos-data-resize.service \
    ${systemd_system_unitdir}/data.mount.d/10-conversion.conf \
    ${systemd_system_unitdir}/wendyos-data.service.d/10-device.conf \
    "
FILES:${PN}:append:raspberrypi3-64 = " \
    ${sysconfdir}/udev/rules.d/99-wendyos-data-mbr.rules \
    ${systemd_system_unitdir}/wendyos-data.service.d/10-device-mbr.conf \
    "

# What the resolver needs on EVERY board. Reading the device: coreutils
# (basename, readlink, cat, cut, head, date, tr, sync), util-linux-blkid (the
# filesystem probe), util-linux-wipefs (erasing a stale or unfinished LUKS
# header, or a previous installation's filesystem ahead of the grow, both of
# which any board can meet) and udev (udevadm settle, and udevadm wait for the
# TPM device, which needs systemd 251 or later).
#
# Preparing it, all of which the resolver now does itself (C57) and none of
# which is optional, because it runs on every board and on every boot:
# util-linux-sfdisk for sfdisk --relocate (moving the GPT backup header),
# parted for parted and partprobe, e2fsprogs-mke2fs for the mkfs.ext4 that
# makes a filesystem on a partition that carries no signature at all,
# e2fsprogs-e2fsck for the clean-flag fsck before the mount, e2fsprogs-resize2fs
# for the online resize afterwards, and util-linux-blockdev for the device size
# the stale-superblock guard compares the superblock against. coreutils appears
# in both lists: it also provides the `timeout` that bounds each of those tools
# (C59), and it outranks busybox's for the alternative (priority 100 against
# 50), which is what makes timeout's exit 124 the status the script actually
# sees.
#

# util-linux-sfdisk is also used to READ the partition table, with `sfdisk -d`:
# which label it carries, and whether it has an MBR extended container that has
# to be grown before the logical /data inside it can grow. Only raspberrypi3-64
# has such a container, but the recipe ships fleet-wide and the script is one
# program on every board, so the dependency does too. The dump is also what
# keeps the relocate off an MBR disk, where there is no GPT backup header to
# move.
#
# e2fsprogs-dumpe2fs is what makes that guard work at all, and its absence is
# the expensive one: with no dumpe2fs the superblock cannot be read, the guard
# reads that as "does not fit", and the script falls through to mkfs.ext4 -F on
# a perfectly good /data. wendyos-data-setup made it an explicit RDEPENDS for
# exactly this reason.
#
# awk is NOT here, and that is a decision left open rather than one taken: the
# script's one awk reads the MBR extended container out of the `sfdisk -d`
# dump, and declaring it would mean picking busybox over gawk for every board.
# The script checks for it at runtime and warns, naming the consequence, so its
# absence shows up in the journal instead of as a /data that quietly stays
# small.
#
# util-linux-findmnt is for root-disk-part, which every /data lookup goes
# through: the resolver, the alias rule in 99-wendyos-data.rules and
# data-recovery-key. The /config and /boot link rules in 99-wendyos-config.rules
# and 99-wendyos-boot.rules use it too. findmnt is how it learns which device /
# is mounted from. busybox has no findmnt, so nothing else can stand in for it.
# It usually arrives anyway, as an RRECOMMENDS of the util-linux metapackage
# (see blkdiscard below), but without it the GPT boards lose their links:
# neither /data nor /config mounts, nor /boot where fstab mounts it through
# /dev/wendyos/boot, and the board then cannot take an update.
# So it is declared rather than left to a recommendation.
#
# The crypt stack is deliberately NOT here. cryptsetup and systemd-crypt are
# installed only where WENDYOS_DATA_ENCRYPTED is 1, through the per-board image
# includes, while this recipe ships fleet-wide including RPi, which can never
# encrypt. Depending on them here would drag the whole stack onto every board.
# The resolver looks each one up at runtime and reports no_support when they
# are missing.
#
# blkdiscard is the exception and used to be listed above as though it were
# gated too. It is not: oe-core appends every split util-linux binary package
# to RRECOMMENDS of the util-linux metapackage (oe-core's util-linux recipe), and
# packagegroup-wendyos-base pulls util-linux, so util-linux-blkdiscard lands on
# every board whatever WENDYOS_DATA_ENCRYPTED says. Confirmed on a Thor built
# at the default: cryptsetup and systemd-cryptenroll absent, blkdiscard present
# at /sbin/blkdiscard. data-crypt declaring it stays correct and is worth
# keeping -- an RRECOMMENDS is not a guarantee, and NO_RECOMMENDATIONS would
# remove it. Nothing in the resolver breaks either way: the missing-tools check
# only consults blkdiscard when the erase is enabled, and cryptsetup is absent
# on such a board regardless, so no_support still fires.
RDEPENDS:${PN} = " \
    coreutils \
    e2fsprogs-dumpe2fs \
    e2fsprogs-e2fsck \
    e2fsprogs-mke2fs \
    e2fsprogs-resize2fs \
    parted \
    udev \
    util-linux-blkid \
    util-linux-blockdev \
    util-linux-findmnt \
    util-linux-sfdisk \
    util-linux-wipefs \
    "
