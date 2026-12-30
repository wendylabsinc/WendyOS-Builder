
DESCRIPTION = "WendyOS Image"
LICENSE = "MIT"

inherit core-image mesh-kernel-check kernel-artifact-names
inherit mesh-local-policy-check

DISTRO_FEATURES:append = " systemd"
VIRTUAL-RUNTIME_init_manager = "systemd"

# Make this image also produce an ext4 alongside tegraflash
IMAGE_FSTYPES += " ext4"

# Release-style naming for this image:
# - IMAGE_VERSION_SUFFIX is a common pattern to carry a release tag.
# - If unset, it falls back to DISTRO_VERSION.
IMAGE_VERSION_SUFFIX ?= "${DISTRO_VERSION}"

# Image features applied when WENDYOS_DEBUG = "1". The default holds none.
# Formerly this bundle carried empty-root-password, allow-empty-password,
# allow-root-login and post-install-logging (the individual features behind
# the legacy `debug-tweaks` alias, which oe-core has removed from
# IMAGE_FEATURES[validitems]). The root/empty-password features
# were deliberately dropped: direct root login is now disabled on every image,
# debug included. With empty-root-password gone, OE-core's
# zap_empty_root_password rewrites the empty root entry to `root:*:` (a locked
# account with no valid password) on all builds, and no allow-root-login means
# sshd is never told PermitRootLogin yes. post-install-logging was dropped
# because only the program run-postinsts reads its settings file, and
# check_first_boot_scripts keeps that program out of the image. A downstream
# build that genuinely needs the root and password features back sets
# WENDYOS_DEBUG_FEATURES in local.conf.
WENDYOS_DEBUG_FEATURES ?= ""
IMAGE_FEATURES += "${@oe.utils.ifelse(d.getVar('WENDYOS_DEBUG') == '1', d.getVar('WENDYOS_DEBUG_FEATURES'), '')}"

# Local interactive login is an attack surface on a product device, so every
# getty is disabled by default and each console type is separately opt-in. A
# login prompt does not open root: root stays locked (root:*: on every image via
# zap_empty_root_password), and wendy has no password until one is set on the
# device. A local debug build is the exception: wendy has the password "wendy"
# there (wendyos-user). Only WENDYOS_CONSOLE_AUTOLOGIN = "1" opens a root shell
# on these consoles (enable_console_autologin below). bootstrap.sh --debug and
# the CI PR profile turn both logins on; nightly and release builds keep both
# off.
#
#   getty@ + autovt@ (+ logind auto-VTs)       -> monitor/keyboard VT login
#                                                 WENDYOS_ENABLE_VT_LOGIN (default 0)
#   serial-getty@<port> (from SERIAL_CONSOLES, -> named serial login
#       and systemd-getty-generator's on every    WENDYOS_ENABLE_UART_LOGIN (default 0)
#       serial console= and hvc0)
#   console-getty (login on /dev/console)      -> the LAST console= on the
#       cmdline, which is NOT the serial port everywhere, as this comment
#       used to claim. Measured on jetson-agx-orin 2026-10-04: Tegra and x86
#       both end their cmdline console=tty0, so /dev/console is the VT on
#       both. Grouped per board via WENDYOS_CONSOLE_LOGIN_TYPE so the
#       operator's UART/VT choice governs the login they actually get.
#       That grouping is harmless rather than load-bearing on the boards with
#       a real UART login, because Tegra and RPi both set SERIAL_CONSOLES
#       (meta-tegra tegra234.inc:9 ttyTCU0 and tegra264.inc:13 ttyUTC0; ttyS0
#       on rpi3/rpi4 and ttyAMA0 on rpi5), so their serial login comes from
#       serial-getty@ and not from console-getty. RPi's own /dev/console was
#       not measured.
#       The same fact is why a recovery key written to /dev/console on a
#       Jetson reaches nobody.
#
# The kernel `console=` bootarg itself (boot + printk output) is set per board
# and independent of these knobs. A serial console= still gets a login, from
# systemd-getty-generator, unless disable_uart_login masks that generator.
#
# Masking is fatal: systemd's 90-systemd.preset enables getty@/serial-getty@ and
# the rootfs preset-all pass rejects "enable a masked unit". So preset-disable
# (a 10- file beats 90-) + drop any enablement symlinks; VT additionally zeroes
# logind's auto-VTs (stops the autovt@ VT-switch spawns a preset can't reach).

# console-getty logs in on /dev/console, whose identity is board-specific and
# is NOT always the UART: Qualcomm boots console=ttyMSM0 alone so it really is
# the serial port, while Tegra and x86 both end their cmdline console=tty0 and
# so land on the VT (measured 2026-10-04). Tegra is grouped with UART anyway
# because its real serial login is serial-getty@ from SERIAL_CONSOLES, and the
# operator's UART choice should govern both together.
WENDYOS_CONSOLE_LOGIN_TYPE ?= "uart"
WENDYOS_CONSOLE_LOGIN_TYPE:x86-wendyos = "vt"

disable_vt_login() {
    rm -f ${IMAGE_ROOTFS}${sysconfdir}/systemd/system/getty.target.wants/getty@*.service
    install -d ${IMAGE_ROOTFS}${systemd_unitdir}/system-preset
    printf 'disable getty@.service\ndisable autovt@.service\n' \
        > ${IMAGE_ROOTFS}${systemd_unitdir}/system-preset/10-wendyos-no-vt-login.preset
    install -d ${IMAGE_ROOTFS}${systemd_unitdir}/logind.conf.d
    printf '[Login]\nNAutoVTs=0\nReserveVT=0\n' \
        > ${IMAGE_ROOTFS}${systemd_unitdir}/logind.conf.d/10-wendyos-no-autovt.conf
}

disable_uart_login() {
    rm -f ${IMAGE_ROOTFS}${sysconfdir}/systemd/system/getty.target.wants/serial-getty@*.service
    install -d ${IMAGE_ROOTFS}${systemd_unitdir}/system-preset
    printf 'disable serial-getty@.service\n' \
        > ${IMAGE_ROOTFS}${systemd_unitdir}/system-preset/10-wendyos-no-uart-login.preset
    # systemd-getty-generator adds serial-getty@ from /run at boot, where no preset
    # reaches. It is not a unit, so masking it is safe (systemd.generator(7)).
    install -d ${IMAGE_ROOTFS}${sysconfdir}/systemd/system-generators
    ln -sf /dev/null ${IMAGE_ROOTFS}${sysconfdir}/systemd/system-generators/systemd-getty-generator
}

disable_console_getty() {
    rm -f ${IMAGE_ROOTFS}${sysconfdir}/systemd/system/getty.target.wants/console-getty.service
    install -d ${IMAGE_ROOTFS}${systemd_unitdir}/system-preset
    printf 'disable console-getty.service\n' \
        > ${IMAGE_ROOTFS}${systemd_unitdir}/system-preset/10-wendyos-no-console-getty.preset
}

# console-getty is governed by the knob matching its board grouping.
WENDYOS_CONSOLE_GETTY_KNOB = "${@d.getVar('WENDYOS_ENABLE_VT_LOGIN') if d.getVar('WENDYOS_CONSOLE_LOGIN_TYPE') == 'vt' else d.getVar('WENDYOS_ENABLE_UART_LOGIN')}"

# Each gate bakes its command in/out, so the do_rootfs signature tracks the knob
# and the image rebuilds when a knob changes.
ROOTFS_POSTPROCESS_COMMAND += "${@oe.utils.ifelse(d.getVar('WENDYOS_ENABLE_VT_LOGIN') == '1', '', 'disable_vt_login')}"
ROOTFS_POSTPROCESS_COMMAND += "${@oe.utils.ifelse(d.getVar('WENDYOS_ENABLE_UART_LOGIN') == '1', '', 'disable_uart_login')}"
ROOTFS_POSTPROCESS_COMMAND += "${@oe.utils.ifelse(d.getVar('WENDYOS_CONSOLE_GETTY_KNOB') == '1', '', 'disable_console_getty')}"

# CI pull-request builds only: every getty imports agetty.*, so the consoles
# open a root shell with no login. It is the way in when the agent or network is
# down.
enable_console_autologin() {
    install -d ${IMAGE_ROOTFS}${nonarch_libdir}/credstore
    printf 'root' > ${IMAGE_ROOTFS}${nonarch_libdir}/credstore/agetty.autologin
    chmod 0600 ${IMAGE_ROOTFS}${nonarch_libdir}/credstore/agetty.autologin
}

# WENDYOS_DEBUG alone is not enough: CI also sets it on every nightly build.
# Local debug builds are refused too: they get the password "wendy" instead.
python () {
    if d.getVar('WENDYOS_CONSOLE_AUTOLOGIN') != '1':
        return
    kind = d.getVar('WENDYOS_BUILD_KIND')
    if d.getVar('WENDYOS_DEBUG') != '1' or kind != 'pr':
        bb.fatal('WENDYOS_CONSOLE_AUTOLOGIN = "1" is for CI pull-request builds only: it needs WENDYOS_DEBUG = "1" and WENDYOS_BUILD_KIND "pr" (got %r)' % kind)
    if d.getVar('WENDYOS_ENABLE_UART_LOGIN') != '1' and d.getVar('WENDYOS_ENABLE_VT_LOGIN') != '1':
        bb.fatal('WENDYOS_CONSOLE_AUTOLOGIN = "1" needs WENDYOS_ENABLE_UART_LOGIN or WENDYOS_ENABLE_VT_LOGIN = "1"')
}

ROOTFS_POSTPROCESS_COMMAND += "${@oe.utils.ifelse(d.getVar('WENDYOS_CONSOLE_AUTOLOGIN') == '1', 'enable_console_autologin', '')}"

# Stamp build provenance onto the console boot screen (base-files' /etc/issue,
# shown under the WendyOS logo before the login prompt). The build tag/ID is
# shown on every build; the builder commit is added only on PR builds, keyed on
# the CI version tag (WENDYOS_BUILD_VERSION = "pr-<N>" on pull_request, else
# nightly-<ts> / X.Y.Z). WENDYOS_BUILD_* come from auto.conf on CI and fall back
# to DISTRO_VERSION / "" locally (common.inc). Runs after base-files installs
# /etc/issue, so the file is present to append to.
stamp_boot_screen() {
    issue="${IMAGE_ROOTFS}${sysconfdir}/issue"
    [ -f "$issue" ] || return 0
    printf 'Build: %s\n' "${WENDYOS_BUILD_VERSION}" >> "$issue"
    case "${WENDYOS_BUILD_VERSION}" in
        pr-*) [ -n "${WENDYOS_BUILD_COMMIT}" ] && printf 'Commit: %s\n' "${WENDYOS_BUILD_COMMIT}" >> "$issue" ;;
    esac
}
ROOTFS_POSTPROCESS_COMMAND += "stamp_boot_screen"

# Ship the two markers that tell systemd the image needs no first-boot update.
# Without them, the first boot of a newly written slot runs ldconfig.service and
# systemd-update-done, among others. Those write /etc/ld.so.cache and
# /etc/.updated, and with the /etc overlay those writes are kept on /data, where
# they hide the caches of every later image. systemd-update-done always writes
# both markers, so both must ship.
#
# systemd skips the update when a marker is not older than /usr. oe-core's
# reproducible_final_image_task runs after this step, in do_image, and gives
# every file in the root filesystem the same whole-second date, so both
# markers get exactly the date of /usr.
ship_update_markers() {
    touch ${IMAGE_ROOTFS}${sysconfdir}/.updated
    touch ${IMAGE_ROOTFS}${localstatedir}/.updated
}

ROOTFS_POSTPROCESS_COMMAND += "ship_update_markers"

# Write every user, group and membership of the image to users.conf, in
# sysusers.d format. The /etc overlay's 10-data.conf runs systemd-sysusers with
# this file at boot, so the path must match. Keep it out of the sysusers.d
# folders: there its lines would conflict with the packages' own lines for the
# same names. One line systemd-sysusers rejects makes it reject the whole file,
# so check every value here.
python write_image_users () {
    import glob
    import os
    import re

    rootfs = d.getVar('IMAGE_ROOTFS')
    dropin = rootfs + d.getVar('systemd_system_unitdir') + '/systemd-confext.service.d/10-data.conf'
    if not os.path.exists(dropin):
        bb.note('write_image_users: no %s, so no /etc overlay and no users.conf' % dropin)
        return

    def fail(path, n, line, why):
        bb.fatal('write_image_users: line %d of %s: %s: %r' % (n, path, why, line))

    def read_table(path, nfields):
        rows = []
        with open(path) as f:
            for n, line in enumerate(f, 1):
                line = line.rstrip('\n')
                if not line:
                    continue
                fields = line.split(':')
                if len(fields) != nfields:
                    fail(path, n, line, 'wrong number of fields')
                if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]{0,30}', fields[0]):
                    fail(path, n, line, 'systemd-sysusers does not accept this name')
                if not fields[2].isdigit() or (nfields == 7 and not fields[3].isdigit()):
                    fail(path, n, line, 'the user or group number is not a number')
                rows.append((n, line, fields))
        return rows

    # systemd-sysusers expands % specifiers in every field.
    def quote_gecos(path, n, line, s):
        if not s:
            return '-'
        if re.search(r'[\x00-\x1f\x7f]', s):
            fail(path, n, line, 'control character in the comment field')
        return '"%s"' % s.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%')

    def check_path(path, n, line, s):
        if not s:
            return '-'
        if not re.fullmatch(r'/[^\s"\'\\\x00-\x1f\x7f]*', s) or '..' in s.split('/'):
            fail(path, n, line, 'systemd-sysusers does not accept the home folder or shell %r' % s)
        return s.replace('%', '%%')

    # Keep the packages' choice to lock an account.
    locked = set()
    for conf in sorted(glob.glob(rootfs + d.getVar('nonarch_libdir') + '/sysusers.d/*.conf')):
        with open(conf) as f:
            for line in f:
                words = line.split()
                if len(words) >= 2 and words[0] == 'u!':
                    locked.add(words[1])

    group_path = rootfs + '/etc/group'
    passwd_path = rootfs + '/etc/passwd'
    groups = read_table(group_path, 4)
    users = read_table(passwd_path, 7)
    user_names = set(fields[0] for n, line, fields in users)

    out = []
    for n, line, fields in groups:
        out.append('g %s %s' % (fields[0], fields[2]))
    for n, line, fields in users:
        name, _, uid, gid, gecos, home, shell = fields
        out.append('%s %s %s:%s %s %s %s' % (
            'u!' if name in locked else 'u', name, uid, gid,
            quote_gecos(passwd_path, n, line, gecos),
            check_path(passwd_path, n, line, home),
            check_path(passwd_path, n, line, shell)))
    for n, line, fields in groups:
        for member in filter(None, fields[3].split(',')):
            # systemd-sysusers would create a missing member with a number of
            # its own choice. The image has no such user, so neither should
            # the device.
            if member not in user_names:
                bb.warn('write_image_users: group %s lists %s, which is not a user in %s; leaving it out' % (fields[0], member, passwd_path))
                continue
            out.append('m %s %s' % (member, fields[0]))

    dest = rootfs + d.getVar('nonarch_libdir') + '/wendyos/users.conf'
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, 'w') as f:
        f.write('\n'.join(out) + '\n')
    os.chmod(dest, 0o644)
}

ROOTFS_POSTPROCESS_COMMAND += "write_image_users"

# wendyos-data.service orders itself around two systemd instance units whose
# names it spells out in full, systemd-fsck@dev-wendyos-data.service and
# blockdev@dev-wendyos-data.target. Both names are derived from the /data
# device path. Change the path and the names stop matching anything, the boot
# ordering quietly turns into a no-op and nothing reports it -- systemd has no
# complaint about ordering against a unit nobody ever instantiates.
#
# Neither instance exists until systemd builds it at boot, so a build-time
# check can only compare strings. That is the whole point: the drift being
# guarded against is a drift of the string.
#
# Finding the path is option A, reading it back out of the finished rootfs from
# the two places that decide it. fstab carries a /data line on x86, VM, every
# RPi and Rockchip. data.mount is the only source on Tegra and Qualcomm, which
# have no /data fstab line at all -- the rpi, x86, vm and rockchip image incs
# remove the data-mount package, the other two keep it. No board has both, so
# two answers that disagree are a defect rather than a board variant.
check_data_ordering() {
    data_fstab="${IMAGE_ROOTFS}${sysconfdir}/fstab"
    data_unit="${IMAGE_ROOTFS}${systemd_system_unitdir}/data.mount"
    data_service="${IMAGE_ROOTFS}${systemd_system_unitdir}/wendyos-data.service"

    # awk for every read below, never grep. do_rootfs runs under `set -e` and
    # grep exits 1 when it selects nothing, so an ordinary "no match" would
    # kill the task before this function could say anything useful. awk exits 0
    # either way and the caller decides what the empty answer means.
    data_fstab_dev=""
    if [ -f "$data_fstab" ]; then
        data_fstab_dev=$(awk '
            { line = $0; sub(/^[ \t]+/, "", line) }
            line ~ /^#/ { next }
            $2 == "/data" { print $1 }
        ' "$data_fstab")
    fi

    data_unit_dev=""
    if [ -f "$data_unit" ]; then
        data_unit_dev=$(awk '
            { line = $0; sub(/^[ \t]+/, "", line); sub(/[ \t]+$/, "", line) }
            line ~ /^[#;]/ { next }
            line ~ /^What[ \t]*=/ { sub(/^What[ \t]*=[ \t]*/, "", line); print line }
        ' "$data_unit")
    fi

    if [ -z "$data_fstab_dev" ] && [ -z "$data_unit_dev" ]; then
        bbfatal "check_data_ordering: found no /data device path in the image." \
                "Looked for a line with mount point /data in $data_fstab and for What= in $data_unit; neither file gave one."
    fi
    if [ -n "$data_fstab_dev" ] && [ -n "$data_unit_dev" ] && [ "$data_fstab_dev" != "$data_unit_dev" ]; then
        bbfatal "check_data_ordering: the two /data device paths disagree." \
                "$data_fstab says '$data_fstab_dev', $data_unit says '$data_unit_dev'." \
                "No board should carry both, so one of them is wrong."
    fi
    if [ -n "$data_fstab_dev" ]; then
        data_dev="$data_fstab_dev"
        data_src="$data_fstab"
    else
        data_dev="$data_unit_dev"
        data_src="$data_unit"
    fi

    # Derive the instance name the way systemd does: drop the leading slash,
    # turn every other slash into a dash. systemd-escape is a target binary and
    # is not on the build host, so this is done by hand -- and the plain rule
    # only holds while the path carries nothing that needs hex escaping. Refuse
    # anything outside that set instead of guessing. A name that looks right and
    # matches no unit is the exact failure this guard exists to catch, so
    # producing one here would defeat the check.
    case "$data_dev" in
        /*) ;;
        *) bbfatal "check_data_ordering: '$data_dev' (from $data_src) is not an absolute path, so no systemd instance name can be derived from it." ;;
    esac
    case "$data_dev" in
        *[!A-Za-z0-9:_./]*) bbfatal "check_data_ordering: '$data_dev' (from $data_src) holds a character outside [A-Za-z0-9:_./]. systemd would hex-escape it and this check cannot." ;;
    esac
    case "$data_dev" in
        */) bbfatal "check_data_ordering: '$data_dev' (from $data_src) ends in a slash." ;;
        *//*) bbfatal "check_data_ordering: '$data_dev' (from $data_src) has an empty path component." ;;
        */.*) bbfatal "check_data_ordering: '$data_dev' (from $data_src) has a component starting with a dot. systemd would hex-escape it and this check cannot." ;;
    esac
    data_esc=$(printf '%s' "${data_dev#/}" | tr '/' '-')

    # data-device is fleet-wide through packagegroup-wendyos-base.bb:35, so a
    # missing unit is a broken image, not a board that happens to have no /data.
    if [ ! -f "$data_service" ]; then
        bbfatal "check_data_ordering: $data_service is missing, but data-device ships on every board."
    fi
    data_missing=$(awk -v a="Before=systemd-fsck@$data_esc.service" \
                       -v b="Wants=blockdev@$data_esc.target" \
                       -v c="Before=blockdev@$data_esc.target" '
        { line = $0; sub(/^[ \t]+/, "", line); sub(/[ \t]+$/, "", line) }
        line ~ /^[#;]/ { next }
        line == a { got_a = 1 }
        line == b { got_b = 1 }
        line == c { got_c = 1 }
        END {
            if (!got_a) printf "%s ", a
            if (!got_b) printf "%s ", b
            if (!got_c) printf "%s ", c
        }
    ' "$data_service")
    if [ -n "$data_missing" ]; then
        bbfatal "check_data_ordering: $data_service does not order itself around the /data device it prepares." \
                "The device is '$data_dev' (from $data_src), which escapes to '$data_esc', so these lines are missing: $data_missing"
    fi

    # The consumer half of the blockdev@ ordering, checked only where the image
    # ships its own data.mount. systemd adds that dependency to every mount by
    # itself, but re-derives it from the device the kernel resolved as soon as
    # /data is mounted, so the instance stops being the one the service names
    # (systemd mount.c:567). Only a line in the unit file survives that, which
    # is why systemd-fstab-generator writes this same line into the mounts it
    # generates (generator.c:889). On the boards whose data.mount is generated
    # there is no build-time artifact to read, so the check says nothing for
    # them.
    if [ -f "$data_unit" ]; then
        data_unit_want="After=blockdev@$data_esc.target"
        data_unit_got=$(awk -v a="$data_unit_want" '
            { line = $0; sub(/^[ \t]+/, "", line); sub(/[ \t]+$/, "", line) }
            line ~ /^[#;]/ { next }
            line == a { print "yes"; exit }
        ' "$data_unit")
        if [ -z "$data_unit_got" ]; then
            bbfatal "check_data_ordering: $data_unit does not order itself after the /data blockdev target." \
                    "The device is '$data_dev' (from $data_src), which escapes to '$data_esc', so this line is missing: $data_unit_want"
        fi
    fi

    # Nothing else may wait on the .device unit. On an encrypted board
    # /dev/wendyos/data IS the unlocked mapper that wendyos-data.service
    # produces, so any other unit that runs before the mount and waits on
    # dev-wendyos-data.device blocks the service that would create it. Only two
    # files are allowed to name it: data.mount, the consumer the alias exists
    # for, and rpi3's 10-device-mbr.conf, which is safe because that board can
    # never encrypt (C21) and its alias always points at the raw partition.
    #
    # The search is fixed-string on purpose. blockdev@dev-wendyos-data.target
    # and systemd-fsck@dev-wendyos-data.service do not contain the substring
    # "dev-wendyos-data.device", so they cannot be caught here -- a regex loose
    # enough to match them would flag the very lines the check above demands.
    # find -type f also keeps the .wants symlinks out, so enabling a unit does
    # not count as a second reference to it.
    set -- "${IMAGE_ROOTFS}${systemd_system_unitdir}"
    if [ -d "${IMAGE_ROOTFS}${sysconfdir}/systemd/system" ]; then
        set -- "$@" "${IMAGE_ROOTFS}${sysconfdir}/systemd/system"
    fi
    data_strays=$(find "$@" -type f -exec awk -v s="$data_esc.device" '
        { line = $0; sub(/^[ \t]+/, "", line) }
        line ~ /^[#;]/ { next }
        index($0, s) && !seen[FILENAME]++ {
            if (FILENAME !~ /\/data\.mount$/ && FILENAME !~ /\/wendyos-data\.service\.d\/10-device-mbr\.conf$/)
                printf "%s ", FILENAME
        }
    ' {} +)
    if [ -n "$data_strays" ]; then
        bbfatal "check_data_ordering: $data_esc.device is named outside data.mount and the rpi3 drop-in, by: $data_strays" \
                "On an encrypted board wendyos-data.service is what creates that device, so anything else waiting on it before the mount cannot be satisfied."
    fi
}

ROOTFS_POSTPROCESS_COMMAND += "check_data_ordering"

# When the initramfs is built into the kernel, oe-core installs no kernel file
# in /boot. The kernel package still makes the link /boot/<kernel type>, so the
# link points to a file that does not exist. Our boot loaders load
# /boot/<kernel type> from the booted slot, so this step copies the combined
# kernel to the name the link points to. It runs in the image because the
# combined kernel only exists after the kernel recipe's install step: it
# appears in the deploy folder. It applies to every board that builds the
# initramfs into the kernel. The condition sits in the two lines below it, so
# the image step and its task order stay the same on all other boards.
install_bundled_kernel() {
    link="${IMAGE_ROOTFS}/boot/${KERNEL_IMAGETYPE}"
    kernel="${DEPLOY_DIR_IMAGE}/${KERNEL_IMAGETYPE}-${INITRAMFS_LINK_NAME}${KERNEL_IMAGE_BIN_EXT}"

    if [ ! -L "$link" ]; then
        bbfatal "install_bundled_kernel: $link is missing or is not a symbolic link." \
                "The kernel package should have made it a link to the versioned kernel file."
    fi
    if [ -e "$link" ]; then
        bbfatal "install_bundled_kernel: $link points to something that already exists, so a kernel was installed already." \
                "This step expects a link to a missing file, which is what oe-core leaves when the initramfs is built into the kernel."
    fi
    if [ ! -f "$kernel" ]; then
        bbfatal "install_bundled_kernel: the combined kernel $kernel does not exist." \
                "The kernel recipe's deploy step should have written it."
    fi
    target=$(readlink "$link")
    case "$target" in
        */*)
            bbfatal "install_bundled_kernel: $link points to '$target'." \
                    "It should point to a plain file name inside /boot."
            ;;
    esac
    install -m 0644 "$kernel" "${IMAGE_ROOTFS}/boot/$target"
}

ROOTFS_POSTPROCESS_COMMAND += "${@oe.utils.ifelse(d.getVar('INITRAMFS_IMAGE') and d.getVar('INITRAMFS_IMAGE_BUNDLE') == '1', 'install_bundled_kernel', '')}"
do_rootfs[depends] += "${@oe.utils.ifelse(d.getVar('INITRAMFS_IMAGE') and d.getVar('INITRAMFS_IMAGE_BUNDLE') == '1', 'virtual/kernel:do_deploy', '')}"

# The boot loader places the kernel at a 2 MiB boundary. From there the kernel
# needs image_size bytes, a field in the arm64 Image header. This includes
# memory past the end of the file that the kernel uses as soon as it starts, so
# the file size is too small to compare with the limit. The check reads the
# kernel the boot loader loads from the slot: /boot/<kernel type> in the image.
python check_kernel_mem () {
    import os

    rootfs = d.getVar('IMAGE_ROOTFS')
    path = rootfs + '/boot/' + d.getVar('KERNEL_IMAGETYPE')
    limit_text = d.getVar('WENDYOS_KERNEL_MEM_MAX')
    try:
        limit = int(limit_text, 0)
    except ValueError:
        bb.fatal('check_kernel_mem: WENDYOS_KERNEL_MEM_MAX is %r, which is not a number of bytes.' % limit_text)

    if os.path.islink(path):
        target = os.readlink(path)
        if os.path.isabs(target):
            path = rootfs + target
        else:
            path = os.path.join(os.path.dirname(path), target)
    if not os.path.isfile(path):
        bb.fatal('check_kernel_mem: the kernel %s is missing. '
                 'The boot loader loads the kernel from /boot/%s in the slot.' % (path, d.getVar('KERNEL_IMAGETYPE')))

    with open(path, 'rb') as f:
        header = f.read(64)
    if len(header) < 64 or header[56:60] != b'ARM\x64':
        bb.fatal('check_kernel_mem: %s has no arm64 Image header. '
                 'WENDYOS_KERNEL_MEM_MAX only applies to an arm64 Image.' % path)
    need = int.from_bytes(header[16:24], 'little')
    if need == 0:
        bb.fatal('check_kernel_mem: the arm64 Image header of %s gives no image size. '
                 'WENDYOS_KERNEL_MEM_MAX only applies to an arm64 Image that states its size.' % path)

    if need > limit:
        bb.fatal('check_kernel_mem: %s needs 0x%08x bytes of memory, more than WENDYOS_KERNEL_MEM_MAX (0x%08x) on %s. '
                 'On a device, the kernel could overlap memory that U-Boot gives to something else. '
                 'The limit comes from the memory layout of the U-Boot on devices already flashed, '
                 'and an update does not replace that U-Boot.' % (path, need, limit, d.getVar('MACHINE')))
    bb.note('check_kernel_mem: %s needs 0x%08x bytes of memory, the limit is 0x%08x' % (path, need, limit))
}

ROOTFS_POSTPROCESS_COMMAND += "${@oe.utils.ifelse(d.getVar('WENDYOS_KERNEL_MEM_MAX'), 'check_kernel_mem', '')}"

# A package can leave a script for the device to run at its first boot. A
# WendyOS device does not run it on a boot with /data: the /etc overlay lets
# no file under /etc be started. Such a package needs a file made at build
# time, or a unit of its own that makes what is missing.
#
# oe-core saves such a script in a folder under /etc, and removes the program
# run-postinsts from an image where none is left. The test for the program is
# for ipk or deb packages with the image feature package-management: there no
# folder is written.
#
# The check is a command of do_image_qa and not of ROOTFS_POSTPROCESS_COMMAND:
# for some package forms the folder is written after those commands. And a
# stop inside do_rootfs keeps the stamp of the last good root step, so a build
# that goes back to the earlier settings would keep the root of the stopped
# build.
check_first_boot_scripts() {
    saved=$(cd "${IMAGE_ROOTFS}${sysconfdir}" && ls -d *-postinsts *-postinsts/* 2>/dev/null | tr '\n' ' ')
    if [ -n "$saved" ]; then
        bbfatal "check_first_boot_scripts: a package left a script for the device's first boot, which a device cannot run: $saved" \
                "Move its work to build time or to a unit of the package."
    fi
    if [ -e "${IMAGE_ROOTFS}${sbindir}/run-postinsts" ]; then
        bbfatal "check_first_boot_scripts: run-postinsts is still in the image, so a package left its setup for the device's first boot, which a device cannot run." \
                "Move its work to build time or to a unit of the package."
    fi
}

IMAGE_QA_COMMANDS += "check_first_boot_scripts"

# oe-core puts the functions of the root step's command lists into that task's
# signature, and does not do this for IMAGE_QA_COMMANDS.
do_image_qa[vardeps] += "check_first_boot_scripts"

# Every mount the image turns on needs its mount point folder in the image. On
# a writable root systemd makes a missing folder when it mounts. On a read-only
# root it cannot, and the mount fails.
#
# The check covers the mount units that a recipe enabled, and the lines of
# fstab. It leaves out the mount units that come with systemd and that no recipe
# enabled: they carry their own conditions. For example, var-lib-machines.mount
# has no folder in any image, and mounts only when /var/lib/machines.raw exists.
check_mount_points() {
    mp_etc="${IMAGE_ROOTFS}${sysconfdir}/systemd/system"
    mp_fstab="${IMAGE_ROOTFS}${sysconfdir}/fstab"
    mp_list=""
    mp_bad=""

    for mp_link in "$mp_etc"/*.wants/*.mount "$mp_etc"/*.requires/*.mount; do
        # The links have absolute targets, so -e alone is false for them here.
        if [ ! -e "$mp_link" ] && [ ! -L "$mp_link" ]; then
            continue
        fi
        mp_name="${mp_link##*/}"
        mp_unit="$mp_etc/$mp_name"
        if [ ! -e "$mp_unit" ] && [ ! -L "$mp_unit" ]; then
            mp_unit="${IMAGE_ROOTFS}${systemd_system_unitdir}/$mp_name"
        fi
        if [ -L "$mp_unit" ]; then
            # A link to /dev/null masks the unit. Any other link could lead to a
            # file of the build host.
            if [ "$(readlink "$mp_unit")" != "/dev/null" ]; then
                mp_bad="$mp_bad $mp_name: its unit file is a link, which this check does not follow;"
            fi
            continue
        fi
        if [ ! -f "$mp_unit" ]; then
            mp_bad="$mp_bad $mp_name: is enabled but has no unit file;"
            continue
        fi
        mp_where=$(awk '
            { line = $0; sub(/^[ \t]+/, "", line); sub(/[ \t]+$/, "", line) }
            line ~ /^[#;]/ { next }
            line ~ /^Where[ \t]*=/ { sub(/^Where[ \t]*=[ \t]*/, "", line); where = line }
            END { print where }
        ' "$mp_unit")
        if [ -z "$mp_where" ]; then
            mp_bad="$mp_bad $mp_name: its unit file has no Where= line;"
            continue
        fi
        mp_list="$mp_list$mp_name $mp_where
"
    done

    mp_fstab_list=""
    if [ -f "$mp_fstab" ]; then
        mp_fstab_list=$(awk '
            $1 ~ /^#/ || NF < 2 { next }
            $3 == "swap" || $2 == "swap" || $2 == "none" { next }
            { print "fstab", $2 }
        ' "$mp_fstab")
    fi

    while read -r mp_from mp_point; do
        if [ -z "$mp_from" ]; then
            continue
        fi
        mp_why="cannot be checked"
        case "$mp_point" in
            *\\*|*/..|*/../*)
                ;;
            /dev|/dev/*|/proc|/proc/*|/sys|/sys/*|/run|/run/*)
                # Not on the root partition.
                mp_why=""
                ;;
            /*)
                # Test the path and every folder above it. A link higher up
                # decides: below an absolute link, -d looks at the build host.
                mp_why=""
                mp_path="$mp_point"
                while [ -n "$mp_path" ]; do
                    if [ -L "${IMAGE_ROOTFS}$mp_path" ]; then
                        mp_why="goes through a link, which this check does not follow"
                    elif [ ! -d "${IMAGE_ROOTFS}$mp_path" ]; then
                        mp_why="has no folder in the image"
                    fi
                    mp_path="${mp_path%/*}"
                done
                ;;
        esac
        if [ -n "$mp_why" ]; then
            mp_bad="$mp_bad $mp_point ($mp_from) $mp_why;"
        fi
    done <<EOF
$mp_list
$mp_fstab_list
EOF

    if [ -n "$mp_bad" ]; then
        bbfatal "check_mount_points: the image turns on mounts that cannot work on a read-only root, or that cannot be checked:${mp_bad%;}." \
                "Let the recipe that ships the mount, or the image step next to the fstab line, ship the folder too."
    fi
}

IMAGE_QA_COMMANDS += "check_mount_points"
do_image_qa[vardeps] += "check_mount_points"

# Optional runtime package management (rpm/dnf in the rootfs).
# Disabled by default — image is updated atomically via the A/B OTA.
# Set WENDYOS_ENABLE_PACKAGE_MANAGEMENT = "1" in local.conf or distro to enable.
IMAGE_FEATURES += "${@bb.utils.contains('WENDYOS_ENABLE_PACKAGE_MANAGEMENT', '1', 'package-management', '', d)}"

# WENDYOS_SSHD = "1" adds the OpenSSH server (sshd). It is off by default and
# is for debug builds only.
IMAGE_FEATURES += "${@oe.utils.ifelse(d.getVar('WENDYOS_SSHD') == '1', 'ssh-server-openssh', '')}"

python () {
    if d.getVar('WENDYOS_SSHD') == '1' and d.getVar('WENDYOS_DEBUG') != '1':
        bb.fatal('WENDYOS_SSHD = "1" needs WENDYOS_DEBUG = "1": the SSH server is for debug images only')
}

# Common packages for all machines
IMAGE_INSTALL:append = " \
    packagegroup-wendyos-base \
    packagegroup-wendyos-kernel \
    packagegroup-wendyos-debug \
    nerdctl \
    bluez5 \
    bluez5-obex \
    pipewire \
    wireplumber \
    pipewire-pulse \
    pipewire-alsa \
    pipewire-v4l2 \
    rtkit \
    audio-config \
    gstreamer1.0-plugins-base \
    gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad \
    gstreamer1.0-plugins-ugly \
    gstreamer1.0-libav \
    "

# python3-pip-jetson-config lives in meta-tegra-extensions, so it's Tegra-only.
IMAGE_INSTALL:append = " \
    ${@'python3-pip-jetson-config' if 'tegra' in d.getVar('MACHINEOVERRIDES').split(':') else ''} \
    "

# Enable USB peripheral (gadget) support for real hardware
# Controlled by WENDYOS_USB_GADGET variable
IMAGE_INSTALL:append = " \
    ${@oe.utils.ifelse( \
        d.getVar('WENDYOS_USB_GADGET') == '1', \
            ' \
                gadget-setup \
                usb-gadget-modules \
                usb-network-tuning \
                e2fsprogs-mke2fs \
                util-linux-mount \
            ', \
            '' \
        )} \
    "

# Container runtime (containerd + nerdctl + CNI). Default in wendyos.conf;
# any machine can opt out with WENDYOS_CONTAINER_RUNTIME = "0".
IMAGE_INSTALL:append = " \
    ${@oe.utils.ifelse(d.getVar('WENDYOS_CONTAINER_RUNTIME') == '1', ' packagegroup-wendyos-container', '')} \
    "

IMAGE_INSTALL:append = " \
    ${@oe.utils.ifelse(d.getVar('WENDYOS_BUILDKIT') == '1', 'buildkit', '')} \
    "

# Note: gadget-network-config (standalone dnsmasq) removed.
# USB gadget IPv4 mode is controlled by WENDYOS_USB_NET_MODE (see wendyos.conf).

IMAGE_ROOTFS_SIZE ?= "8192"
# Extra free space only on content-sized builds. When the image size is pinned
# (WENDYOS_ROOTFS_SIZE_KB, wendyos-rootfs-size.inc) the fixed size IS the
# headroom — and get_rootfs_size() adds EXTRA_SPACE *after* the
# IMAGE_ROOTFS_SIZE floor, so an unconditional append would push every pinned
# build past the floor==ceiling limit and fail it. This :append lands after the
# include's :pn- override, hence the gate must live here.
IMAGE_ROOTFS_EXTRA_SPACE:append = "${@' + 4096' if bb.utils.contains('DISTRO_FEATURES', 'systemd', True, False, d) and not d.getVar('WENDYOS_ROOTFS_SIZE_KB') else ''}"

# Include hardware-specific image configuration
# These files contain IMAGE_INSTALL modifications and other hardware-specific settings
require ${@'conf/distro/include/tegra-image.inc' if 'tegra' in d.getVar('MACHINEOVERRIDES').split(':') else ''}
require ${@'conf/distro/include/rpi-image.inc' if 'rpi' in d.getVar('MACHINEOVERRIDES').split(':') else ''}
require ${@'conf/distro/include/x86-image.inc' if 'x86-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}
require ${@'conf/distro/include/vm-image.inc' if 'vm-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}
require ${@'conf/distro/include/qcom-image.inc' if 'qcom-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}
require ${@'conf/distro/include/rockchip-image.inc' if 'rockchip-wendyos' in d.getVar('MACHINEOVERRIDES').split(':') else ''}

# Config sanity check. Encrypting /data needs a TPM at runtime -- the /data
# resolver seals the LUKS2 keyslot to it -- so WENDYOS_DATA_ENCRYPTED turns
# WENDYOS_ENABLE_TPM on in the per-board local includes. Writing the two to
# contradictory values by hand would build an image whose conversion can never
# succeed, and the failure would only show up on the device. Catch it at parse
# time instead.
# Boards that set neither variable (RPi) leave both unset and are unaffected.
python () {
    if d.getVar('WENDYOS_DATA_ENCRYPTED') == '1' and d.getVar('WENDYOS_ENABLE_TPM') != '1':
        bb.fatal('WENDYOS_DATA_ENCRYPTED = "1" requires WENDYOS_ENABLE_TPM = "1": '
                 '/data encryption seals the LUKS2 keyslot to the TPM. Either drop '
                 'the explicit WENDYOS_ENABLE_TPM = "0" from local.conf (the '
                 'per-board include turns it on automatically), or set '
                 'WENDYOS_DATA_ENCRYPTED = "0" for a plain-ext4 /data.')
}
