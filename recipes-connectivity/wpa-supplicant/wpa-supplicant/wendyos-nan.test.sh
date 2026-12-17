#!/bin/sh

set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
HELPER=$SCRIPT_DIR/wendyos-nan
TEST_DIR=$(mktemp -d)
trap 'rm -rf "$TEST_DIR"' EXIT HUP INT TERM

LOG=$TEST_DIR/wpa-cli.log
MOCK=$TEST_DIR/wpa_cli

cat >"$MOCK" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$WENDYOS_NAN_TEST_LOG"
case " $* " in
*" -g "*" status "*)
    printf 'ifname=nan0\nphyname=phy0\nnan_mgmt=1\nnan_data=0\nifname=ndi0\nphyname=phy0\nnan_mgmt=0\nnan_data=1\n'
    ;;
*)
    printf 'OK\n'
    ;;
esac
EOF
chmod +x "$MOCK"

export WENDYOS_NAN_RUNTIME_DIR="$TEST_DIR/runtime"
export WENDYOS_NAN_TEST_LOG="$LOG"
export WENDYOS_NAN_WPA_CLI="$MOCK"
export WENDYOS_NAN_GLOBAL_CTRL=/ctrl/global
export WENDYOS_NAN_IFACE_CTRL=/ctrl

assert_last() {
    want=$1
    got=$(tail -n 1 "$LOG")
    if [ "$got" != "$want" ]; then
        printf 'got:  %s\nwant: %s\n' "$got" "$want" >&2
        exit 1
    fi
}

"$HELPER" publish-sync service_name=wendy.test ttl=60 >/dev/null
assert_last '-p /ctrl -i nan0 nan_publish service_name=wendy.test ttl=60 sync=1'

"$HELPER" subscribe-sync service_name=wendy.test ttl=60 >/dev/null
assert_last '-p /ctrl -i nan0 nan_subscribe service_name=wendy.test ttl=60 sync=1'

"$HELPER" schedule-default >/dev/null
assert_last '-p /ctrl -i nan0 nan_sched_config_map map_id=1 2437:0e000000 keep_active'

"$HELPER" schedule map_id=7 2462:0e000000 >/dev/null
assert_last '-p /ctrl -i nan0 nan_sched_config_map map_id=7 2462:0e000000'

# The mock status contains ndi0, so removal exercises the global control path.
"$HELPER" ndi-remove >/dev/null
assert_last '-g /ctrl/global interface_remove ndi0'

# A non-default name is absent and therefore exercises NDI creation.
"$HELPER" ndi-create ndp-test >/dev/null
assert_last '-g /ctrl/global interface_add ndp-test  nl80211 /ctrl   create nan_data  nan0'

"$HELPER" ndp-request handle=3 ndi=ndi0 peer_nmi=00:11:22:33:44:55 >/dev/null
assert_last '-p /ctrl -i nan0 nan_ndp_request handle=3 ndi=ndi0 peer_nmi=00:11:22:33:44:55'

"$HELPER" ndp-respond accept ndp_id=4 ndi=ndi0 >/dev/null
assert_last '-p /ctrl -i nan0 nan_ndp_response accept ndp_id=4 ndi=ndi0'

"$HELPER" ndp-terminate ndp_id=4 >/dev/null
assert_last '-p /ctrl -i nan0 nan_ndp_terminate ndp_id=4'

# The mesh interface: firewall first, then the interface, then no IPv6.
NFT_MOCK=$TEST_DIR/nft
cat >"$NFT_MOCK" <<'EOF'
#!/bin/sh
printf 'nft %s\n' "$*" >>"$WENDYOS_NAN_TEST_LOG"
[ -z "${WENDYOS_NAN_TEST_NFT_FAIL:-}" ]
EOF
chmod +x "$NFT_MOCK"
export WENDYOS_NAN_NFT="$NFT_MOCK"
SYSCTL_NET=$TEST_DIR/sysctl-net
export WENDYOS_NAN_SYSCTL_NET_DIR="$SYSCTL_NET"

reset_mesh() {
    : >"$LOG"
    rm -rf "$SYSCTL_NET"
    mkdir -p "$SYSCTL_NET/ipv6/conf/wnanndi0"
    printf '0\n' >"$SYSCTL_NET/ipv6/conf/wnanndi0/disable_ipv6"
}

assert_ipv6_disabled() {
    got=$(cat "$SYSCTL_NET/ipv6/conf/wnanndi0/disable_ipv6")
    if [ "$got" != "$1" ]; then
        printf 'disable_ipv6: got %s, want %s\n' "$got" "$1" >&2
        exit 1
    fi
}

assert_fails() {
    if "$@" >/dev/null 2>"$TEST_DIR/stderr"; then
        printf 'expected failure: %s\n' "$*" >&2
        exit 1
    fi
}

assert_log_empty() {
    if [ -s "$LOG" ]; then
        printf 'expected no commands, got:\n' >&2
        cat "$LOG" >&2
        exit 1
    fi
}

reset_mesh
"$HELPER" mesh-ndi-create >/dev/null
first=$(head -n 1 "$LOG")
[ "$first" = 'nft -f /usr/lib/wendy-nan.nft' ] || {
    printf 'first command: %s\n' "$first" >&2
    exit 1
}
assert_last '-g /ctrl/global interface_add wnanndi0  nl80211 /ctrl   create nan_data  nan0'
assert_ipv6_disabled 1

# A failed firewall transaction must not leave an unprotected interface.
reset_mesh
assert_fails env WENDYOS_NAN_TEST_NFT_FAIL=1 "$HELPER" mesh-ndi-create
assert_last 'nft -f /usr/lib/wendy-nan.nft'
assert_ipv6_disabled 0

# Without IPv6 control for the new interface, the helper fails closed.
reset_mesh
rm -r "$SYSCTL_NET/ipv6/conf/wnanndi0"
assert_fails "$HELPER" mesh-ndi-create

# Older agents create the mesh interface with ndi-create; they do not mark
# their sockets, so the firewall would drop every packet. Refuse loudly.
reset_mesh
assert_fails "$HELPER" ndi-create wnanndi0
assert_log_empty
grep -q 'mesh-ndi-create' "$TEST_DIR/stderr"
reset_mesh
assert_fails env WENDYOS_NAN_NDI_IFACE=wnanndi0 "$HELPER" ndi-create
assert_log_empty

# Other data interfaces keep their behaviour and get no mesh firewall.
reset_mesh
"$HELPER" ndi-create ndp-test >/dev/null
assert_last '-g /ctrl/global interface_add ndp-test  nl80211 /ctrl   create nan_data  nan0'
if grep -q '^nft ' "$LOG"; then
    printf 'ndi-create ndp-test ran nft\n' >&2
    exit 1
fi

printf 'wendyos-nan tests passed\n'
