# Disable polkit support in systemd
# We enable polkit distro feature for rtkit, but systemd doesn't actually need
# polkit support compiled in. Disabling it avoids build issues with polkitd user
# not existing during systemd's install phase.
#
# Note: This only disables PolicyKit integration in systemd itself. The polkit
# daemon will still run on the target system for rtkit and other services.

PACKAGECONFIG:remove = "polkit"

# Disable debug source package splitting to avoid pseudo uid lookup failures.
# do_package hardlinks source files (owned by uid 1000 / build user) into PKGD.
# OEOuthashBasic then calls getpwuid(1000) via pseudo, which redirects to the
# target rootfs /etc/passwd — which has no uid 1000 — causing a KeyError fatal.
# Debug packages are not deployed to the target image, so this has no runtime impact.
INHIBIT_PACKAGE_DEBUG_SPLIT = "1"

# RPi5-specific systemd extensions — isolated so other builds are unaffected
require ${@'rpi-systemd.inc' if 'rpi' in d.getVar('MACHINEOVERRIDES').split(':') else ''}

# systemd's two security PACKAGECONFIGs follow different gates. tpm2 belongs to the
# TPM stack itself; cryptsetup belongs to /data encryption, which is what needs
# systemd-cryptenroll and systemd-cryptsetup, which the /data resolver calls
# directly to unlock the volume (both ship in the systemd-crypt package). The tpm2 PACKAGECONFIG pulls in libtss2 from
# meta-security/meta-tpm, so a board turning it on must also layer meta-tpm (x86
# does; other boards wire it as needed). Each is inert — stock systemd — when its
# own gate is off. At the default both are on, giving the same set as before.
PACKAGECONFIG:append = "${@' tpm2' if d.getVar('WENDYOS_ENABLE_TPM') == '1' else ''}"
PACKAGECONFIG:append = "${@' cryptsetup' if d.getVar('WENDYOS_DATA_ENCRYPTED') == '1' else ''}"

# Ctrl-Alt-Del must not restart the device. The preset is needed too: without it
# the image build links the alias in /etc, over this mask. `reboot` still works.
do_install:append() {
    ln -sf /dev/null ${D}${systemd_system_unitdir}/ctrl-alt-del.target
    echo 'disable reboot.target' > ${D}${systemd_unitdir}/system-preset/10-wendyos-no-ctrl-alt-del.preset
}
