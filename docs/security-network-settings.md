# Network settings

Every image, debug or release, ships these in
`/etc/sysctl.d/99-wendyos-hardening.conf`. They apply to every interface, also to
one that appears later.

| Setting | Effect |
|---|---|
| `accept_redirects = 0`, IPv4 and IPv6 | Another machine on the network cannot change the routes of the device |
| `send_redirects = 0` | The device does not tell others to change their routes |
| `accept_ra = 0` | The kernel ignores IPv6 router advertisements. NetworkManager still uses them, so IPv6 addresses work as before |
| `log_martians = 1` | The kernel logs packets with impossible source addresses |

The kernel or systemd already sets these: `tcp_syncookies = 1` against
connection floods, `accept_source_route = 0`, `icmp_echo_ignore_broadcasts = 1` and
`icmp_ignore_bogus_error_responses = 1`.

## IPv6 forwarding

No image turns on IPv6 forwarding at boot. The agent turns it on while the mesh
runs, together with a firewall rule that drops everything that is not mesh traffic.

## Limits

- An app with its own network (`bridge`, `mesh` or `virtual`) turns IPv4 forwarding
  on. It stays on until the next restart, also after the app stops.
- When mesh internet sharing, or an app's access to a LAN service, stops, the agent
  turns IPv4 forwarding off. The kernel then accepts IPv4 redirects until forwarding
  goes on again or the device restarts.
- `log_martians` works only on kernels with `CONFIG_IP_ROUTE_VERBOSE`. The kernels
  of the Jetson, Dragonwing, UNO Q and Orange Pi boards do not have it.
- With cable and Wi-Fi in the same network and IPv4 forwarding on, `log_martians`
  also logs packets of the device itself.
- App containers with their own network keep the IPv6 defaults of the kernel.
- A NetworkManager profile with `ipv6.method=ignore` gets only a
  link-local IPv6 address.

## Exceptions from the RHEL 9 STIG

| Rule | Why |
|---|---|
| RHEL-09-253035, RHEL-09-253050, `rp_filter` is 1 | WendyOS uses 2. With 1, a device with cable and Wi-Fi in the same network stops answering on its Wi-Fi address |
| RHEL-09-253075, IPv4 forwarding is off | Off at boot. Apps with their own network, access to LAN services and mesh internet sharing need it |
| RHEL-09-254025, IPv6 forwarding is off | The mesh needs it, see above |
| RHEL-09-251030, rate limits on interfaces | Needs a host firewall, which is not part of this change |

The file uses `*` for the interface name, so a scanner that only searches files for
`net.ipv4.conf.all` can report rules that are met. Check the running values with
`sudo sysctl -a`.
