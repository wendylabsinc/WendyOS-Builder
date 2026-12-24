# Kernel information leak settings

Every image, debug or release, ships
`/etc/sysctl.d/99-wendyos-hardening.conf`. It keeps an unprivileged process
from reading kernel or other processes' data.

| Setting | Effect |
|---|---|
| `kernel.dmesg_restrict = 1` | Reading the kernel log needs root |
| `kernel.kptr_restrict = 1` | Kernel addresses in `/proc` show as zeros without root |
| `kernel.unprivileged_bpf_disabled = 1` | Loading BPF programs needs root; locked until reboot |
| `net.core.bpf_jit_harden = 2` | The kernel hardens compiled BPF programs for every user |
| `kernel.yama.ptrace_scope = 1` | A process can only debug its own children |

`kernel.yama.ptrace_scope` needs a kernel that runs the Yama security module.
On a kernel without it, the setting does not exist and has no effect.

## Debugging

- Kernel log: `sudo dmesg`.
- `gdb ./app` works as before. Attaching to a running process needs root:
  `sudo gdb -p <pid>`.

## Checking a device

```sh
sudo sysctl kernel.dmesg_restrict kernel.kptr_restrict \
    kernel.unprivileged_bpf_disabled net.core.bpf_jit_harden \
    kernel.yama.ptrace_scope
```
