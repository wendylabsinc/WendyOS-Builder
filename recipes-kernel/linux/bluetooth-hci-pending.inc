# The Pi and Tegra kernels drop req_skb after a timeout without clearing
# HCI_CMD_PENDING. The pinned linux-yocto and Qualcomm kernels clear both.
FILESEXTRAPATHS:prepend := "${THISDIR}/bluetooth-hci-pending:"
SRC_URI += "file://0001-bluetooth-clear-stale-command-pending.patch"
