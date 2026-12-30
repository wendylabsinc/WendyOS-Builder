# Kernel information leak settings

Every image, debug or release, ships
`/etc/sysctl.d/99-wendyos-hardening.conf`. It keeps the kernel log, kernel
addresses and other processes' memory from unprivileged processes.

| Setting | Effect |
|---|---|
| `kernel.dmesg_restrict = 1` | Reading the kernel log needs root |
| `kernel.kptr_restrict = 1` | Kernel addresses in `/proc` show as zeros without root |
| `kernel.unprivileged_bpf_disabled = 1` | Loading BPF programs needs root; locked until reboot |
| `net.core.bpf_jit_harden = 2` | The kernel hardens compiled BPF programs for every user |
| `kernel.yama.ptrace_scope = 1` | Without root, a process can only debug processes it started, or that allow it |

`kernel.yama.ptrace_scope` needs a kernel that runs the Yama security module.
On a kernel without it, the setting does not exist and has no effect.

## Limits

- Processes of the same user can still read each other's environment variables
  in `/proc/<pid>/environ`.
- Root inside an app container cannot read the kernel log, unless the app has
  the `build` entitlement.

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
