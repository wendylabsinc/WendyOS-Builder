# Modules the A/B grub.cfg needs that stock GRUB_BUILDIN omits. grub-mkimage bakes
# the module set into bootaa64.efi and the ESP carries no module directory, so a
# command that is not built in is simply absent -- `echo` was missing on the first
# hardware test and every message vanished silently.
#   regexp - derive the boot disk from $root; an OTA clobbers a slot's fs LABEL, so
#            the boot chain keys off GPT partition numbers instead.
#   reboot - a slot whose kernel will not load must reboot so the bootcount logic
#            falls back, rather than hang at the menu on a headless board.
#   sleep  - paces that reboot loop when BOTH slots are unbootable.
#   fdt    - provides `devicetree`; without our DTB the kernel inherits UEFI's
#            vendor one, which lacks the UFS bindings this kernel needs.
#   bli    - not for grub.cfg. At start GRUB writes the ID of the partition it
#            was loaded from to the EFI variable LoaderDevicePartUUID. The
#            initramfs module rootwait reads it to find the boot disk. bli
#            brings GRUB's tpm module with it. A device updated over the air
#            keeps the GRUB it was flashed with, so it has no such report.
GRUB_BUILDIN:append = " regexp reboot sleep echo fdt bli"

# GRUB sets root and prefix to the partition it was loaded from. oe-core's start
# config, built into the GRUB file, then searches every disk for
# /EFI/BOOT/grub.cfg and moves root to the first disk that holds one. With a
# second WendyOS disk attached, grub.cfg, grubenv and the kernel would come from
# that disk, while the initramfs takes the root from the disk GRUB was loaded
# from. The patch removes the search. A board whose firmware does not tell GRUB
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
