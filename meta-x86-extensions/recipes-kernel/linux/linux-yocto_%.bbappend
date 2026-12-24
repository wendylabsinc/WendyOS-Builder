FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

require ${@'recipes-kernel/linux/game-controller.inc' if d.getVar('WENDYOS_GAME_CONTROLLER') == '1' else ''}

SRC_URI:append:x86-wendyos = " \
    file://x86-nuc-drivers.cfg \
    file://x86-kernel.cfg \
    "

# TPM 2.0 kernel drivers, only when the TPM stack is enabled (WENDYOS_ENABLE_TPM).
# See conf/template/include/local/x86.inc and docs/plans/x86-security.md.
SRC_URI:append:x86-wendyos = "${@bb.utils.contains('WENDYOS_ENABLE_TPM', '1', ' file://x86-tpm.cfg', '', d)}"

# Debug-only kernel config fragments, kept out of normal images and added to the
# kernel build only when WENDYOS_DEBUG=1. netconsole streams the kernel log over
# UDP for remote capture. pstore persists crash and shutdown logs to UEFI NVRAM.
# See the netconsole/pstore debug howto.
WENDYOS_X86_DEBUG_KCFG = " \
    file://netconsole.cfg \
    file://pstore.cfg \
    "
SRC_URI:append:x86-wendyos = " ${@bb.utils.contains('WENDYOS_DEBUG', '1', d.getVar('WENDYOS_X86_DEBUG_KCFG'), '', d)}"

require recipes-kernel/linux/yama.inc
require recipes-kernel/linux/mesh-local.inc
require recipes-kernel/linux/mesh-internet.inc
require recipes-kernel/linux/cve-2026-98432.inc
require recipes-kernel/linux/bluetooth-serdev.inc

# SocketCAN: the shared CAN fragment. It also pins CONFIG_SPI, which the x86
# config does not enable.
require ${@'recipes-kernel/linux/can.inc' if d.getVar('WENDYOS_CAN') == '1' else ''}
