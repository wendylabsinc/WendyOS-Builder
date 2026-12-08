# The A/B grub.cfg (files/wic/grubAB.cfg) resolves the rootfs slot by PARTITION
# NUMBER on the boot disk, deriving the disk from $root with `regexp`. Stock
# GRUB_BUILDIN does not ship the regexp module, so add it.
#
# Why partition number and not `search --label`: an OTA raw-writes the payload into
# the target slot, which CLOBBERS that slot's ext4 filesystem label (the payload
# carries its own single label). So a slot's fs label is not a durable identity. The
# GPT partition NUMBER and PARTLABEL survive (the partition table is never rewritten
# by an OTA), so the boot chain keys off those instead.
#
# reboot + sleep: when the selected slot's kernel fails to LOAD (missing/corrupt),
# grubAB.cfg does `if ! linux ...; then sleep N; reboot; fi` so the device reboots
# and the bootcount logic re-runs and falls back to the other slot — mirroring the
# U-Boot boards' `reset` on ext4load failure (verified against GRUB source: a failed
# `linux` returns and otherwise GRUB HANGS at the interactive menu on a headless box;
# `||` is not supported in GRUB script, and reboot/sleep are separate modules not in
# `normal`). sleep paces the (only-if-both-slots-are-bad) reboot loop so it is
# observable/interruptible instead of a tight spin.
GRUB_BUILDIN:append = " regexp reboot sleep"

# bli: at start GRUB writes the ID of the partition it was loaded from to the EFI
# variable LoaderDevicePartUUID. The initramfs module rootwait reads it to find
# the boot disk. bli brings GRUB's tpm module with it: when a TPM is present, GRUB
# then measures what it loads and runs into TPM registers 8 and 9. The /data key
# is bound to register 7 only (WENDYOS_TPM_PCRS in data-crypt_1.0.bb).
# A device updated over the air keeps the GRUB it was flashed with. Without bli
# there is no report: every boot then waits rootwait's settle time, and a second
# disk with a partition of the same name makes rootwait refuse and restart.
GRUB_BUILDIN:append = " bli"

# echo: grubAB.cfg prints its messages with echo, which GRUB 2.14 builds as its
# own module, not part of normal. Without it each echo prints "can't find
# command" instead of its text; the commands after it still run.
GRUB_BUILDIN:append = " echo"

# GRUB sets root and prefix to the partition it was loaded from. oe-core's start
# config, built into the GRUB file, then searches every disk for
# /EFI/BOOT/grub.cfg and moves root to the first disk that holds one. With a
# second WendyOS disk attached, grub.cfg, grubenv and the kernel would come from
# that disk, while the initramfs takes the root from the disk GRUB was loaded
# from. The patch removes the search. A PC whose firmware does not tell GRUB its
# disk then does not boot. The start config lies one folder above ${S}, hence
# patchdir.
FILESEXTRAPATHS:prepend := "${THISDIR}/grub-efi:"
SRC_URI:append = " file://0001-cfg-no-search.patch;patchdir=.."

do_mkimage:prepend() {
    # A patch dropped from SRC_URI would build oe-core's own start config in without any error.
    if grep -q 'search' ${UNPACKDIR}/cfg; then
        bbfatal "0001-cfg-no-search.patch is not applied: GRUB's start config still searches the disks for grub.cfg"
    fi
}
