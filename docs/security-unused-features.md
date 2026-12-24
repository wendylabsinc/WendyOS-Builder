# Features that are turned off

Every image, debug or release, ships with these turned off.

| Feature | Setting | Effect |
|---|---|---|
| Ctrl-Alt-Del | `ctrl-alt-del.target` is masked, `CtrlAltDelBurstAction=none` | Pressing it on a keyboard or a VM console does not restart the device |
| Core dumps | `Storage=none`, `ProcessSizeMax=0` | The memory of a crashed program is never saved. The journal still names the program and the signal |
| Unused protocols | `/etc/modprobe.d/wendyos-unused-protocols.conf` | An app cannot load SCTP, TIPC, ATM, AX.25, NET/ROM, ROSE or AppleTalk by opening a socket |

`reboot`, `poweroff`, the power button and stopping a VM work as before.

## Limits

- The journal entry of a crashed program contains its environment variables.
- The Power and Restart keys of a USB keyboard still work without a login.
- Apps can still load other protocols that a board has as modules, for example
  L2TP, IEEE 802.15.4, NFC, PPPoE, AF_KEY and AF_ALG.

## Exceptions from the RHEL 9 STIG

| Rule | Why |
|---|---|
| RHEL-09-213040, `core_pattern` is `/bin/false` | A crash would leave no message on arm64 |
| RHEL-09-213100, `systemd-coredump.socket` is masked | The journal entry would lose the unit and program path |
| RHEL-09-213095, core dump limit in `limits.conf` | It does not apply to services, and nothing is saved |
| RHEL-09-213050 CAN, RHEL-09-291035 Bluetooth, RHEL-09-291040 Wi-Fi, RHEL-09-291010 USB storage | WendyOS uses them |

RHEL-09-211045, RHEL-09-213085 and RHEL-09-213090 are met, but a scanner that only
reads `/etc` reports them. The settings are in `/usr/lib/systemd`. Check them with
`systemctl show -p CtrlAltDelBurstAction` and
`cat /usr/lib/systemd/coredump.conf.d/*.conf`.

## Turning a feature on

- **Core dumps for debugging:** create the folder `/etc/systemd/coredump.conf.d`
  and the file `60-debug.conf` in it. It works from the next crash. Dumps go to
  `/var/lib/systemd/coredump`. Delete the file and the dumps when you are done. An
  update does not remove the file.

  ```ini
  [Coredump]
  Storage=external
  ```

- **SCTP:** remove the two `sctp` lines from
  `/etc/modprobe.d/wendyos-unused-protocols.conf`. The device then keeps its own
  copy of this file, so later updates to the list do not reach it.
