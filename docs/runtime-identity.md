# Runtime identity

Programs on the device, such as the Wendy agent, read two files from
`/etc/wendyos/` to learn which board and which OS version they run on.

## `/etc/wendyos/device-type`

`KEY=value` lines naming the board and the Yocto machine, plus the storage
type on boards that declare one. Example for a Jetson Orin Nano:

```
BOARD=jetson-orin-nano
MACHINE=jetson-orin-nano-devkit-wendyos
```

`BOARD` is the device type, set by `WENDYOS_BOARD_ID` in
`conf/machine/<machine>.conf`. It is the same id the `wendy` CLI uses. It
matches the `BOARD` you pass to `make setup` on most boards, but not on
Raspberry Pi (`raspberry-pi-5`, not `rpi5`) or Dragonwing
(`dragonwing-iq-9075`, not `dragonwing-iq9075`). `MACHINE` is bitbake's full
Yocto machine name. Boards with a single storage type also write a `STORAGE=`
line (for example `STORAGE=nvme` on the AGX Thor, `STORAGE=ufs` on Dragonwing).
A board whose one image boots from several disks, like the Orin Nano, writes
none.

On boards with a `/data` partition the file lives in `/data`, and
`setup-etc-binds.sh` makes it a copy of the booted image's file on every boot.
A device therefore always has the lines of the image it runs.

A device installed from a release that still built one image per disk has that
image's lines until it first boots a current image. For example, an AGX Orin
installed on eMMC has `BOARD=jetson-agx-orin-emmc`,
`MACHINE=jetson-agx-orin-devkit-emmc-wendyos` and `STORAGE=emmc`. That is why
the AGX Orin OTA artifact accepts both board ids (`WENDYOS_EXTRA_BOARD_IDS`).
After it boots a current image, it has `BOARD=jetson-agx-orin` (or
`jetson-orin-nano` on an Orin Nano), the new `MACHINE` and no `STORAGE` line,
whatever its disk. The agent reports the disk the device booted from.

Rules for readers:

- Branch on `BOARD`, and treat `jetson-agx-orin-emmc` as `jetson-agx-orin`.
  Never branch on `MACHINE`.
- Don't keep your own board-to-machine lookup table.
- Parse the file as data; do not `source` it. It lives on `/data` and is not
  validated as shell code.

## `/etc/wendyos/version.txt`

The installed OS version, for example `WendyOS-0.22.0`. It always matches the
running rootfs, including right after an OTA update.

## Where these files live on disk

`/etc/wendyos/` is bind-mounted from `/data/etc/wendyos/` on every board with a
`/data` partition (by `setup-etc-binds.sh`), so identity created at runtime
(`device-uuid`, `device-name`) survives OTA updates. The two files above come
from the build and are refreshed from the booted image on every boot:

| File | Installed by the recipe to | At runtime |
|------|----------------------------|------------|
| `device-type` | `/etc/wendyos/device-type` (rootfs) | `setup-etc-binds.sh` copies the image's file to `/data` on every boot when the `/data` copy differs (missing, empty, damaged, or from another image). Stays current across OTA. |
| `version.txt` | `/usr/lib/wendyos/version.txt` (the real copy) plus an `/etc/wendyos/version.txt` symlink | `setup-etc-binds.sh` overwrites `/etc/wendyos/version.txt` from `/usr/lib/` on every boot. Stays current across OTA. |

On images built without the OTA stack (`WENDYOS_OTA = "none"`) there is no
`/data` and `setup-etc-binds.sh` doesn't run. `device-type` lives directly on
the rootfs, and `version.txt` is a symlink to the `/usr/lib/` copy. Both are
always current.
