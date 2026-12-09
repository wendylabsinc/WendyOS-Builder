# Origin: meta-x86-extensions/recipes-bsp/grub/grub-efi_%.bbappend.
#
# The A/B grub.cfgs (files/wic/vm-grubAB-x64.cfg and vm-grubAB-aa64.cfg) resolve
# the rootfs slot by
# PARTITION NUMBER on the boot disk, deriving the disk from $root with `regexp`.
# Stock GRUB_BUILDIN does not ship the regexp module, so add it.
#
# Why partition number and not `search --label`: an OTA raw-writes the payload into
# the target slot, which CLOBBERS that slot's ext4 filesystem label (the payload
# carries its own single label). So a slot's fs label is not a durable identity. The
# GPT partition NUMBER and PARTLABEL survive (the partition table is never rewritten
# by an OTA), so the boot chain keys off those instead.
#
# reboot + sleep: when the selected slot's kernel fails to LOAD (missing/corrupt),
# the config does `if ! linux ...; then sleep N; reboot; fi` so the guest reboots and
# the bootcount logic re-runs and falls back to the other slot. Otherwise GRUB HANGS
# at the interactive menu on a headless guest; `||` is not supported in GRUB script,
# and reboot/sleep are separate modules not in `normal`.
# echo: oe-core's GRUB_BUILDIN default has no `echo`, and grub-2.14 builds it as
# its own module (Makefile.core.def: name = echo, common = commands/echo.c), not
# part of the kernel or `normal`. wic copies only the built EFI binary to the
# ESP, so there is no .mod to load at runtime -- without this every diagnostic
# line in the A/B configs printed "error: unknown command 'echo'" instead. Those
# messages are the fallback path's only observability, and on arm64 the serial
# line is the only output channel at all.
GRUB_BUILDIN:append = " regexp reboot sleep echo"

# bli: at start GRUB writes the ID of the partition it was loaded from to the EFI
# variable LoaderDevicePartUUID. The initramfs module rootwait reads it to find
# the boot disk. bli brings GRUB's tpm module with it: when the guest has a TPM,
# GRUB then measures what it loads and runs into TPM registers 8 and 9.
# A device updated over the air keeps the GRUB it was flashed with. Without bli
# there is no report: every boot then waits rootwait's settle time, and a second
# disk with a partition of the same name makes rootwait refuse and restart.
GRUB_BUILDIN:append = " bli"

# GRUB sets root and prefix to the partition it was loaded from. oe-core's start
# config, built into the GRUB file, then searches every disk for
# /EFI/BOOT/grub.cfg and moves root to the first disk that holds one. With a
# second WendyOS disk attached, grub.cfg, grubenv and the kernel would come from
# that disk, while the initramfs takes the root from the disk GRUB was loaded
# from. The patch removes the search. A guest whose firmware does not tell GRUB
# its disk then does not boot. The start config lies one folder above ${S}, hence
# patchdir.
FILESEXTRAPATHS:prepend := "${THISDIR}/grub-efi:"
SRC_URI:append = " file://0001-cfg-no-search.patch;patchdir=.."

do_mkimage:prepend() {
    # A patch dropped from SRC_URI would build oe-core's own start config in without any error.
    if grep -q 'search' ${UNPACKDIR}/cfg; then
        bbfatal "0001-cfg-no-search.patch is not applied: GRUB's start config still searches the disks for grub.cfg"
    fi
}
