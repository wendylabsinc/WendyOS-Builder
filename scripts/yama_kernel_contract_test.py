#!/usr/bin/env python3
"""Check that kernels build Yama in and start it."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INC = ROOT / 'recipes-kernel/linux/yama.inc'
# Jetson kernels already run Yama; the UNO Q uses the Qualcomm bbappend.
BBAPPENDS = [
    'meta-qcom-extensions/recipes-kernel/linux/linux-qcom-next_%.bbappend',
    'meta-rockchip-extensions/recipes-kernel/linux/linux-yocto_%.bbappend',
    'meta-rpi-extensions/recipes-kernel/linux/linux-raspberrypi_%.bbappend',
    'meta-vm-extensions/recipes-kernel/linux/linux-yocto_%.bbappend',
    'meta-x86-extensions/recipes-kernel/linux/linux-yocto_%.bbappend',
]
YAMA = 'CONFIG_SECURITY_YAMA=y\n'


def gate(config):
    """Run the recipe's own check on a resolved kernel config."""
    body = re.search(r'^wendyos_check_yama\(\) \{\n(.*?)^\}', INC.read_text(), re.M | re.S)[1]
    with tempfile.TemporaryDirectory() as tmp:
        if config is not None:
            Path(tmp, '.config').write_text(config)
        script = 'bbfatal() { echo "$*" >&2; exit 1; }\nset -e\nB=$1 MACHINE=test\n' + body
        return subprocess.run(['sh', '-c', script, 'sh', tmp], capture_output=True, text=True)


class YamaKernelContractTest(unittest.TestCase):
    def test_accepts_a_kernel_that_starts_yama(self):
        for lsm in ('yama', 'landlock,lockdown,yama,loadpin,bpf', 'landlock,yama', 'yama,bpf'):
            result = gate(YAMA + 'CONFIG_LSM="%s"\n' % lsm)
            self.assertEqual(result.returncode, 0, lsm + ': ' + result.stderr)

    def test_rejects_a_kernel_without_yama(self):
        lsm = 'CONFIG_LSM="yama"\n'
        for config in (None, lsm, '# CONFIG_SECURITY_YAMA is not set\n' + lsm):
            self.assertNotEqual(gate(config).returncode, 0, config)

    def test_rejects_yama_that_never_starts(self):
        for lsm in ('CONFIG_LSM=""\n', 'CONFIG_LSM="landlock,bpf"\n', 'CONFIG_LSM="notyama"\n', ''):
            result = gate(YAMA + lsm)
            self.assertNotEqual(result.returncode, 0, lsm)
            self.assertIn('CONFIG_LSM', result.stderr)

    def test_every_kernel_without_yama_requires_it(self):
        for name in BBAPPENDS:
            self.assertRegex((ROOT / name).read_text(), r'(?m)^require recipes-kernel/linux/yama\.inc$', name)

    def test_the_pi_starts_yama(self):
        layer = ROOT / 'meta-rpi-extensions/recipes-kernel/linux'
        self.assertIn('SRC_URI:append:rpi = " file://lsm.cfg"',
                      (layer / 'linux-raspberrypi_%.bbappend').read_text())
        self.assertIn('CONFIG_LSM="yama"\n', (layer / 'linux-raspberrypi/lsm.cfg').read_text())


if __name__ == '__main__':
    unittest.main()
