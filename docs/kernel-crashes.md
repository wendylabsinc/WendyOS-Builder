# After a kernel crash

Every board restarts 10 seconds after a kernel crash. WendyOS does not collect the
text of the crash. To see it, connect a serial console before the crash. On Orange
Pi, that needs a [debug build](orange-pi-5-pro.md#console).

Jetson gets this setting (`kernel.panic = 10`) from `wendyos-update-verify.service`,
at the end of its boot check. It is not on earlier because the firmware gives each
slot only 3 unconfirmed boots, and there is no recovery system: fast restarts could
make both slots unbootable. The other boards have it in the kernel, or on Orange Pi
in the start options.

| Board | Crash before the boot check |
|---|---|
| Jetson | The kernel's watchdog usually restarts it, in about 2 minutes on an Orin Nano. After a crash on CPU 0 it may stay stopped until a power cycle (not tested) |
| All others | Restarts after 10 seconds |

## Limits

- A slot that crashes after every boot check keeps restarting. Only an update that
  is not committed yet goes back to the old slot, and not on Jetson.
- On Jetson, a kernel oops counts as a crash (`kernel.panic_on_oops = 1`). On the
  other boards the kernel logs it and continues.
- Most hangs without a crash do not restart the board.
- The arm64 VM and x86 debug builds also write the text to UEFI variables, but
  nothing reads it there. Dragonwing and Arduino UNO Q do not: a firmware call that
  hangs would stop the restart.
