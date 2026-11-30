# gs_usb USB-CAN driver add-on

Adds `gs_usb` for USB-CAN adapters that speak the candleLight / Geschwister
Schneider protocol (USB ID `1d50:606f`): CANable 2, candleLight, and similar.
They are the usual way to wire CAN robot arms (e.g. I2RT YAM / DaMiao motors)
to a Jetson.

The JP7 Thor kernel builds the CAN core (`can`, `can_raw`, `can_dev`) as
modules but leaves `CONFIG_CAN_GS_USB` unset. Without this driver the adapters
enumerate on USB but no `canN` link appears.

`gs_usb.c` is `drivers/net/can/usb/gs_usb.c` from Linux stable v6.8.12,
unmodified, matching the 6.8.12 L4T kernel.

## Installation

```sh
wendy device drivers install gs-usb
ip -br link | grep can
```

Each adapter shows up as a new `canN` link. Bring it up at the bus bitrate,
for example `ip link set canN up type can bitrate 1000000`.

`recipes-kernel` also enables `CONFIG_CAN_GS_USB=m` for Thor, so images built
after that change ship the driver in-tree. This add-on covers images already
in the field, such as 0.21.0. Drop it once no supported Thor image lacks the
in-tree module.
