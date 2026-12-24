"""Run the shipped initramfs root lookup under busybox, inside oe-core's own /init and root
and finish modules, against a made-up /sys, made-up firmware variables and a made-up /dev."""

import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "recipes-core/initrdscripts/initramfs-module-rootwait/rootwait"
RECIPE = ROOT / "recipes-core/initrdscripts/initramfs-module-rootwait_1.0.bb"
# The name the recipe installs the module under: /init runs modules in name order.
INSTALLED = re.search(r"\$\{D\}/init\.d/(\S+)$", RECIPE.read_text(), re.M).group(1)
UPSTREAM_FILES = "meta/recipes-core/initrdscripts/initramfs-framework"


def framework():
    """oe-core's initramfs-framework scripts at the pinned commit."""
    env = ROOT / "scripts/upstream-repos.env"
    tree, srcrev = subprocess.run(
        ["bash", "-c", '. "$1" && echo "$WENDYOS_LAYER_TREE $SRCREV_OECORE"', "-", str(env)],
        capture_output=True, text=True, check=True).stdout.split()
    checkout = ROOT.parent / "repos" / tree / "openembedded-core"
    head = subprocess.run(["git", "-C", str(checkout), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=False)
    if head.stdout.strip() != srcrev:
        raise RuntimeError(f"openembedded-core at {checkout} is at "
                           f"{head.stdout.strip() or head.stderr.strip()}, not at SRCREV_OECORE "
                           f"{srcrev} from {env.name}: check out the pin there")
    return checkout / UPSTREAM_FILES


FRAMEWORK = framework()
SHELLCHECK = shutil.which("shellcheck")
BUSYBOX = shutil.which("busybox")

# Commands of the busybox in the initramfs (busybox.nosuid and busybox.suid --list):
# the scripts may use nothing else.
INITRD_APPLETS = set("""
[ [[ addgroup adduser ascii ash awk base32 basename blkid bunzip2 bzcat bzip2 cat chattr chgrp chmod
chown chroot chvt clear cmp cp cpio crc32 cut date dc dd deallocvt delgroup deluser depmod df diff
dirname dmesg dnsdomainname du dumpkmap dumpleases echo egrep env expr false fbset fdisk fgrep find
findfs flock free fsck fstrim fuser getfattr getopt getty grep groups gunzip gzip head hexdump
hostname hwclock id ifdown ifup insmod ip kill killall klogd less ln loadfont loadkmap logger login
logname logread losetup ls lsmod lspci lsusb lzcat md5sum mdev mesg microcom mkdir mkdosfs mkfifo
mkfs.vfat mknod mkswap mktemp modprobe more mount mountpoint mv nc nohup nproc nsenter nslookup od
openvt passwd patch pgrep pidof ping ping6 pivot_root printf ps pwd rdate readlink realpath reboot
renice reset resize rev rfkill rm rmdir rmmod run-parts sed seq setconsole setsid sh sha1sum
sha256sum shuf sleep sort start-stop-daemon stat strings stty su sulogin swapoff swapon switch_root
sync sysctl syslogd tail tar tee telnet test tftp time top touch tr traceroute true ts tty udhcpc
udhcpd umount uname uniq unlink unzip uptime users usleep uuidgen vi vlock watch wc wget which who
whoami xargs xxd xzcat yes zcat
""".split())
STUBS = {"mount", "mountpoint", "umount", "reboot", "sleep", "sh", "switch_root"}
# Stops a runaway loop in the scripts under test.
SLEEP_LIMIT = 400
# The module's waits, in half-second pauses: 5 seconds for a lone candidate without a report
# from GRUB (the owner's decision), 60 seconds in all.
SETTLE = 10
LIMIT = 120


def host_block_device():
    for entry in sorted(os.listdir("/dev")):
        try:
            if stat.S_ISBLK(os.stat("/dev/" + entry).st_mode):
                return "/dev/" + entry
        except OSError:
            continue
    return None


BLOCK_DEVICE = host_block_device()
MISSING = ("needs busybox: the initramfs runs these scripts under its ash" if not BUSYBOX else
           "needs a host block device to stand in for /dev nodes" if not BLOCK_DEVICE else None)


# GRUB's report, LoaderDevicePartUUID, built from the GRUB 2.14 source and not read from a
# device: bli.c writes it with grub_efi_set_variable_to_string, which stores the text as UTF-16
# with a NUL at the end (kern/efi/efi.c), and attributes 0x6, boot service and runtime access.
# The text is %pG of the partition GUID: lower-case hex in the usual 8-4-4-4-12 form
# (kern/misc.c). efivarfs puts the 4 attribute bytes in front.
GRUB_GUID = "4a67b082-0a4c-41cf-b6c7-440b29bb8c4f"


def grub_report(text, terminator="\0"):
    return bytes.fromhex("06 00 00 00") + (text + terminator).encode("utf-16-le")


# The test laptop's boot partition (sda1) and its Windows ESP (nvme0n1p1), as /sys shows them.
LAPTOP_ESP = "54164012-5696-41a9-babb-ae5791ee06a4"
SECOND = "7c4bdf05-ef33-4d45-899f-4cfb6f225e21"

# readlink -f /sys/block/<disk> on the test laptop; the second NVMe disk is made up.
USB_STICK = ("devices/pci0000:00/0000:00:1b.0/0000:02:00.0/0000:03:02.0/0000:39:00.0"
             "/usb6/6-1/6-1:1.0/host1/target1:0:0/1:0:0:0/block/sda")
NVME0 = "devices/pci0000:00/0000:00:1d.0/0000:3b:00.0/nvme/nvme0/nvme0n1"
NVME1 = "devices/pci0000:00/0000:00:1d.4/0000:3c:00.0/nvme/nvme1/nvme1n1"
# The GPT names on the x86 PC's disk (genericx86-ab.wks).
LAYOUT = ["boot", "config", "rootfsA", "rootfsB", "data"]


def wendyos(esp=None):
    ids = [esp or str(uuid.uuid4())] + [str(uuid.uuid4()) for _ in LAYOUT[1:]]
    return {number: (name, ids[number - 1]) for number, name in enumerate(LAYOUT, start=1)}


def windows():
    return {number: (name, str(uuid.uuid4())) for number, name in
            enumerate(["EFI system partition", "Microsoft reserved partition", "Basic data partition"],
                      start=1)}


# The partition lists of the Qualcomm boards as wendyos-partition-conf builds them: the shipped
# list, with the boot partition's name from the board's machine file.
QCOM_LIST = ROOT / "meta-qcom-extensions/recipes-bsp/partition/files/partitions.conf"
QCOM_MACHINE = ROOT / "conf/machine/include/dragonwing-common-wendyos.inc"
UNO_Q_LIST = ROOT / "meta-arduino-extensions/recipes-bsp/partition/files/partitions.conf"
UNO_Q_MACHINE = ROOT / "conf/machine/arduino-uno-q-wendyos.conf"

# The firmware's own disks of an IQ-9075, as lsblk showed them on a board: the other UFS units.
# Two of them hold the same names, and three hold no partition. The fourth has 54 partitions;
# its first six are enough here.
IQ_FIRMWARE = {"sdb": ["xbl_a", "xbl_b", "xbl_config_a", "xbl_config_b"],
               "sdc": ["xbl_a", "xbl_b", "xbl_config_a", "xbl_config_b"],
               "sdd": ["ALIGN_TO_128K_1", "cdt", "ddr_a", "ddr_b"],
               "sde": ["aop_a", "shrm_a", "uefi_a", "uefisecapp_a", "xbl_ramdump_a", "dtb_a"],
               "sdf": [], "sdg": [], "sdh": [], "zram0": []}
# The eMMC boot areas of an Arduino UNO Q, as lsblk showed them on a board. The name persist
# is also on the main disk.
UNO_Q_BOOT_AREAS = {"mmcblk0boot0": ["bdaddr", "wlanaddr", "persist"],
                    "mmcblk0boot1": ["CDT", "last_grow"], "zram0": []}


def qcom_boot_name(machine):
    return re.search(r'^WENDYOS_BOOT_PARTNAME = "(\w+)"$', machine.read_text(), re.M).group(1)


def qcom_partitions(partition_list, machine):
    """{number: (name, ID)} of a shipped Qualcomm partition list, in the order of the list."""
    names = re.findall(r"^--partition .*?--name=([@\w]+)", partition_list.read_text(), re.M)
    return {number: (name.replace("@WENDYOS_BOOT_PARTNAME@", qcom_boot_name(machine)),
                     str(uuid.uuid4()))
            for number, name in enumerate(names, start=1)}


# Without busybox or a host block device these cases are skipped, except when CI is set: there
# they fail instead.
@unittest.skipIf(MISSING and not os.environ.get("CI"), MISSING)
class InitramfsCase(unittest.TestCase):
    def setUp(self):
        if MISSING:
            self.fail(MISSING)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.efivars = self.root / "sys/firmware/efi/efivars"
        self.efivars.mkdir(parents=True)
        (self.root / "sys/block").mkdir()
        self.dev = self.root / "dev"
        self.dev.mkdir()
        for name in ("proc", "etc", "hooks", "init.d", "run/media"):
            (self.root / name).mkdir(parents=True)
        (self.root / "proc/filesystems").write_text("nodev\tsysfs\nnodev\tdevtmpfs\n")
        (self.root / "proc/mounts").write_text("")
        (self.root / "proc/uptime").write_text("12.34 3.00\n")
        (self.root / "clock").write_text("")
        (self.root / "mount-mode").write_text("file")
        self.rootfs = self.root / "rootfs"
        self.cmdline("root=PARTLABEL=rootfsB rw rootwait console=ttyS0,115200 console=tty0")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.available = set(subprocess.run([BUSYBOX, "--list"], capture_output=True,
                                            text=True, check=True).stdout.split())
        for applet in (INITRD_APPLETS & self.available) - STUBS:
            (self.bin / applet).symlink_to(BUSYBOX)
        self.env = {"PATH": str(self.bin)}
        self.stubs()
        self.paths = {"rootwait_devdir": self.dev,
                      "rootwait_sysblock": self.root / "sys/block",
                      "rootwait_efivars": self.efivars,
                      "rootwait_uptime": self.root / "proc/uptime"}
        self.framework()
        self.disks = 0

    def install(self, **paths):
        """Copy the shipped module with its path-definition lines pointed into the fixture."""
        text = MODULE.read_text()
        for variable, value in {**self.paths, **paths}.items():
            text, count = re.subn(rf"^{variable}=.*$", f"{variable}={value}", text, flags=re.M)
            self.assertEqual(count, 1, f"{MODULE.name} has no {variable}= line")
        (self.root / "init.d" / INSTALLED).write_text(text)
        return text

    def replace(self, text, old, new):
        self.assertIn(old, text)
        return text.replace(old, new)

    def framework(self):
        root = self.root
        text = (FRAMEWORK / "init").read_text()
        for old, new in (("touch /etc/fstab", f"touch {root}/etc/fstab"),
                         ("mkdir -p /proc /sys /run", f"mkdir -p {root}/proc {root}/sys {root}/run"),
                         ("mkdir -p /run/lock", f"mkdir -p {root}/run/lock"),
                         ("cat /proc/cmdline", f"cat {root}/proc/cmdline"),
                         ("EFI_DIR=/sys/firmware/efi", f"EFI_DIR={root}/sys/firmware/efi"),
                         ("/proc/filesystems", f"{root}/proc/filesystems"),
                         ("mkdir -p /dev", f"mkdir -p {root}/dev"),
                         ('ROOTFS_DIR="/rootfs"', f'ROOTFS_DIR="{self.rootfs}"'),
                         ("MODULES_DIR=/init.d", f"MODULES_DIR={root}/init.d"),
                         # Each write is kept, as on a console.
                         (">/dev/console", ">/dev/stdout")):
            text = self.replace(text, old, new)
        (root / "init").write_text(text)
        # Without udev the initramfs has no /dev/disk links.
        text = self.replace((FRAMEWORK / "rootfs").read_text(), "/dev/disk/", f"{self.dev}/disk/")
        (root / "init.d/90-rootfs").write_text(text)
        text = (FRAMEWORK / "finish").read_text()
        for old, new in (("/run/media/*", f"{root}/run/media/*"),
                         ("/proc/mounts", f"{root}/proc/mounts")):
            text = self.replace(text, old, new)
        (root / "init.d/99-finish").write_text(text)
        # Records what the root module is given; runs between the module under test and it.
        (root / "init.d/85-probe").write_text(
            "probe_enabled() {\n    return 0\n}\n\nprobe_run() {\n"
            f'    echo "probe root=$bootparam_root reboot=$bootparam_init_fatal_reboot" >> {root}/calls\n'
            "}\n")

    def stubs(self):
        root = self.root
        # Functions, because a distro busybox may run its own applets ahead of PATH.
        missing = sorted(applet for applet in self.available - INITRD_APPLETS
                         if re.fullmatch(r"[A-Za-z_]\w*", applet))
        applets = root / "applets.sh"
        applets.write_text("".join(f'{name}() {{ echo "{name}: not found" >&2; return 127; }}\n'
                                   for name in missing))
        # The stubs model: a mount of the root that succeeds or fails as mount-mode says, and
        # puts /dev and the init program there; a clock that only moves when something sleeps
        # (hooks/every can make each pause cost more); a reboot that ends the shell. The stand-in
        # for sleep does not sleep, so whether busybox accepts "sleep 0.5" is not tested here.
        self.stub_file = root / "stubs.sh"
        self.stub_file.write_text(f""". {applets}
stub_sleeps=0
stub_now=1234
stub_log() {{
    echo "$*" >> {root}/calls
}}

sleep() {{
    stub_log "sleep $*"
    case "$1" in
        *.*) stub_now=$((stub_now + ${{1%.*}} * 100 + ${{1#*.}} * 10)) ;;
        *) stub_now=$((stub_now + $1 * 100)) ;;
    esac
    stub_sleeps=$((stub_sleeps + 1))
    [ ! -f {root}/hooks/every ] || . {root}/hooks/every
    [ ! -f {root}/hooks/$stub_sleeps ] || . {root}/hooks/$stub_sleeps
    if [ -f {root}/clock ]; then
        printf '%d.%02d 3.00\\n' $((stub_now / 100)) $((stub_now % 100)) > {root}/proc/uptime
    fi
    [ "$stub_sleeps" -lt {SLEEP_LIMIT} ] || exit 99
}}

mount() {{
    stub_log "mount $*"
    case "$*" in
        *" {self.rootfs}") ;;
        *) return 0 ;;
    esac
    stub_mode=$(cat {root}/mount-mode)
    if [ "$stub_mode" = fail ]; then
        return 32
    fi
    mkdir -p {self.rootfs}/dev
    (stub_root_layout "$stub_mode")
    touch {root}/mounted
}}

# The root's /sbin/init, as mount-mode names it.
stub_root_layout() {{
    cd {self.rootfs} || return
    case "$1" in
        merged)
            # The x86 image: /sbin -> usr/sbin, /lib -> usr/lib, init -> ../lib/systemd/systemd.
            mkdir -p usr/sbin usr/lib/systemd
            touch usr/lib/systemd/systemd
            chmod 755 usr/lib/systemd/systemd
            ln -s usr/sbin sbin
            ln -s usr/lib lib
            ln -s ../lib/systemd/systemd usr/sbin/init
            return
            ;;
    esac
    mkdir -p sbin lib/systemd
    # The program the links end at, a regular file anyone may run.
    touch lib/systemd/systemd
    chmod 755 lib/systemd/systemd
    case "$1" in
        file) touch sbin/init; chmod 755 sbin/init ;;
        not-executable) touch sbin/init; chmod 644 sbin/init ;;
        folder) mkdir sbin/init ;;
        link-to-not-executable) chmod 644 lib/systemd/systemd; ln -s ../lib/systemd/systemd sbin/init ;;
        link-to-folder) rm lib/systemd/systemd; mkdir lib/systemd/systemd; ln -s /lib/systemd/systemd sbin/init ;;
        absolute) ln -s /lib/systemd/systemd sbin/init ;;
        to-a-link) ln -s init2 sbin/init; ln -s /lib/systemd/systemd sbin/init2 ;;
        # /bin/sh exists in the initramfs, and on the test host, but not in this root.
        outside) ln -s /bin/sh sbin/init ;;
        missing-absolute) rm lib/systemd/systemd; ln -s /lib/systemd/systemd sbin/init ;;
        missing-relative) rm lib/systemd/systemd; ln -s ../lib/systemd/systemd sbin/init ;;
        loop) ln -s init2 sbin/init; ln -s init sbin/init2 ;;
        self) ln -s init sbin/init ;;
        links-40 | links-41)
            # /sbin/init and the links after it, the last one to the program.
            ln -s /lib/systemd/systemd sbin/l1
            stub_n=2
            while [ "$stub_n" -lt "${{1#links-}}" ]; do
                ln -s "l$((stub_n - 1))" "sbin/l$stub_n"
                stub_n=$((stub_n + 1))
            done
            ln -s "l$((stub_n - 1))" sbin/init
            ;;
    esac
}}

mountpoint() {{
    [ "$2" = {self.rootfs} ] && [ -f {root}/mounted ]
}}

umount() {{
    stub_log "umount $*"
    rm -f {root}/mounted
}}

reboot() {{
    stub_log "reboot $* root=$bootparam_root"
    exit 0
}}
""")
        for name in ("sh", "switch_root"):
            (self.bin / name).write_text(f'#!{BUSYBOX} sh\necho "{name} $*" >> {root}/calls\n')
            (self.bin / name).chmod(0o755)

    def cmdline(self, text):
        (self.root / "proc/cmdline").write_text(text + "\n")

    def report(self, data):
        """GRUB's report: a partition ID as text, or the raw bytes of the efivarfs file."""
        if isinstance(data, str):
            data = grub_report(data)
        (self.efivars / f"LoaderDevicePartUUID-{GRUB_GUID}").write_bytes(data)

    def disk(self, name, devpath, partitions, nodes=True, link=True):
        """A disk in /sys as the kernel shows it. Returns shell commands that add the parts left out."""
        self.disks += 1
        directory = self.root / "sys" / devpath
        directory.mkdir(parents=True)
        # Entries the module must step over: they have no partition file.
        for child in ("queue", "holders", "power", "slaves"):
            (directory / child).mkdir()
        later = []
        for number, (label, partuuid) in partitions.items():
            partition = f"{name}{'p' if name[-1].isdigit() else ''}{number}"
            (directory / partition).mkdir()
            (directory / partition / "partition").write_text(f"{number}\n")
            # Only PARTNAME and PARTUUID are read; the other lines are ones the module must skip.
            (directory / partition / "uevent").write_text(
                f"DEVNAME={partition}\nDEVTYPE=partition\nDISKSEQ={self.disks}\nPARTN={number}\n"
                + (f"PARTNAME={label}\n" if label else "") + f"PARTUUID={partuuid}\n")
            if nodes:
                self.node(partition)
            else:
                later.append(f"ln -s {BLOCK_DEVICE} {self.dev}/{partition}")
        if link:
            (self.root / "sys/block" / name).symlink_to("../" + devpath)
        else:
            later.insert(0, f"ln -s ../{devpath} {self.root}/sys/block/{name}")
        return "\n".join(later)

    def node(self, name):
        # Unprivileged tests cannot mknod; a symlink to a real block device passes [ -b ].
        (self.dev / name).symlink_to(BLOCK_DEVICE)

    def after_sleep(self, count, commands):
        (self.root / "hooks" / str(count)).write_text(commands + "\n")

    def laptop(self, **kwargs):
        """The x86 test laptop: WendyOS on a USB stick, Windows on one NVMe disk."""
        self.report(LAPTOP_ESP)
        self.disk("nvme0n1", NVME0, windows())
        return self.disk("sda", USB_STICK, wendyos(esp=LAPTOP_ESP), **kwargs)

    def boot(self, **paths):
        """Runs /init as PID 1 would. It must end in a reboot or in the switch to the root."""
        for path in ("calls", "mounted"):
            (self.root / path).unlink(missing_ok=True)
        shutil.rmtree(self.rootfs, ignore_errors=True)
        # A pipe keeps every write, as /dev/kmsg keeps every record; a file would be
        # truncated by each ">".
        kmsg_read, kmsg_write = os.pipe()
        self.install(**{"rootwait_kmsg": f"/dev/fd/{kmsg_write}", **paths})
        driver = self.root / "driver"
        driver.write_text(f". {self.stub_file}\n. {self.root}/init\n")
        records = []

        def drain():
            with os.fdopen(kmsg_read, "rb") as pipe:
                records.append(pipe.read())

        reader = threading.Thread(target=drain)
        reader.start()
        try:
            process = subprocess.Popen([BUSYBOX, "sh", str(driver)], env=self.env, text=True,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       pass_fds=(kmsg_write,))
        finally:
            os.close(kmsg_write)
        stdout, stderr = process.communicate(timeout=120)
        reader.join()
        path = self.root / "calls"
        calls = path.read_text().splitlines() if path.exists() else []
        self.assertEqual(process.returncode, 0, stdout + stderr)
        self.assertTrue(calls and (calls[-1].startswith("reboot -f")
                                   or calls[-1].startswith("switch_root ")),
                        f"the shell ended without a reboot or a switch:\n{calls}\n{stderr}")
        self.calls = calls
        self.console = stdout
        self.errors = stderr
        self.kmsg = records[0].decode().splitlines()
        return calls

    def pauses(self):
        return self.calls.count("sleep 0.5")

    def probe(self):
        return [call for call in self.calls if call.startswith("probe ")]

    def assert_took(self, partition, pauses=0, init="/sbin/init"):
        device = f"{self.dev}/{partition}"
        self.assertEqual(self.probe(), [f"probe root={device} reboot=true"], self.kmsg)
        self.assertIn(f"mount {device} {self.rootfs}", self.calls)
        self.assertEqual(self.calls[-1], f"switch_root {self.rootfs} {init}")
        self.assertEqual(self.pauses(), pauses, self.kmsg)
        self.assertIn(f"<6>rootwait: took {device} for root=", "\n".join(self.kmsg))
        self.assertFalse([call for call in self.calls if call.startswith(("reboot", "umount"))])

    def assert_refused(self, why, pauses=0, root="PARTLABEL=rootfsB"):
        # A refusal reboots before the root module, with root= as /init read it.
        self.assertEqual(self.probe(), [])
        self.assertEqual(self.calls[-2:], ["sleep 5", f"reboot -f root={root}"])
        self.assertEqual(self.pauses(), pauses, self.kmsg)
        errors = [line for line in self.kmsg if line.startswith("<3>")]
        self.assertEqual(len(errors), 3, self.kmsg)
        self.assertTrue(errors[0].startswith(f"<3>rootwait: looked for root={root}; "), errors)
        self.assertIn(why, errors[2])
        self.assertFalse([call for call in self.calls if call.startswith(("mount /", "sh"))])
        return errors


class RootFormTests(InitramfsCase):
    def test_partlabel_on_the_laptop(self):
        self.laptop()
        self.boot()
        self.assert_took("sda4")
        log = "\n".join(self.kmsg)
        self.assertIn("<6>rootwait: root=PARTLABEL=rootfsB init=/sbin/init", log)
        self.assertIn(f"<6>rootwait: GRUB reported partition {LAPTOP_ESP} as the one it was loaded "
                      "from", log)
        self.assertIn(f"<6>rootwait: boot disk sda: it holds the partition GRUB reported, {LAPTOP_ESP}",
                      log)
        self.assertIn(f"took {self.dev}/sda4 for root=PARTLABEL=rootfsB after 0.00 s", log)
        self.assertIn(f"the root {self.dev}/sda4 holds /sbin/init", log)

    def test_partuuid_compared_without_case(self):
        self.laptop()
        rootfs_b = (self.root / "sys" / USB_STICK / "sda4/uevent").read_text()
        partuuid = re.search(r"^PARTUUID=(.*)$", rootfs_b, re.M).group(1)
        # A copy of slot B on the other disk, as a cloned partition would be.
        self.disk("nvme1n1", NVME1, {4: ("rootfsB", partuuid.upper())})
        self.cmdline(f"root=PARTUUID={partuuid.upper()} rw")
        self.boot()
        self.assert_took("sda4")

    def test_upper_case_ids_in_sys(self):
        self.report(LAPTOP_ESP)
        self.disk("sda", USB_STICK, {number: (name, partuuid.upper()) for number, (name, partuuid)
                                     in wendyos(esp=LAPTOP_ESP).items()})
        self.disk("nvme1n1", NVME1, wendyos())
        self.boot()
        self.assert_took("sda4")

    def test_device_path(self):
        self.laptop()
        self.cmdline(f"root={self.dev}/sda3 rw")
        self.boot()
        self.assert_took("sda3")
        self.assertIn(f"<6>rootwait: took {self.dev}/sda3 for root={self.dev}/sda3 after 0.00 s",
                      self.kmsg)

    def test_device_path_that_appears_late(self):
        self.disk("sda", USB_STICK, wendyos(), nodes=False)
        self.after_sleep(7, f"ln -s {BLOCK_DEVICE} {self.dev}/sda3")
        self.cmdline(f"root={self.dev}/sda3 rw")
        self.boot()
        self.assert_took("sda3", pauses=7)

    def test_device_path_that_never_appears(self):
        self.laptop()
        self.cmdline(f"root={self.dev}/sdb4 rw")
        self.boot()
        self.assert_refused("did not appear within 60 seconds", pauses=LIMIT,
                            root=f"{self.dev}/sdb4")

    def test_device_path_must_be_a_block_device(self):
        (self.dev / "sdb4").write_text("")
        self.cmdline(f"root={self.dev}/sdb4 rw")
        self.boot()
        self.assert_refused("did not appear within 60 seconds", pauses=LIMIT,
                            root=f"{self.dev}/sdb4")

    def test_other_forms_are_left_to_the_root_module(self):
        self.laptop()
        for root in ("LABEL=rootfsB", "UUID=0b8b5f1c-0000-4000-8000-000000000000", "PARTLABEL=",
                     "PARTUUID=", ""):
            with self.subTest(root=root):
                self.cmdline(f"root={root} rw" if root else "rw")
                self.boot()
                self.assertEqual(self.probe(), [f"probe root={root} reboot=true"])
                self.assertEqual(len(self.kmsg), 2, self.kmsg)
                self.assertTrue(self.kmsg[1].startswith("<4>rootwait: root="), self.kmsg)
                self.assertIn("left to the root module, which cannot find a UUID= or LABEL= root "
                              "without udev, so the device then reboots", self.kmsg[1])
                # The root module finds nothing and its own failure reboots.
                self.assertEqual(self.pauses(), 0)
                self.assertTrue(self.calls[-1].startswith("reboot -f"), self.calls)

    def test_last_root_word_wins(self):
        # /init keeps the last root= word, as on a Pi whose firmware adds its own.
        self.laptop()
        self.cmdline(f"root={self.dev}/sda3 rootwait root=PARTLABEL=rootfsB rw")
        self.boot()
        self.assert_took("sda4")

    def test_pi_sd_card(self):
        # A Pi starts the kernel without EFI. The built cmdline.txt (rpi-cmdline.bb), then the
        # boot script's own words. On a board the firmware's own words come before these:
        # test_pi_nvme covers that.
        shutil.rmtree(self.root / "sys/firmware")
        self.node("mmcblk0p3")
        self.cmdline("dwc_otg.lpm_enable=0 console=serial0,115200 root=/dev/mmcblk0p2 "
                     "rootfstype=ext4 rootwait console=serial0,115200 modules-load=dwc2  "
                     "logo.nologo net.ifnames=0 "
                     f"root={self.dev}/mmcblk0p3 rootwait rw")
        self.boot()
        device = f"{self.dev}/mmcblk0p3"
        self.assertEqual(self.errors, "")
        self.assertEqual(self.probe(), [f"probe root={device} reboot=true"], self.kmsg)
        # rootfstype=ext4 from cmdline.txt reaches the root module's mount.
        self.assertIn(f"mount -text4 {device} {self.rootfs}", self.calls)
        self.assertEqual(self.calls[-1], f"switch_root {self.rootfs} /sbin/init")
        self.assertEqual(self.pauses(), 0, self.kmsg)
        self.assertIn(f"<6>rootwait: took {device} for root={device} after 0.00 s", self.kmsg)

    def test_pi_nvme(self):
        # /proc/cmdline of a Pi 5 that booted WendyOS 0.16.2 from NVMe, with a made-up MAC
        # address: the firmware's words, then cmdline.txt, then the boot script's words.
        shutil.rmtree(self.root / "sys/firmware")
        self.node("nvme0n1p4")
        self.cmdline("reboot=w coherent_pool=1M 8250.nr_uarts=1 pci=pcie_bus_safe "
                     "cgroup_disable=memory numa_policy=interleave "
                     "nvme.max_host_mem_size_mb=0  numa=fake=8 system_heap.max_order=0 "
                     "smsc95xx.macaddr=02:00:00:00:00:01 vc_mem.mem_base=0x3fc00000 "
                     "vc_mem.mem_size=0x40000000  dwc_otg.lpm_enable=0 "
                     "console=ttyAMA10,115200 root=/dev/mmcblk0p2 rootfstype=ext4 rootwait "
                     "console=ttyAMA10,115200 modules-load=dwc2  logo.nologo net.ifnames=0 "
                     f"root={self.dev}/nvme0n1p4 rootwait rw")
        self.boot()
        device = f"{self.dev}/nvme0n1p4"
        # /init makes a shell variable of every word. None of them may stop it.
        self.assertEqual(self.errors, "")
        self.assertEqual(self.probe(), [f"probe root={device} reboot=true"], self.kmsg)
        self.assertIn(f"mount -text4 {device} {self.rootfs}", self.calls)
        self.assertEqual(self.calls[-1], f"switch_root {self.rootfs} /sbin/init")
        self.assertEqual(self.pauses(), 0, self.kmsg)
        self.assertIn(f"<6>rootwait: took {device} for root={device} after 0.00 s", self.kmsg)

    def pi_usb(self, partuuid, gadget=True):
        """/proc/cmdline of a Pi booted from a USB disk: the built cmdline.txt, then the boot
        script's words. U-Boot cannot name the disk's kernel device, so the script passes the
        slot's PARTUUID. The firmware's own words are left out: test_pi_nvme covers them."""
        shutil.rmtree(self.root / "sys/firmware")
        self.cmdline("dwc_otg.lpm_enable=0 console=serial0,115200 root=/dev/mmcblk0p2 "
                     "rootfstype=ext4 rootwait console=serial0,115200 "
                     + ("modules-load=dwc2 " if gadget else "") + "logo.nologo net.ifnames=0 "
                     f"root=PARTUUID={partuuid} rootwait rw")

    def assert_pi_usb_took(self, partition, partuuid):
        # No EFI on a Pi, so no report: the lone candidate is taken after the wait.
        device = f"{self.dev}/{partition}"
        self.assertEqual(self.errors, "")
        self.assertEqual(self.probe(), [f"probe root={device} reboot=true"], self.kmsg)
        self.assertIn(f"mount -text4 {device} {self.rootfs}", self.calls)
        self.assertEqual(self.calls[-1], f"switch_root {self.rootfs} /sbin/init")
        self.assertEqual(self.pauses(), SETTLE, self.kmsg)
        self.assertIn("<6>rootwait: GRUB gave no report: the firmware variables are not "
                      "available", self.kmsg)
        self.assertIn(f"<6>rootwait: took {device} for root=PARTUUID={partuuid} after 5.00 s",
                      self.kmsg)

    def test_pi_usb_gpt(self):
        # A Pi 4 on a GPT disk (rpi-wendy-ab.wks), slot B. The /sys path is the laptop's USB
        # stick: the module reads only what is under /sys/block.
        ids = wendyos()
        self.disk("sda", USB_STICK, ids)
        self.pi_usb(ids[4][1])
        self.boot()
        self.assert_pi_usb_took("sda4", ids[4][1])

    def test_pi_usb_mbr(self):
        # A Pi 3 on an MBR disk (rpi-wendy-ab-mbr.wks): boot, rootfsA and rootfsB are p1 to
        # p3, the extended partition p4, config and data p5 and p6. MBR has no partition names,
        # and both the kernel and U-Boot's "part uuid" give <disk signature>-<partition number>.
        # The kernel gives the extended partition no ID (block/partitions/msdos.c). Slot B is
        # p3. No USB gadget on the Pi 3.
        self.disk("sda", USB_STICK, {number: ("", f"1a2b3c4d-{number:02d}")
                                     for number in range(1, 7)})
        extended = self.root / "sys" / USB_STICK / "sda4/uevent"
        extended.write_text(extended.read_text().replace("PARTUUID=1a2b3c4d-04\n", ""))
        self.pi_usb("1a2b3c4d-03", gadget=False)
        self.boot()
        self.assert_pi_usb_took("sda3", "1a2b3c4d-03")

    def test_pi_usb_two_disks(self):
        # Two USB disks written from one image file share their partition IDs. Without a
        # report the module cannot tell which one U-Boot loaded the kernel from. The second
        # disk's /sys path is made up next to the laptop's USB stick.
        ids = wendyos()
        self.disk("sda", USB_STICK, ids)
        self.disk("sdb", USB_STICK[:-len("sda")] + "sdb", ids)
        self.pi_usb(ids[4][1])
        self.boot()
        errors = self.assert_refused("more than one candidate, and the boot disk is unknown",
                                     root=f"PARTUUID={ids[4][1]}")
        self.assertEqual(errors[1], "<3>rootwait: candidates (disk/partition): sda/sda4 sdb/sdb4")

    def test_orange_pi_sd_card_and_emmc(self):
        # The bootargs of the Orange Pi 5 Pro's boot script (boot-ab-rockchip.cmd.in) in a
        # release build: the microSD is mmc 1 and the eMMC mmc 0. The board starts the kernel
        # without EFI. /init makes bootparam_rootwait=60 of rootwait=60 and nothing reads it:
        # the module's own 60 seconds bound the wait.
        shutil.rmtree(self.root / "sys/firmware")
        for partition in ("mmcblk1p3", "mmcblk0p4"):
            with self.subTest(partition=partition):
                self.node(partition)
                device = f"{self.dev}/{partition}"
                self.cmdline(f"console=tty0 root={device} rootwait=60 rw panic=10")
                self.boot()
                self.assertEqual(self.errors, "")
                # No rootfstype=: the root module's mount names no type.
                self.assert_took(partition)
                self.assertIn(f"<6>rootwait: took {device} for root={device} after 0.00 s",
                              self.kmsg)

    def test_orange_pi_nvme(self):
        # As above, from NVMe, in a debug build: the debug UART comes last.
        shutil.rmtree(self.root / "sys/firmware")
        self.node("nvme0n1p4")
        device = f"{self.dev}/nvme0n1p4"
        self.cmdline(f"console=tty0 console=ttyS2,1500000n8 root={device} rootwait=60 rw "
                     "panic=10")
        self.boot()
        self.assertEqual(self.errors, "")
        self.assert_took("nvme0n1p4")
        self.assertIn(f"<6>rootwait: took {device} for root={device} after 0.00 s", self.kmsg)

    def qcom_board(self, disk, partition_list, machine, others):
        """The disks of a Qualcomm board: the shipped partition list on the disk WendyOS is on,
        and the firmware's own disks. The /sys paths are made up: the module reads only what is
        under /sys/block. Returns the ID of the boot partition."""
        partitions = qcom_partitions(partition_list, machine)
        self.disk(disk, f"devices/made-up/{disk}", partitions)
        for name, labels in others.items():
            self.disk(name, f"devices/made-up/{name}",
                      {number: (label, str(uuid.uuid4()))
                       for number, label in enumerate(labels, start=1)})
        boot = qcom_boot_name(machine)
        return next(partuuid for label, partuuid in partitions.values() if label == boot)

    def assert_qcom_took(self, disk, partition, esp, root):
        """The two states the module can meet on a board in the field. With GRUB's report, the
        root is taken at once. Without it, as on a board updated over the air, which keeps the
        GRUB it was flashed with, the lone candidate is taken after the wait."""
        (self.root / "proc/uptime").write_text("12.34 3.00\n")
        self.report(esp)
        self.boot()
        # /init makes a shell variable of every word of the command line. None may stop it.
        self.assertEqual(self.errors, "")
        self.assert_took(partition)
        self.assertIn(f"<6>rootwait: boot disk {disk}: it holds the partition GRUB reported, {esp}",
                      self.kmsg)
        (self.efivars / f"LoaderDevicePartUUID-{GRUB_GUID}").unlink()
        (self.root / "proc/uptime").write_text("12.34 3.00\n")
        self.boot()
        self.assertEqual(self.errors, "")
        self.assert_took(partition, pauses=SETTLE)
        self.assertIn("<6>rootwait: GRUB gave no report: the boot loader did not set "
                      "LoaderDevicePartUUID", self.kmsg)
        self.assertIn(f"took {self.dev}/{partition} for root={root} after 5.00 s",
                      "\n".join(self.kmsg))

    def test_dragonwing_ufs(self):
        # /proc/cmdline of an IQ-9075 (slot B) and of an IQ-8275 (slot A) that run WendyOS:
        # GRUB's own first word, then the line from grubAB-qcom.cfg. WendyOS is on UFS unit 0.
        # Both run on the IQ-9075's other disks; the IQ-8275 has one partition more on the
        # fourth unit.
        esp = self.qcom_board("sda", QCOM_LIST, QCOM_MACHINE, IQ_FIRMWARE)
        for slot, number in (("rootfsB", 4), ("rootfsA", 3)):
            with self.subTest(slot=slot):
                self.cmdline(f"BOOT_IMAGE=(hd6,gpt{number})/boot/Image root=PARTLABEL={slot} rw "
                             "rootwait console=ttyMSM0,115200")
                self.assert_qcom_took("sda", f"sda{number}", esp, f"PARTLABEL={slot}")

    def test_uno_q_emmc(self):
        # /proc/cmdline of an Arduino UNO Q that runs WendyOS. The eMMC holds the firmware's 66
        # partitions before WendyOS's five, so slot A is partition 69.
        esp = self.qcom_board("mmcblk0", UNO_Q_LIST, UNO_Q_MACHINE, UNO_Q_BOOT_AREAS)
        self.cmdline("BOOT_IMAGE=(hd0,gpt69)/boot/Image root=PARTLABEL=rootfsA rw rootwait "
                     "console=ttyMSM0,115200 clk_ignore_unused pd_ignore_unused "
                     "deferred_probe_timeout=30")
        self.assert_qcom_took("mmcblk0", "mmcblk0p69", esp, "PARTLABEL=rootfsA")


class ReportTests(InitramfsCase):
    """R1: GRUB reported the partition it was loaded from; its disk is the boot disk."""

    def test_report_names_an_nvme_disk(self):
        self.report(SECOND)
        self.disk("sda", USB_STICK, wendyos())
        self.disk("nvme0n1", NVME0, wendyos(esp=SECOND))
        self.boot()
        self.assert_took("nvme0n1p4")

    def test_report_in_upper_case(self):
        self.laptop()
        self.disk("nvme1n1", NVME1, wendyos())
        self.report(LAPTOP_ESP.upper())
        self.boot()
        self.assert_took("sda4")
        self.assertIn(f"<6>rootwait: GRUB reported partition {LAPTOP_ESP} as the one it was loaded "
                      "from", self.kmsg)

    def test_report_without_the_nul(self):
        # GRUB writes the NUL; text that is a whole partition ID counts without it too.
        self.laptop()
        self.report(grub_report(LAPTOP_ESP, terminator=""))
        self.boot()
        self.assert_took("sda4")

    def test_boot_disk_waits_for_its_own_candidate(self):
        self.report(LAPTOP_ESP)
        self.disk("nvme1n1", NVME1, wendyos())
        partitions = wendyos(esp=LAPTOP_ESP)
        rootfs_b = partitions.pop(4)
        self.disk("sda", USB_STICK, partitions)
        self.after_sleep(40, f"mkdir {self.root}/sys/{USB_STICK}/sda4\n"
                             f"echo 4 > {self.root}/sys/{USB_STICK}/sda4/partition\n"
                             f"printf 'DEVNAME=sda4\\nDEVTYPE=partition\\nPARTNAME={rootfs_b[0]}\\n"
                             f"PARTUUID={rootfs_b[1]}\\n' > {self.root}/sys/{USB_STICK}/sda4/uevent\n"
                             f"ln -s {BLOCK_DEVICE} {self.dev}/sda4")
        self.boot()
        # Well past the wait of R2, and the other disk's candidate is never taken.
        self.assert_took("sda4", pauses=40)
        self.assertIn("<6>rootwait: waiting: no candidate on the boot disk yet", self.kmsg)

    def test_boot_disk_without_candidate_refuses_at_the_end(self):
        self.report(LAPTOP_ESP)
        self.disk("nvme1n1", NVME1, wendyos())
        self.disk("sda", USB_STICK, {1: ("boot", LAPTOP_ESP)})
        self.boot()
        errors = self.assert_refused("no candidate on the boot disk yet", pauses=LIMIT)
        self.assertIn("boot disk sda", errors[0])
        self.assertEqual(errors[1], "<3>rootwait: candidates (disk/partition): nvme1n1/nvme1n1p4")

    def test_two_candidates_on_the_boot_disk_refuse_at_once(self):
        self.report(LAPTOP_ESP)
        partitions = wendyos(esp=LAPTOP_ESP)
        partitions[6] = ("rootfsB", str(uuid.uuid4()))
        self.disk("sda", USB_STICK, partitions)
        self.boot()
        errors = self.assert_refused("more than one candidate on the boot disk")
        self.assertEqual(errors[1], "<3>rootwait: candidates (disk/partition): sda/sda4 sda/sda6")

    def test_candidate_waits_for_its_device_node(self):
        later = self.laptop(nodes=False)
        self.after_sleep(3, later)
        self.boot()
        self.assert_took("sda4", pauses=3)
        self.assertIn(f"<6>rootwait: waiting: {self.dev}/sda4 does not exist yet", self.kmsg)

    def test_boot_disk_that_appears_late_wins_over_a_disk_with_a_candidate(self):
        self.report(LAPTOP_ESP)
        self.disk("nvme1n1", NVME1, wendyos())
        later = self.disk("sda", USB_STICK, wendyos(esp=LAPTOP_ESP), nodes=False, link=False)
        self.after_sleep(SETTLE + 30, later)
        self.boot()
        # Nothing is taken before the boot disk appears, and R2 never stands in.
        self.assert_took("sda4", pauses=SETTLE + 30)
        self.assertNotIn(f"mount {self.dev}/nvme1n1p4 {self.rootfs}", self.calls)
        self.assertIn("<6>rootwait: waiting: the boot disk has not appeared yet", self.kmsg)

    def test_boot_disk_that_never_appears_refuses_at_the_end(self):
        self.report(LAPTOP_ESP)
        self.disk("nvme1n1", NVME1, wendyos())
        self.boot()
        errors = self.assert_refused("the boot disk has not appeared yet", pauses=LIMIT)
        self.assertIn(f"no disk holds the partition GRUB reported, {LAPTOP_ESP}, yet", errors[0])
        self.assertEqual(errors[1], "<3>rootwait: candidates (disk/partition): nvme1n1/nvme1n1p4")

    def test_reported_partition_on_two_disks_refuses_at_once(self):
        # Disks written from one image file share their partition IDs.
        self.report(LAPTOP_ESP)
        ids = wendyos(esp=LAPTOP_ESP)
        self.disk("sda", USB_STICK, ids)
        self.disk("nvme0n1", NVME0, ids)
        self.boot()
        errors = self.assert_refused("more than one disk holds the partition GRUB reported: "
                                     "nvme0n1 sda")
        self.assertIn(f"the partition GRUB reported, {LAPTOP_ESP}, is on more than one disk: "
                      "nvme0n1 sda", errors[0])

    def test_a_copy_seen_alone_is_taken(self):
        # The limit of R1: a copy of the boot disk that is the only disk with the reported
        # partition is taken at once. The module cannot tell it from the boot disk.
        self.report(LAPTOP_ESP)
        self.disk("nvme0n1", NVME0, wendyos(esp=LAPTOP_ESP))
        self.boot()
        self.assert_took("nvme0n1p4")

    def test_two_wendyos_disks_with_one_boot_disk(self):
        self.laptop()
        self.disk("nvme1n1", NVME1, wendyos())
        self.boot()
        self.assert_took("sda4")


class NoReportTests(InitramfsCase):
    """R2: no usable report from GRUB, so only the candidates count."""

    def no_report(self):
        """Cases without a usable report, with the reason the module logs."""
        bad = "LoaderDevicePartUUID does not hold a partition ID"
        good = grub_report(LAPTOP_ESP)
        return {
            "no variable": (None, "the boot loader did not set LoaderDevicePartUUID"),
            "empty": (b"", bad),
            "attributes only": (good[:4], bad),
            "cut in the middle": (good[:40], bad),
            "odd length": (good[:-1], bad),
            "ASCII instead of UTF-16": (good[:4] + LAPTOP_ESP.encode() + b"\0", bad),
            "a character outside ASCII": (grub_report(LAPTOP_ESP[:-1] + "\u00e9"), bad),
            # U+0134: its low byte is the digit 4.
            "a wide character with a digit's low byte": (grub_report(LAPTOP_ESP[:-1] + "\u0134"), bad),
            "not hex": (grub_report(LAPTOP_ESP[:-1] + "g"), bad),
            "no dashes": (grub_report(LAPTOP_ESP.replace("-", "") + "0000"), bad),
            "braces": (grub_report("{" + LAPTOP_ESP + "}"), bad),
            "one character more": (grub_report(LAPTOP_ESP + "0"), bad),
            "one character less": (grub_report(LAPTOP_ESP[:-1]), bad),
            "a word": (grub_report("not a partition ID"), bad),
        }

    def test_single_candidate_is_taken_after_5_seconds(self):
        self.disk("nvme0n1", NVME0, windows())
        self.disk("sda", USB_STICK, wendyos(esp=LAPTOP_ESP))
        for case, (data, reason) in self.no_report().items():
            with self.subTest(case=case):
                (self.root / "proc/uptime").write_text("12.34 3.00\n")
                for entry in self.efivars.iterdir():
                    entry.unlink()
                if data is not None:
                    self.report(data)
                self.boot()
                self.assert_took("sda4", pauses=SETTLE)
                self.assertIn(f"<6>rootwait: GRUB gave no report: {reason}", self.kmsg)
                self.assertIn(f"<6>rootwait: boot disk unknown: GRUB gave no report: {reason}",
                              self.kmsg)
                self.assertIn("<6>rootwait: waiting: one candidate, but the boot disk is unknown: "
                              "waiting 5 seconds for other disks", self.kmsg)
                self.assertIn(f"took {self.dev}/sda4 for root=PARTLABEL=rootfsB after 5.00 s",
                              "\n".join(self.kmsg))

    def test_two_candidates_refuse_at_once(self):
        self.disk("sda", USB_STICK, wendyos())
        self.disk("nvme1n1", NVME1, wendyos())
        self.boot()
        errors = self.assert_refused("more than one candidate, and the boot disk is unknown")
        self.assertIn("boot disk unknown: GRUB gave no report: the boot loader did not set "
                      "LoaderDevicePartUUID", errors[0])
        self.assertEqual(errors[1],
                         "<3>rootwait: candidates (disk/partition): nvme1n1/nvme1n1p4 sda/sda4")

    def test_second_candidate_within_the_wait_refuses(self):
        self.disk("sda", USB_STICK, wendyos())
        later = self.disk("nvme1n1", NVME1, wendyos(), link=False)
        self.after_sleep(SETTLE - 3, later)
        self.boot()
        self.assert_refused("more than one candidate, and the boot disk is unknown",
                            pauses=SETTLE - 3)

    def test_no_candidate_refuses_after_60_seconds(self):
        self.disk("nvme0n1", NVME0, windows())
        self.boot()
        errors = self.assert_refused("nothing to take within 60 seconds: no candidate yet",
                                     pauses=LIMIT)
        self.assertEqual(errors[1], "<3>rootwait: candidates (disk/partition): none")
        self.assertIn("after 60.00 s", errors[2])

    def test_late_single_candidate_is_taken(self):
        later = self.disk("sda", USB_STICK, wendyos(), link=False)
        self.after_sleep(50, later)
        self.boot()
        self.assert_took("sda4", pauses=50)

    def test_the_limit_is_real_time(self):
        # Each pause costs a whole second, as when the lookup itself is slow.
        (self.root / "hooks/every").write_text("stub_now=$((stub_now + 50))\n")
        self.disk("sda", USB_STICK, wendyos())
        self.disk("nvme1n1", NVME1, {9: ("other", str(uuid.uuid4()))})
        self.cmdline("root=PARTLABEL=missing rw")
        self.boot()
        self.assert_refused("within 60 seconds", pauses=LIMIT // 2, root="PARTLABEL=missing")
        self.assertIn("after 60.00 s", self.kmsg[-1])

    def test_the_wait_is_real_time(self):
        (self.root / "hooks/every").write_text("stub_now=$((stub_now + 50))\n")
        self.disk("sda", USB_STICK, wendyos())
        self.boot()
        self.assert_took("sda4", pauses=SETTLE // 2)

    def test_clock_that_cannot_be_read_counts_the_pauses(self):
        (self.root / "clock").unlink()
        for uptime in (None, "", "abc 1.00\n", "09.99 1.00\n", "1x.22 1.00\n", "1.2.33 1.00\n",
                       "12.3 1.00\n", "-5.00 1.00\n", "99999999999999999.00 1.00\n"):
            with self.subTest(uptime=uptime):
                path = self.root / "proc/uptime"
                path.unlink(missing_ok=True)
                if uptime is not None:
                    path.write_text(uptime)
                self.boot()
                self.assert_refused("nothing to take within 60 seconds", pauses=LIMIT)

    def test_leading_zeros_in_the_clock(self):
        # 0.09 s since boot, held there: "009" is not a valid octal number in ash arithmetic.
        (self.root / "clock").unlink()
        (self.root / "proc/uptime").write_text("0.09 0.00\n")
        self.disk("sda", USB_STICK, wendyos())
        self.boot()
        self.assert_took("sda4", pauses=SETTLE)


class FailureTests(InitramfsCase):
    def test_init_program(self):
        self.laptop()
        cases = [("file", "", True), ("merged", "", True), ("absolute", "", True),
                 ("to-a-link", "", True), ("links-40", "", True),
                 ("outside", "", False), ("missing-absolute", "", False),
                 ("missing-relative", "", False), ("loop", "", False), ("self", "", False),
                 ("links-41", "", False), ("none", "", False), ("not-executable", "", False),
                 ("folder", "", False), ("link-to-not-executable", "", False),
                 ("link-to-folder", "", False),
                 # init= through the root's own /lib -> usr/lib link, and init= to nothing.
                 ("merged", "/lib/systemd/systemd", True), ("none", "/lib/systemd/missing", False)]
        for mode, init, ok in cases:
            with self.subTest(mode=mode, init=init):
                (self.root / "mount-mode").write_text(mode)
                self.cmdline("root=PARTLABEL=rootfsB rw" + (f" init={init}" if init else ""))
                self.boot()
                init = init or "/sbin/init"
                if ok:
                    self.assert_took("sda4", init=init)
                    continue
                device = f"{self.dev}/sda4"
                self.assertIn(f"mount {device} {self.rootfs}", self.calls)
                self.assertEqual(self.calls[-3:], [f"umount {self.rootfs}", "sleep 5",
                                                   f"reboot -f root={device}"])
                self.assertIn(f"<3>rootwait: looked for {init} on the root {device}: it is "
                              "missing, so the root is not used", self.kmsg)

    def test_failed_mount_reboots(self):
        self.laptop()
        (self.root / "mount-mode").write_text("fail")
        self.boot()
        # The root module's own short retry, then its failure reboots.
        self.assertEqual(self.calls.count("sleep 1"), 6)
        self.assertEqual(self.calls[-1], f"reboot -f root={self.dev}/sda4")

    def test_reboot_wins_over_a_rescue_shell(self):
        self.disk("sda", USB_STICK, wendyos())
        self.disk("nvme1n1", NVME1, wendyos())
        self.cmdline("root=PARTLABEL=rootfsB init_fatal_sh")
        self.boot()
        self.assert_refused("more than one candidate")
        self.assertIn("<6>rootwait: init_fatal_sh is ignored: a failure reboots", self.kmsg)

    def test_refusal_message_reaches_the_console_without_kmsg(self):
        self.disk("sda", USB_STICK, wendyos())
        self.disk("nvme1n1", NVME1, wendyos())
        self.boot(rootwait_kmsg=self.root / "missing/kmsg")
        self.assertEqual(self.kmsg, [])
        self.assertEqual(self.calls[-2:], ["sleep 5", "reboot -f root=PARTLABEL=rootfsB"])
        self.assertIn("rootwait: candidates (disk/partition): nvme1n1/nvme1n1p4 sda/sda4",
                      self.console)
        self.assertIn("rootwait: no root partition taken, rebooting", self.console)


class HostileInputTests(InitramfsCase):
    """Nothing may end the shell, which is PID 1: every run ends in a reboot or a switch."""

    def test_missing_trees(self):
        self.laptop()
        # Without efivars there is no report (R2): the lone candidate after the wait.
        for paths, took in (({"rootwait_efivars": self.root / "missing/efivars"}, True),
                            ({"rootwait_sysblock": self.root / "missing/block"}, False),
                            ({"rootwait_devdir": self.root / "missing/dev"}, False),
                            ({"rootwait_uptime": self.root / "missing/uptime"}, True)):
            with self.subTest(paths=paths):
                self.boot(**paths)
                if took:
                    self.assert_took("sda4", pauses=SETTLE if "rootwait_efivars" in paths else 0)
                    if "rootwait_efivars" in paths:
                        self.assertIn("<6>rootwait: GRUB gave no report: the firmware variables "
                                      "are not available", self.kmsg)
                else:
                    self.assert_refused("within 60 seconds", pauses=LIMIT)

    @unittest.skipIf(os.geteuid() == 0, "root reads files whatever their mode")
    def test_unreadable_sys_files(self):
        self.laptop()
        for partition in ("sda1", "sda4"):
            (self.root / "sys" / USB_STICK / partition / "uevent").chmod(0)
        self.boot()
        # Without sda1's ID the boot disk is not known, and sda4 is not a candidate.
        self.assert_refused("within 60 seconds", pauses=LIMIT)

    @unittest.skipIf(os.geteuid() == 0, "root reads files whatever their mode")
    def test_unreadable_report(self):
        self.laptop()
        (self.efivars / f"LoaderDevicePartUUID-{GRUB_GUID}").chmod(0)
        self.boot()
        self.assert_took("sda4", pauses=SETTLE)
        self.assertIn("<6>rootwait: GRUB gave no report: LoaderDevicePartUUID cannot be read",
                      self.kmsg)

    def test_odd_root_words(self):
        self.laptop()
        for root in ("PARTLABEL=*", "PARTLABEL=-n", "PARTLABEL=[", "PARTLABEL=a%sb",
                     "PARTUUID=*", "PARTUUID=-e", "PARTLABEL=rootfsB/../x"):
            with self.subTest(root=root):
                self.cmdline(f"root={root} rw")
                self.boot()
                self.assert_refused("within 60 seconds", pauses=LIMIT, root=root)

    def test_odd_sys_entries(self):
        self.laptop()
        sda = self.root / "sys" / USB_STICK
        # A partition file without uevent, a uevent with junk, and stray entries in /sys/block.
        (sda / "sda7").mkdir()
        (sda / "sda7/partition").write_text("7\n")
        (sda / "sda8").mkdir()
        (sda / "sda8/partition").write_text("8\n")
        (sda / "sda8/uevent").write_bytes(b"PARTNAME\nPARTUUID\n\xff\xfe=\nPARTNAME=rootfsA\n")
        (self.root / "sys/block/stray").write_text("")
        (self.root / "sys/block/dangling").symlink_to("../devices/missing")
        self.boot()
        self.assert_took("sda4")

    def test_report_that_is_not_a_file(self):
        self.laptop()
        (self.efivars / f"LoaderDevicePartUUID-{GRUB_GUID}").unlink()
        (self.efivars / f"LoaderDevicePartUUID-{GRUB_GUID}").mkdir()
        self.boot()
        self.assert_took("sda4", pauses=SETTLE)

    def test_applets_missing_from_the_initramfs_are_not_found(self):
        missing = self.available - INITRD_APPLETS
        named = sorted(name for name in missing if re.fullmatch(r"[A-Za-z_]\w*", name))
        result = subprocess.run(
            [BUSYBOX, "sh", "-c", f'. {self.stub_file}\nfor n in {" ".join(named)}; do\n'
             '    "$n" --help >/dev/null 2>&1; [ $? -eq 127 ] || echo "$n"\ndone'],
            env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(result.stdout, "", "these ran although the initramfs lacks them")
        # A function cannot take these names, so the module must not use them.
        for name in missing - set(named):
            self.assertNotRegex(MODULE.read_text(), rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", name)


class ShippedFileTests(unittest.TestCase):
    def test_only_the_path_lines_differ_in_the_tests(self):
        paths = ("rootwait_kmsg", "rootwait_devdir", "rootwait_sysblock", "rootwait_efivars",
                 "rootwait_uptime")
        lines = MODULE.read_text().splitlines()
        defined = [line.split("=", 1)[0] for line in lines if re.match(r"rootwait_\w+=/", line)]
        self.assertEqual(sorted(defined), sorted(paths))

    def test_installed_before_the_root_module(self):
        self.assertLess(INSTALLED, "90-rootfs")
        self.assertEqual(INSTALLED.split("-", 1)[1], "rootwait")
        self.assertIn(f'FILES:${{PN}} = "/init.d/{INSTALLED}"', RECIPE.read_text())


# Skipped without shellcheck, except when CI is set: there it fails instead. CI does not run
# this file yet (see InitramfsCase).
@unittest.skipIf(not SHELLCHECK and not os.environ.get("CI"), "needs shellcheck")
class ShellcheckTests(unittest.TestCase):
    def test_shellcheck(self):
        self.assertTrue(SHELLCHECK, "needs shellcheck")
        result = subprocess.run([SHELLCHECK, "-s", "sh", str(MODULE)], capture_output=True,
                                text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
