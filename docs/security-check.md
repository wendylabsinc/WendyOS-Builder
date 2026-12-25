# Checking the security settings of a device

`scripts/security-check.sh` compares a running device with the settings that the
images ship. It changes nothing on the device. Run it from this repository:

```sh
wendy device shell --device <device> -- sh -c "$(cat scripts/security-check.sh)"
```

Each line is one setting, with the RHEL 9 STIG rules or the GPOS SRG requirement it
belongs to:

```
PASS  kernel/dmesg_restrict = 1  (RHEL-09-213010)
FAIL  kernel/kptr_restrict = 0, should be 1  (RHEL-09-213025)
```

The last line of the script is the number of failed settings, and the exit code is 0
only when nothing failed. On Jetson, wait 30 seconds after a start: `kernel/panic` is
set when the boot check ends.

| Part | Details and exceptions |
|---|---|
| Kernel | [Kernel settings](security-kernel-settings.md), [Kernel crashes](kernel-crashes.md) |
| Features that are off | [Features turned off](security-unused-features.md) |
| Network | [Network settings](security-network-settings.md) |
| Temporary folders | [Temporary folders](security-temp-filesystems.md) |
| Logs | [Logs](logs.md) |

This is not a full STIG scan. It covers only the settings in these pages.
