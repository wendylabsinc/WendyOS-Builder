# Logs

Every board keeps its logs on `/data`, so they are still there after a restart, a
crash or an OS update. `/var/log` is a folder of `/data` (`/data/log`).

| Board | Size limit of the journal |
|---|---|
| Raspberry Pi, Orange Pi | 128 MiB |
| All others | 512 MiB |

`WENDYOS_JOURNAL_MAX_MB` sets the limit. When it is reached, journald deletes the
oldest entries.

An OS update starts a new log folder. The folders of older versions may use the same
amount again. `wendyos-journal-cleanup.timer` checks this 5 minutes after a start. It
always keeps the folder that was in use last, and deletes the oldest ones first.

## Reading the logs

```sh
sudo journalctl --list-boots
sudo journalctl -b -1
sudo journalctl -m --since yesterday
```

`-b -1` is the start before this one. `-b` and `--list-boots` know only the installed
version. Use `-m` to see older versions, or an update that failed and went back.

## Limits

- journald writes normal messages to the disk every 5 minutes, and messages marked
  critical at once. A power cut or a crash can lose the last minutes.
- The text of a kernel crash is not in these logs. See
  [Kernel crashes](kernel-crashes.md).
- On a board without a clock chip, the first lines of a start get an old date, until the
  clock is restored. When the limit is reached, journald deletes these lines first.
- When `/data` cannot be mounted, the logs stay in RAM until the next restart.
