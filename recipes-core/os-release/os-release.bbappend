# Publish the driver add-on compatibility level. systemd only compares SYSEXT_LEVEL when
# both the host and the add-on declare one; without this field it falls back to VERSION_ID
# and every add-on stops merging on the next patch release.
SYSEXT_LEVEL = "${WENDYOS_SYSEXT_LEVEL}"
OS_RELEASE_FIELDS:append = " SYSEXT_LEVEL"
OS_RELEASE_UNQUOTED_FIELDS:append = " SYSEXT_LEVEL"

# The image ships no /etc/hostname. systemd uses this name as the hostname
# until the boot script (wendyos-hostname.service) sets the device's own name.
DEFAULT_HOSTNAME = "wendyos"
OS_RELEASE_FIELDS:append = " DEFAULT_HOSTNAME"

# BUILD_ID names the exact build, like the /etc/issue "Build:" line: VERSION is
# shared by every nightly, PR and release build of one version.
BUILD_ID = "${WENDYOS_BUILD_VERSION}"
OS_RELEASE_FIELDS:append = " BUILD_ID"
