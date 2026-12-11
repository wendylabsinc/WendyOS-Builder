# avahi 0.9~rc5 aborts when it is stopped while it still probes its host name.
# Drop the patch once avahi carries the fix: do_patch then fails on it.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI += "file://0001-core-do-not-enter-RUNNING-while-the-server-is-freed.patch"
PR:append = ".wendy1"
