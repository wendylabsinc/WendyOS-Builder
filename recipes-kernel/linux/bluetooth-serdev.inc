# Bluetooth UARTs registered as serial devices. This does not enable an
# interface or change USB Bluetooth. The QCA port-state fix supplies the
# flush guard. Keep the unregister change and its ordering fix together.
# Requires disable_work_sync() and enable_work(), absent in Jetson 6.8.
FILESEXTRAPATHS:prepend := "${THISDIR}/bluetooth-serdev:"
SRC_URI += " \
    file://0005-bluetooth-qca-port-reopen.patch \
    file://0006-bluetooth-serdev-unregister.patch \
    file://0007-bluetooth-serdev-flush.patch \
    file://0008-bluetooth-serdev-close.patch \
    file://0009-bluetooth-serdev-drain.patch \
    "
