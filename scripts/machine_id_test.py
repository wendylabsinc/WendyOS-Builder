"""Run the initramfs step and the service script that keep the machine ID on /config, as the
recipe installs them, against a made-up /sys and stand-ins for mount, umount and blkid."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "recipes-core/machine-id/machine-id_1.0.bb"
FILES = RECIPE.parent / "files"
HOOK = (ROOT / "meta-tegra-extensions/recipes-core/initrdscripts/tegra-minimal-init"
        / "platform-pre-switchroot")
MODULE = "init.d/95-machineid"
SCRIPT = "usr/sbin/machine-id.sh"
UNIT = "usr/lib/systemd/system/machine-id.service"
SHELLCHECK = shutil.which("shellcheck")
BUSYBOX = shutil.which("busybox")
MISSING = None if BUSYBOX else "needs busybox: the initramfs runs the step under its ash"

ID = "0123456789abcdef0123456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"
NOT_VALID = {"short": ID[:-1], "long": ID + "0", "upper case": ID.upper(), "zeros": "0" * 32,
             "empty": "", "uninitialized": "uninitialized", "two lines": f"{ID}\n{ID}"}
# Not the real options, so a value written into the hook itself is noticed.
RUN_MOUNT_OPTS = "mode=0700,size=1%"


def install(image, filename="machine-id", module=None):
    """Run the recipe's do_install into image."""
    unpack = image.parent / "unpack"
    shutil.copytree(FILES, unpack)
    if module is not None:
        (unpack / "machineid").write_text(module)
    body = re.search(r"^do_install\(\) \{\n(.*?)^\}", RECIPE.read_text(), re.S | re.M).group(1)
    values = {"D": image, "UNPACKDIR": unpack, "sbindir": "/usr/sbin",
              "systemd_system_unitdir": "/usr/lib/systemd/system", "MACHINE_ID_FILE": filename}
    script = re.sub(r"\$\{(\w+)\}", lambda m: str(values[m.group(1)]), body)
    # bitbake runs shell tasks with -e and provides bbfatal.
    return subprocess.run(["sh", "-ec", 'bbfatal() { echo "$*" >&2; exit 1; }\n' + script],
                          text=True, capture_output=True, check=False)


# Without busybox these cases are skipped, except when CI is set: there they fail instead.
@unittest.skipIf(MISSING and not os.environ.get("CI"), MISSING)
class Case(unittest.TestCase):
    def setUp(self):
        if MISSING:
            self.fail(MISSING)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.image = self.root / "image"
        result = install(self.image)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.config = self.root / "config"
        self.config.mkdir()

    def replace(self, text, pairs):
        for old, new in pairs:
            self.assertIn(old, text)
            text = text.replace(old, str(new))
        return text


class ModuleTests(Case):
    """The stand-ins model a mount that succeeds for one filesystem type and shows the files of
    config/ in the mount folder, an unmount that succeeds or not, and a blkid that knows the labels
    it is given. Not modelled: the kernel's mounts, and the devices themselves."""

    def setUp(self):
        super().setUp()
        self.run_dir = self.root / "run"
        self.run_dir.mkdir()
        self.kmsg = self.root / "kmsg"
        self.calls = self.root / "calls"
        self.sys = self.root / "sys"
        (self.sys / "class/block").mkdir(parents=True)
        self.fstype = "ext4"
        self.umount_ok = True
        self.labels = None
        # Each write is kept, as in the kernel log.
        text = self.replace((self.image / MODULE).read_text(),
                            [("=/dev/kmsg\n", f"={self.kmsg}\n"),
                             ("machineid_devdir=/dev\n", f"machineid_devdir={self.root}/dev\n"),
                             ("=/sys/class/block\n", f"={self.sys}/class/block\n"),
                             ('>"$machineid_kmsg"', '>>"$machineid_kmsg"'),
                             ('"$bootparam_root" /run', f'"$bootparam_root" {self.run_dir}')])
        self.module = self.root / "95-machineid"
        self.module.write_text(text)

    def disk(self, name, partitions):
        """partitions: {number: GPT name, or None for a table without names}"""
        disk = self.sys / "devices" / name
        disk.mkdir(parents=True)
        (disk / "queue").mkdir()
        (self.sys / "class/block" / name).symlink_to(disk)
        for number, label in partitions.items():
            partition = f"{name}p{number}"
            (disk / partition).mkdir()
            (disk / partition / "partition").write_text(f"{number}\n")
            (disk / partition / "uevent").write_text(
                f"MAJOR=259\nDEVNAME={partition}\nDEVTYPE=partition\nPARTN={number}\n"
                + (f"PARTNAME={label}\n" if label else ""))
            (self.sys / "class/block" / partition).symlink_to(disk / partition)

    def gpt(self, name="nvme0n1"):
        self.disk(name, {1: "boot", 2: "config", 3: "rootfsA", 4: "rootfsB", 5: "data"})

    def mbr(self):
        self.disk("mmcblk0", {1: None, 2: None, 3: None, 4: None, 5: None, 6: None})

    def store(self, text=ID + "\n"):
        (self.config / "machine-id").write_text(text)

    def stubs(self):
        # Functions, because a distro busybox may run its own applets ahead of PATH.
        text = f"""
mount() {{
    echo "mount $*" >> {self.calls}
    for stub_last; do :; done
    case "$*" in
        "-t tmpfs "*) [ "{self.fstype}" != no-tmpfs ]; return ;;
        "-t {self.fstype} "*) cp -R {self.config}/. "$stub_last" ;;
        *) return 255 ;;
    esac
}}
umount() {{
    echo "umount $*" >> {self.calls}
    [ {int(self.umount_ok)} = 1 ] || return 1
    rm -rf "$1"/*
}}
command() {{
    if [ "$2" = blkid ]; then
        [ {int(self.labels is not None)} = 1 ]
        return
    fi
    [ "$2" = msg ] && type msg >/dev/null 2>&1
}}
blkid() {{
    echo "blkid $*" >> {self.calls}
    case "$*" in
"""
        for partition, label in (self.labels or {}).items():
            text += f'        "-p -s LABEL -o value {self.root}/dev/{partition}") echo "{label}" ;;\n'
        return text + "        *) return 2 ;;\n    esac\n}\n"

    def execute(self, body):
        """Runs body in the shell that sourced the module. The shell must go on afterwards."""
        for path in (self.kmsg, self.calls):
            path.unlink(missing_ok=True)
        driver = self.root / "driver"
        driver.write_text(f"{self.stubs()}\n{body}\necho still-running\n")
        result = subprocess.run([BUSYBOX, "sh", str(driver)], capture_output=True, text=True,
                                timeout=60, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "still-running", result.stderr)
        self.assertEqual(result.stderr, "")
        self.output = result.stdout
        self.log = self.kmsg.read_text().splitlines() if self.kmsg.is_file() else []
        self.called = self.calls.read_text().splitlines() if self.calls.exists() else []

    def boot(self, root="nvme0n1p3"):
        """Sources and runs the module as initramfs-framework's /init does."""
        name = MODULE.rsplit("/", 1)[1]
        self.execute(f"bootparam_root={self.root}/dev/{root}\n"
                     f"module={name}\nmodule=${{module#*-}}\nmodule=${{module%%-*}}\n"
                     f". {self.module}\n"
                     'eval "${module}_enabled" || echo disabled\n'
                     'eval "${module}_run"\necho "returned $?"')
        self.assertIn("returned 0", self.output)
        self.assertNotIn("disabled", self.output)

    def assert_handed_over(self, partition, fstype="ext4"):
        self.assertEqual((self.run_dir / "machine-id").read_text(), ID + "\n", self.log)
        mounts = [call for call in self.called if call.startswith("mount ")]
        self.assertTrue(mounts[-1].startswith(f"mount -t {fstype} -o ro"), mounts)
        self.assertTrue(mounts[-1].endswith(
            f" {self.root}/dev/{partition} {self.run_dir}/machineid-config"), mounts)
        self.assertEqual(sum(ID in line for line in self.log), 1, self.log)
        self.assertFalse([line for line in self.log if not line.startswith("<6>machineid: ")])
        self.assert_clean()

    def assert_nothing(self, why):
        self.assertFalse((self.run_dir / "machine-id").exists())
        line = self.log[-1]
        self.assertTrue(line.startswith("<4>machineid: "), self.log)
        self.assertIn(why, line)
        self.assertIn("nothing handed over", line)
        self.assert_clean()

    def assert_clean(self):
        self.assertFalse((self.run_dir / "machineid-config").exists())

    def assert_not_mounted(self):
        self.assertFalse([call for call in self.called if call.startswith("mount ")])

    def test_partition_named_config(self):
        self.gpt()
        # A second WendyOS disk is never looked at.
        self.gpt("nvme1n1")
        self.store()
        self.boot()
        self.assert_handed_over("nvme0n1p2")

    def test_fat(self):
        self.gpt()
        self.store()
        self.fstype = "vfat"
        self.boot()
        self.assert_handed_over("nvme0n1p2", "vfat")
        self.assertIn("mount -t vfat -o ro,codepage=437,iocharset=iso8859-1 ",
                      "\n".join(self.called))

    def test_id_without_a_line_end(self):
        self.gpt()
        self.store(ID)
        self.boot()
        self.assert_handed_over("nvme0n1p2")

    def test_two_partitions_named_config(self):
        self.disk("nvme0n1", {1: "config", 2: "config", 3: "rootfsA"})
        self.store()
        self.boot()
        self.assert_nothing("more than one partition named config on nvme0n1: nvme0n1p1 nvme0n1p2")
        self.assert_not_mounted()

    def test_names_but_no_config(self):
        self.disk("nvme0n1", {1: "boot", 2: None, 3: "rootfsA"})
        self.gpt("nvme1n1")
        self.labels = {"nvme0n1p2": "config"}
        self.store()
        self.boot()
        self.assert_nothing("no partition named config on nvme0n1")
        self.assertEqual(self.called, [])

    def test_mbr_label(self):
        self.mbr()
        self.labels = {"mmcblk0p1": "boot", "mmcblk0p5": "config"}
        self.store()
        self.boot("mmcblk0p2")
        self.assert_handed_over("mmcblk0p5")

    def test_mbr_two_labels(self):
        self.mbr()
        self.labels = {"mmcblk0p1": "config", "mmcblk0p5": "config"}
        self.store()
        self.boot("mmcblk0p2")
        self.assert_nothing("more than one partition with the label config on mmcblk0: "
                            "mmcblk0p1 mmcblk0p5")
        self.assert_not_mounted()

    def test_mbr_no_label(self):
        self.mbr()
        self.labels = {"mmcblk0p1": "boot"}
        self.boot("mmcblk0p2")
        self.assert_nothing("no partition with the label config on mmcblk0")

    def test_mbr_without_blkid(self):
        self.mbr()
        self.store()
        self.boot("mmcblk0p2")
        self.assert_nothing("no blkid")
        self.assertEqual(self.called, [])

    def test_device_name_that_is_not_plain(self):
        self.gpt()
        uevent = self.sys / "devices/nvme0n1/nvme0n1p2/uevent"
        for name in ("../sda1", "a b", ""):
            with self.subTest(name=name):
                uevent.write_text(f"DEVNAME={name}\nPARTNAME=config\n")
                self.boot()
                self.assert_nothing("not a plain kernel name")
                self.assert_not_mounted()

    def test_root_that_is_not_a_partition(self):
        self.gpt()
        self.store()
        for root in ("nvme0n1", "sdz9"):
            with self.subTest(root=root):
                self.boot(root)
                self.assert_nothing("is not a disk partition")

    def test_root_that_is_not_a_device_path(self):
        self.gpt()
        self.store()
        for root in ("", "PARTLABEL=rootfsA", "nvme0n1p3", f"{self.root}/dev/",
                     f"{self.root}/dev/disk/by-partlabel/rootfsA"):
            with self.subTest(root=root):
                self.execute(f'. {self.module}\nmachineid_handover "{root}" {self.run_dir}')
                self.assert_nothing("is not a path")

    def test_mount_fails(self):
        self.gpt()
        self.store()
        self.fstype = "none"
        self.boot()
        self.assert_nothing("cannot mount")
        self.assertEqual(len(self.called), 2, self.called)

    def test_mount_folder_fails(self):
        self.gpt()
        self.store()
        (self.run_dir / "machineid-config").write_text("")
        self.boot()
        self.assertFalse((self.run_dir / "machine-id").exists())
        self.assertIn("<3>machineid: cannot make the folder", self.log[-1])
        self.assert_not_mounted()

    def test_file_missing(self):
        self.gpt()
        self.boot()
        self.assert_nothing("no file machine-id on")
        self.assertEqual(self.called[-1], f"umount {self.run_dir}/machineid-config")

    def test_file_that_is_a_folder(self):
        self.gpt()
        (self.config / "machine-id").mkdir()
        self.boot()
        self.assert_nothing("no file machine-id on")

    def test_file_not_valid(self):
        self.gpt()
        for name, text in NOT_VALID.items():
            with self.subTest(name=name):
                self.store(text + "\n")
                self.boot()
                self.assert_nothing("holds no valid machine ID")
                self.assertEqual(self.called[-1], f"umount {self.run_dir}/machineid-config")

    def test_file_oom(self):
        self.gpt()
        # 33 MB, and the shell may use 20 MB. Not zero bytes: the shell drops those as it reads.
        self.store(f"{ID}\n" * 1_000_000)
        self.execute(f"ulimit -v 20000\n. {self.module}\n"
                     f"machineid_handover {self.root}/dev/nvme0n1p3 {self.run_dir}")
        self.assert_nothing("holds no valid machine ID")

    def test_umount_fails(self):
        self.gpt()
        self.store()
        self.umount_ok = False
        self.boot()
        # The ID was read, so it is still handed over.
        self.assertEqual((self.run_dir / "machine-id").read_text(), ID + "\n")
        errors = [line for line in self.log if line.startswith("<3>")]
        self.assertEqual(len(errors), 1, self.log)
        self.assertIn("the conversion of /config will refuse to format", errors[0])

    def test_write_fails(self):
        self.gpt()
        self.store()
        (self.run_dir / "machine-id").mkdir()
        self.boot()
        self.assertTrue(self.log[-1].startswith("<3>machineid: cannot write"), self.log)
        self.assert_clean()

    def test_log_without_kmsg(self):
        self.gpt()
        self.store()
        call = f". {self.module}\nmachineid_handover {self.root}/dev/nvme0n1p3 {self.run_dir}"
        self.kmsg = self.root / "missing/kmsg"
        self.module.write_text(re.sub(r"^machineid_kmsg=.*$", f"machineid_kmsg={self.kmsg}",
                                      self.module.read_text(), flags=re.M))
        self.execute(call)
        self.assertIn("\nmachineid: wrote the stored machine ID", self.output)
        self.execute('msg() {\n    echo "msg $*"\n}\n' + call)
        self.assertIn("\nmsg machineid: wrote the stored machine ID", self.output)

    def hook(self, module=None):
        """Sources Jetson's hook as meta-tegra's /init does, with rootdev set."""
        mnt = self.root / "mnt/run"
        mnt.mkdir(parents=True, exist_ok=True)
        self.run_dir = mnt
        text = self.replace(HOOK.read_text(),
                            [("machineid_module=/init.d/95-machineid",
                              f"machineid_module={module or self.module}"),
                             (">/dev/kmsg", f">>{self.kmsg}"),
                             ("@WENDYOS_RUN_MOUNT_OPTS@", RUN_MOUNT_OPTS),
                             ("/mnt/run", mnt)])
        path = self.root / "platform-pre-switchroot"
        path.write_text(text)
        self.execute(f"rootdev={self.root}/dev/nvme0n1p3\n. {path}")

    def test_jetson_hook(self):
        self.disk("nvme0n1", {1: "APP", 2: "config", 3: "APP_b"})
        self.store()
        self.hook()
        self.assertEqual(self.called[0],
                         f"mount -t tmpfs -o {RUN_MOUNT_OPTS} tmpfs {self.run_dir}")
        self.assert_handed_over("nvme0n1p2")

    def test_jetson_hook_without_run(self):
        self.gpt()
        self.store()
        self.fstype = "no-tmpfs"
        self.hook()
        self.assertEqual(len(self.called), 1, self.called)
        self.assertEqual(len(self.log), 1, self.log)
        self.assertIn("<3>machineid: cannot mount", self.log[0])

    def test_jetson_hook_without_the_module(self):
        self.gpt()
        self.hook(module=self.root / "missing")
        self.assertEqual(len(self.called), 1, self.called)
        self.assertIn("is missing", self.log[0])


class ScriptTests:
    """machine-id.sh under the shell of the subclass. mountpoint and sync are stand-ins and /sys is
    made up. sync checks what it is called on and when, and nothing here shows what survives a
    power cut. With read_fails set, cat is a stand-in too: it fails for the stored file and prints
    nothing, as after an I/O error on the first read."""

    def setUp(self):
        super().setUp()
        self.running = self.root / "etc-machine-id"
        self.running.write_text(ID + "\n")
        self.stored = self.config / "machine-id"
        self.script = self.root / "machine-id.sh"
        self.script.write_text(self.replace((self.image / SCRIPT).read_text(),
                                            [("config_dir=/config\n", f"config_dir={self.config}\n"),
                                             ("=/etc/machine-id\n", f"={self.running}\n"),
                                             ("=/sys/dev/block\n", f"={self.root}/sys/dev/block\n")]))
        self.mounted = True
        self.sync_fails = None
        self.read_fails = False
        (self.root / "sys/dev/block").mkdir(parents=True)
        self.device("259:2", "nvme0n1/nvme0n1p2")
        self.device("259:3", "nvme0n1/nvme0n1p3")
        self.config_dev = "259:2"
        self.root_dev = "259:3"

    def device(self, number, path, partition=True):
        folder = self.root / "sys/devices" / path
        folder.mkdir(parents=True, exist_ok=True)
        if partition:
            (folder / "partition").write_text("1\n")
        (self.root / "sys/dev/block" / number).symlink_to(folder)

    def execute(self):
        driver = self.root / "driver"
        tmp = f"{self.stored}.tmp"
        # cat is a function, because root can read a file of any mode.
        driver.write_text(f"""
cat() {{
    [ {int(self.read_fails)} = 1 ] && [ "$*" = "{self.stored}" ] && return 1
    command cat "$@"
}}
mountpoint() {{
    case "$*" in
        "-q {self.config}") [ {int(self.mounted)} = 1 ] ;;
        "-d /") echo "{self.root_dev}" ;;
        "-d {self.config}") echo "{self.config_dev}" ;;
        *) return 1 ;;
    esac
}}
sync() {{
    case "$*" in
        "{self.sync_fails}") return 1 ;;
        "{tmp}") [ -f "{tmp}" ] ;;
        "{self.stored} {self.config}") [ -f "{self.stored}" ] && [ ! -e "{tmp}" ] ;;
        *) return 1 ;;
    esac
}}
. {self.script}
""")
        result = subprocess.run([*self.SHELL, str(driver)], capture_output=True, text=True,
                                timeout=60, check=False)
        self.output = result.stdout
        return result.returncode

    def files(self):
        return sorted(path.name for path in self.config.iterdir())

    def test_config_not_mounted(self):
        self.mounted = False
        self.assertEqual(self.execute(), 0)
        self.assertIn("is not mounted", self.output)
        self.assertEqual(self.files(), [])

    def assert_refused(self, why):
        # A file of the same name on another device's card stays too.
        other = self.config / "machine-id.tmp"
        other.write_text(OTHER)
        self.assertEqual(self.execute(), 1)
        errors = [line for line in self.output.splitlines() if "ERROR" in line]
        self.assertEqual(len(errors), 1, self.output)
        self.assertIn(why, errors[0])
        self.assertEqual(self.files(), ["machine-id.tmp"])
        self.assertEqual(other.read_text(), OTHER)

    def test_config_on_another_disk(self):
        self.device("8:2", "sda/sda2")
        self.config_dev = "8:2"
        self.assert_refused(f"{self.config} is on the disk sda and / is on nvme0n1")

    def test_root_not_a_partition(self):
        # Two devices with one parent folder, which is not a disk.
        self.device("254:0", "virtual/block/dm-0", partition=False)
        self.device("254:1", "virtual/block/dm-1", partition=False)
        self.root_dev = "254:0"
        self.config_dev = "254:1"
        self.assert_refused("/ is on dm-0 (254:0), which is not a disk partition")

    def test_config_not_a_partition(self):
        self.device("259:0", "nvme0n1", partition=False)
        self.config_dev = "259:0"
        self.assert_refused(f"{self.config} is on nvme0n1 (259:0), which is not a disk partition")

    def test_device_number_without_a_link(self):
        self.config_dev = "0:99"
        self.assert_refused(f"sys/dev/block/0:99, the device of {self.config}")
        self.root_dev = "0:98"
        self.assert_refused("sys/dev/block/0:98, the device of /:")

    def test_device_number_not_valid(self):
        for number in ("", "259", "259:", ":2", "259:2:1", "../block/259:2", "259:2\n259:2"):
            with self.subTest(number=number):
                self.config_dev = number
                self.assert_refused(f"cannot read the device number of {self.config}")

    def test_no_stored_file(self):
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.stored.read_text(), ID + "\n")
        self.assertEqual(self.files(), ["machine-id"])
        self.assertIn("stored the running machine ID", self.output)

    def test_stored_equal(self):
        self.stored.write_text(ID + "\n")
        before = self.stored.stat()
        self.assertEqual(self.execute(), 0)
        self.assertIn("already stored", self.output)
        after = self.stored.stat()
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))

    def test_stored_different_is_kept(self):
        self.stored.write_text(OTHER + "\n")
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.stored.read_text(), OTHER + "\n")
        self.assertEqual(self.files(), ["machine-id"])
        warning = [line for line in self.output.splitlines() if "WARNING" in line]
        self.assertEqual(len(warning), 1, self.output)
        self.assertIn(ID, warning[0])
        self.assertIn(OTHER, warning[0])

    def test_stored_not_valid_is_replaced(self):
        for name, text in NOT_VALID.items():
            with self.subTest(name=name):
                self.stored.write_text(text + "\n")
                self.assertEqual(self.execute(), 0)
                self.assertEqual(self.stored.read_text(), ID + "\n")
                self.assertIn("holds no valid machine ID", self.output)

    def test_stored_not_readable_is_kept(self):
        self.stored.write_text(OTHER + "\n")
        self.read_fails = True
        self.assertEqual(self.execute(), 1)
        errors = [line for line in self.output.splitlines() if "ERROR" in line]
        self.assertEqual(len(errors), 1, self.output)
        self.assertIn(f"cannot read {self.stored}: it is left as it is", errors[0])
        self.assertEqual(self.stored.read_text(), OTHER + "\n")
        self.assertEqual(self.files(), ["machine-id"])

    def test_running_not_valid(self):
        for name, text in {**NOT_VALID, "missing": None}.items():
            with self.subTest(name=name):
                self.running.unlink(missing_ok=True)
                if text is not None:
                    self.running.write_text(text + "\n")
                self.assertEqual(self.execute(), 1)
                self.assertIn("ERROR", self.output)
                self.assertEqual(self.files(), [])

    def test_write_fails(self):
        # A folder in the place of the temporary file also stops root.
        (self.config / "machine-id.tmp").mkdir()
        self.assertEqual(self.execute(), 1)
        self.assertIn("ERROR: cannot write", self.output)
        self.assertFalse(self.stored.exists())

    def test_sync_fails(self):
        self.sync_fails = f"{self.stored}.tmp"
        self.assertEqual(self.execute(), 1)
        self.assertIn("ERROR: sync failed after writing", self.output)
        self.assertEqual(self.files(), [])

    def test_sync_after_the_rename_fails(self):
        self.sync_fails = f"{self.stored} {self.config}"
        self.assertEqual(self.execute(), 1)
        self.assertIn("ERROR: sync failed after the rename", self.output)
        self.assertEqual(self.files(), ["machine-id"])
        self.assertEqual(self.stored.read_text(), ID + "\n")

    def test_rename_fails(self):
        self.stored.mkdir()
        self.assertEqual(self.execute(), 1)
        self.assertIn("ERROR: cannot rename", self.output)
        self.assertEqual(self.files(), ["machine-id"])
        self.assertEqual(list(self.stored.iterdir()), [])


class BashScriptTests(ScriptTests, Case):
    SHELL = ("bash", "--posix")


class BusyboxScriptTests(ScriptTests, Case):
    SHELL = (BUSYBOX, "sh")


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.image = Path(tmp.name) / "image"

    def test_files(self):
        self.assertEqual(install(self.image).returncode, 0)
        installed = {str(path.relative_to(self.image)): path.stat().st_mode & 0o777
                     for path in self.image.rglob("*") if path.is_file()}
        self.assertEqual(installed, {MODULE: 0o755, SCRIPT: 0o755, UNIT: 0o644})
        exec_start = re.search(r"^ExecStart=(.*)$", (self.image / UNIT).read_text(), re.M).group(1)
        self.assertEqual(exec_start, f"/{SCRIPT}")
        # After the root module of the framework and before the one that starts systemd.
        self.assertLess("90-rootfs", Path(MODULE).name)
        self.assertLess(Path(MODULE).name, "99-finish")

    def test_one_name_reaches_both_scripts(self):
        self.assertEqual(install(self.image, filename="some-name").returncode, 0)
        self.assertIn("\nmachineid_file=some-name\n", (self.image / MODULE).read_text())
        self.assertIn("\nstored_file=$config_dir/some-name\n", (self.image / SCRIPT).read_text())

    def test_unsubstituted_token_fails_the_build(self):
        result = install(self.image, module="x=@@UNKNOWN@@\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("@@ token", result.stderr)


@unittest.skipIf(not SHELLCHECK and not os.environ.get("CI"), "needs shellcheck")
class ShellcheckTests(unittest.TestCase):
    def test_shellcheck(self):
        self.assertTrue(SHELLCHECK, "needs shellcheck")
        for path in (FILES / "machineid", FILES / "machine-id.sh", HOOK):
            with self.subTest(path=path.name):
                result = subprocess.run([SHELLCHECK, "-s", "sh", str(path)], capture_output=True,
                                        text=True, check=False)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
