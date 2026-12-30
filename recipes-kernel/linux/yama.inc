# Yama provides kernel.yama.ptrace_scope, which keeps a process from debugging
# others. It runs only when CONFIG_LSM lists it, so check both.
FILESEXTRAPATHS:prepend := "${THISDIR}/yama:"
SRC_URI += "file://yama.cfg"

do_configure[postfuncs] += "wendyos_check_yama"
wendyos_check_yama() {
    config="${B}/.config"
    [ -f "$config" ] || bbfatal "Yama: no resolved kernel config at $config"
    grep -q '^CONFIG_SECURITY_YAMA=y$' "$config" || \
        bbfatal "Yama: CONFIG_SECURITY_YAMA must be built in for ${MACHINE}"
    grep -Eq '^CONFIG_LSM="([^"]*,)?yama(,[^"]*)?"$' "$config" || \
        bbfatal "Yama: CONFIG_LSM does not start yama for ${MACHINE}"
}
