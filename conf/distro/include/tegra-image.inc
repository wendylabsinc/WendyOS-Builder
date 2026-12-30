# Tegra/Jetson-specific image configuration
# This file is included when building for Tegra machines (MACHINEOVERRIDES contains 'tegra')

# (gated on MACHINEOVERRIDES containing 'tegra'). INHERIT must be set at
# config-parse time; this file is required from wendyos-image.bb (recipe
# parse), which is too late.

# Boot-control DT overlays (Thor: boot-priority + the gated fTPM overlay; Orin adds none). The list
# lives in tegra-overlays.inc, shared verbatim with the tegra-uefi-capsules
# bbappend so capsule updates carry the same DTB content as the flash. 
# This file only adds the image-build dependency on the overlay artifact.
# Enabling a TPM has export-compliance implications on some Jetson SKUs; clear
# with compliance before shipping a TPM-enabled unit.
require conf/distro/include/tegra-overlays.inc
EXTRA_IMAGEDEPENDS:append = "${@' tegra-ftpm-overlay' if d.getVar('WENDYOS_ENABLE_TPM') == '1' and d.getVar('WENDYOS_FTPM_DTBO') else ''}"

# The bundle's generate_bup_payload.sh signs the same TnSpec names as the capsule recipe.
inherit tegra_tnspec_legacy

# TPM2 + LUKS2 userspace for /data encryption (gated on WENDYOS_DATA_ENCRYPTED).
# Mirrors x86-image.inc: cryptsetup (luksFormat/open), systemd-crypt
# (systemd-cryptenroll + the systemd-cryptsetup the resolver unlocks with), the
# shared data-crypt (the crypt stack plus the TPM PCR policy; the enrolment
# itself belongs to the resolver), and tpm2-tools (on-device debug).
# libtss2 arrives as a systemd runtime dependency once the tpm2 PACKAGECONFIG is on.
WENDYOS_TEGRA_TPM_INSTALL = " \
    cryptsetup \
    systemd-crypt \
    data-crypt \
    tpm2-tools \
    "
IMAGE_INSTALL:append = "${@' ' + d.getVar('WENDYOS_TEGRA_TPM_INSTALL') if d.getVar('WENDYOS_DATA_ENCRYPTED') == '1' else ''}"

# Silence the BPMP coprocessor's serial logging. meta-tegra defaults
# TEGRA_BPMP_SERIAL_LOGGING to "1" (see tegra-bootfiles_*.bb), which
# keeps the BPMP firmware's /serial DT node alive and floods the
# shared Tegra Combined UART with "INFO: enter idle task" /
# "INFO: END TASK:MBx" messages during normal power-management cycles.
# Setting "0" makes the recipe fdtput -r the /serial node out of the
# BPMP DTB at flash-package time. Override to "1" in local.conf when
# you need BPMP-side firmware diagnostics on UART.
TEGRA_BPMP_SERIAL_LOGGING ?= "0"

# Tegra-specific packages (Jetson hardware only)
# packagegroup-wendyos-tegra pulls in tegra-bootcontrol-overlay (Thor),
# setup-nv-boot-control, packagegroup-nvidia-container, and
# conditionally tegra-uefi-capsules/bootloader-update.
IMAGE_INSTALL:append = " \
    packagegroup-wendyos-tegra \
    gstreamer1.0-plugins-nvvideo4linux2 \
    gstreamer1.0-plugins-nvarguscamerasrc \
    gstreamer1.0-plugins-nvvidconv \
    v4l-utils \
    "

# nvidia-ctk drops a listed file the image lacks, with only a warning at boot,
# and the app that needs it then fails or slows down silently.
check_container_file_list() {
    csv="${IMAGE_ROOTFS}${sysconfdir}/nvidia-container-runtime/host-files-for-container.d/l4t.csv"
    [ -f "$csv" ] || bbfatal "check_container_file_list: the image has no l4t.csv"
    missing=""
    while IFS=', ' read -r kind path; do
        case "$kind" in
            lib|sym|dir) ;;
            *) continue ;;
        esac
        found=""
        # Not quoted: an entry may hold a wildcard. The second place is the
        # passthrough folder (--alt-roots in wendyos-cdi-generate.service).
        for candidate in ${IMAGE_ROOTFS}$path ${IMAGE_ROOTFS}${datadir}/nvidia-container-passthrough$path; do
            [ ! -e "$candidate" ] || found=1
        done
        [ -n "$found" ] || missing="$missing $path"
    done < "$csv"
    [ -z "$missing" ] || bbfatal "check_container_file_list: the image has no file for these l4t.csv entries:$missing"
}
ROOTFS_POSTPROCESS_COMMAND:append = " check_container_file_list"

WENDYOS_USB_GADGET ?= "1"
