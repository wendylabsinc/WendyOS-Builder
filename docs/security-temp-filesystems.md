# Temporary folders

On every image, debug or release, programs cannot run from `/tmp`, `/var/tmp` and
`/dev/shm`. All three are in RAM and have the mount options `nodev`, `nosuid` and
`noexec`.

- `/tmp/tool` is refused with "Permission denied". `sh /tmp/script.sh` still works.
- Put programs in `/home/wendy` or `/data`.
- App containers do not change. They have their own `/tmp`, where programs can run.

## Exceptions from the RHEL 9 STIG

| Rule | Why |
|---|---|
| RHEL-09-231035, `/var/tmp` is a separate file system | It is a link into `/var/volatile`, which has the three options. Check it with `findmnt -T /var/tmp` |

## Checking a device

```sh
for d in /tmp /var/tmp /dev/shm; do findmnt -T $d -no TARGET,OPTIONS; done
```
