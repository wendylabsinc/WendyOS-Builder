#!/bin/sh
# Check the security settings of a running device. It changes nothing.
# Needs root on the device, see docs/security-check.md.
R=${CHECK_ROOT:-} # a fake device, for the test
failed=0

# check <rules> <what> <value> <wanted value>
check() {
    if [ "$3" = "$4" ]; then
        echo "PASS  $2 = $4  ($1)"
    else
        echo "FAIL  $2 = ${3:-not set}, should be $4  ($1)"
        failed=$((failed + 1))
    fi
}

sysctl_is() { check "$1" "$2" "$(cat "$R/proc/sys/$2" 2>/dev/null)" "$3"; }

# The same value on every network interface, "all" and "default" included.
interfaces_are() {
    found=$4
    for f in "$R/proc/sys/net/$2"/conf/*/"$3"; do
        value=$(cat "$f" 2>/dev/null)
        # An interface can disappear during the check, "all" cannot.
        case $f in */all/*) ;; *) [ -e "$f" ] || continue ;; esac
        [ "$value" = "$4" ] || found="$found, but '$value' on $(basename "$(dirname "$f")")"
    done
    [ -e "$R/proc/sys/net/$2/conf/all/$3" ] || found=
    check "$1" "net/$2/conf/*/$3" "$found" "$4"
}

# The value that systemd-coredump uses. Drop-ins win over the main file. They apply
# in name order, and a name in /etc replaces the same name in /usr/lib.
coredump_setting() {
    names=$(for d in etc run usr/local/lib usr/lib; do
        ls "$R/$d/systemd/coredump.conf.d" 2>/dev/null
    done | grep '\.conf$' | sort -u)
    {
        cat "$R/etc/systemd/coredump.conf"
        for name in $names; do
            for d in etc run usr/local/lib usr/lib; do
                file=$R/$d/systemd/coredump.conf.d/$name
                [ -e "$file" ] && cat "$file" && break
            done
        done
    } | sed -n "s/^$1=//p" | tail -n 1
}

echo "Kernel"
sysctl_is RHEL-09-213010 kernel/dmesg_restrict 1
sysctl_is RHEL-09-213025 kernel/kptr_restrict 1
sysctl_is RHEL-09-213075 kernel/unprivileged_bpf_disabled 1
sysctl_is RHEL-09-251045 net/core/bpf_jit_harden 2
sysctl_is RHEL-09-213080 kernel/yama/ptrace_scope 1
# On Jetson, set when the boot check ends, up to 20 seconds after the start.
sysctl_is SRG-OS-000184-GPOS-00078 kernel/panic 10

echo "Features that are off"
check RHEL-09-211050 "ctrl-alt-del.target" "$(systemctl show -p LoadState --value ctrl-alt-del.target)" masked
check RHEL-09-211045 "CtrlAltDelBurstAction" "$(systemctl show -p CtrlAltDelBurstAction --value)" none
check RHEL-09-213090 "coredump Storage" "$(coredump_setting Storage)" none
check RHEL-09-213085 "coredump ProcessSizeMax" "$(coredump_setting ProcessSizeMax)" 0
modprobe_config=$(modprobe -c)
for entry in sctp:RHEL-09-213060 tipc:RHEL-09-213065 atm:RHEL-09-213045 \
    firewire_core:RHEL-09-213055 cramfs:RHEL-09-231195 ax25:SRG-OS-000095-GPOS-00049 \
    netrom:SRG-OS-000095-GPOS-00049 rose:SRG-OS-000095-GPOS-00049 appletalk:SRG-OS-000095-GPOS-00049; do
    module=${entry%%:*}
    state=$(echo "$modprobe_config" | tr - _ | awk -v m="$module" '
        $1 == "install" && $2 == m && $3 == "/bin/false" { i = 1 }
        $1 == "blacklist" && $2 == m { b = 1 }
        END { print (i && b) ? "blocked" : "allowed" }')
    grep -q "^$module " "$R/proc/modules" && state=loaded
    grep -qw "$module" "$R/proc/filesystems" && state="built in"
    check "${entry#*:}" "module $module" "$state" blocked
done

echo "Network"
interfaces_are "RHEL-09-253015, 253040" ipv4 accept_redirects 0
interfaces_are "RHEL-09-253065, 253070" ipv4 send_redirects 0
interfaces_are "RHEL-09-253025, 253030" ipv4 log_martians 1
interfaces_are "RHEL-09-254015, 254035" ipv6 accept_redirects 0
interfaces_are "RHEL-09-254010, 254030" ipv6 accept_ra 0
interfaces_are "RHEL-09-253020, 253045" ipv4 accept_source_route 0
interfaces_are "RHEL-09-254020, 254040" ipv6 accept_source_route 0
sysctl_is RHEL-09-253010 net/ipv4/tcp_syncookies 1
sysctl_is RHEL-09-253055 net/ipv4/icmp_echo_ignore_broadcasts 1
sysctl_is RHEL-09-253060 net/ipv4/icmp_ignore_bogus_error_responses 1
if [ "$(cat "$R/proc/sys/net/ipv6/conf/all/forwarding")" = 0 ]; then
    guard=yes
else
    guard=$(ip6tables -w 5 -S FORWARD | tail -n 1 | grep -q 'wendy-scoped-ipv6-forwarding -j DROP' && echo yes || echo no)
fi
check RHEL-09-254025 "IPv6 forwarding is off or filtered" "$guard" yes

echo "Temporary folders"
for entry in "/tmp:RHEL-09-231125, 231130, 231135" "/var/tmp:RHEL-09-231175, 231180, 231185" \
    "/dev/shm:RHEL-09-231110, 231115, 231120"; do
    folder=${entry%%:*}
    options=$(findmnt -T "$folder" -no OPTIONS | tail -n 1 | tr ',' '\n' | grep -xE 'nodev|nosuid|noexec' | sort | tr '\n' ' ')
    check "${entry#*:}" "$folder" "${options% }" "nodev noexec nosuid"
done

echo "Logs"
# Without /data, /var/log is a plain folder and journald stays in RAM.
journal=log/journal/$(cat "$R/etc/machine-id")/system.journal
case $(findmnt -M /var/log -no FSTYPE | tail -n 1) in
'' | tmpfs) logs=no ;;
*) logs=$([ -f "$R/var/$journal" ] && [ ! -e "$R/run/$journal" ] && echo yes || echo no) ;;
esac
check SRG-OS-000269-GPOS-00103 "logs are written to /data" "$logs" yes

echo
echo "$failed failed"
[ "$failed" = 0 ]
