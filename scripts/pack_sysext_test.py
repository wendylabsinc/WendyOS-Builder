"""Pack a driver add-on with pack-sysext.sh from a bare devkit manifest."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/pack-sysext.sh"
DEVKIT = {
    "machine": "m",
    "device": "raspberry-pi-5",
    "kernel_version": "6.6.0-test",
    "arch": "arm64",
    "os_id": "wendyos",
    "sysext_level": "1",
}


@unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"),
                     "squashfs-tools")
class PackSysextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.devkit = self.tmp / "devkit"
        self.devkit.mkdir()
        (self.devkit / "devkit.json").write_text(json.dumps(DEVKIT))
        self.modules = self.tmp / "out/modules"
        self.modules.mkdir(parents=True)
        (self.modules / "x.ko").write_bytes(b"")
        self.out = self.tmp / "out/wendyos-hello.raw"

    def pack(self, driver):
        return subprocess.run(
            [str(SCRIPT), "--devkit", str(self.devkit), "--driver", str(driver),
             "--modules", str(self.modules), "--out", str(self.out)],
            capture_output=True, text=True)

    def listing(self):
        return subprocess.run(["unsquashfs", "-l", str(self.out)],
                              capture_output=True, text=True).stdout

    def test_packs_with_stub_devkit(self):
        result = self.pack(driver=ROOT / "drivers/wendyos-hello")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usr/lib/extension-release.d/extension-release.wendyos-hello",
                      self.listing())

    def test_hosttools_without_env_sh_is_rejected(self):
        (self.devkit / "hosttools").mkdir()
        result = self.pack(driver=ROOT / "drivers/wendyos-hello")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("devkit not initialised", result.stderr)

    def test_cdi_spec_is_packed(self):
        result = self.pack(driver=ROOT / "drivers/wendyos-hello")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usr/lib/wendyos-driver-payloads/wendyos-hello/cdi/wendy.sh/test.json",
                      self.listing())

    def test_invalid_cdi_fails_pack(self):
        (self.tmp / "driver.json").write_text('{"name": "wendyos-hello", "cdi": {}}')
        result = self.pack(driver=self.tmp)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("driver.json cdi:", result.stderr)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
