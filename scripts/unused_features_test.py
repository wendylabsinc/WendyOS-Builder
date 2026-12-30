#!/usr/bin/env python3
"""Check that Ctrl-Alt-Del, core dumps and unused protocols are off in every image."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SYSTEMD = ROOT / 'recipes-core/systemd/systemd_%.bbappend'
CONF = ROOT / 'recipes-core/systemd-conf'
BASE = ROOT / 'recipes-core/base-files'
MODPROBE = 'modprobe.d/wendyos-unused-protocols.conf'
BLOCKED = {'sctp', 'tipc', 'atm', 'ax25', 'netrom', 'rose', 'appletalk', 'firewire-core', 'cramfs'}


def settings(path):
    lines = [line.strip() for line in path.read_text().splitlines()]
    return [line for line in lines if line and line[0] not in '#;']


def install(recipe, root, files):
    """Run the recipe's do_install:append in a temporary folder."""
    text = recipe.read_text()
    assert not re.search(r'(?m)^do_install:append:\S*\(\)', text), 'a board could install something else'
    body = re.search(r'(?ms)^do_install:append\(\) \{\n(.*?)^\}', text)[1]
    values = {'D': root, 'UNPACKDIR': str(files), 'sysconfdir': '/etc', 'systemd_unitdir': '/usr/lib/systemd',
              'systemd_system_unitdir': '/usr/lib/systemd/system'}
    script = re.sub(r'\$\{(\w+)\}', lambda m: values[m[1]], body)
    subprocess.run(['sh', '-eu'], input=script, text=True, check=True)


class UnusedFeaturesTest(unittest.TestCase):
    def test_ctrl_alt_del_is_masked(self):
        with tempfile.TemporaryDirectory() as root:
            units, presets = Path(root, 'usr/lib/systemd/system'), Path(root, 'usr/lib/systemd/system-preset')
            units.mkdir(parents=True)
            presets.mkdir()
            (units / 'ctrl-alt-del.target').symlink_to('reboot.target')
            install(SYSTEMD, root, SYSTEMD.parent / 'files')
            self.assertEqual(os.readlink(units / 'ctrl-alt-del.target'), '/dev/null')
            # Without this preset, the image build links the alias in /etc over the mask.
            self.assertEqual([(p.name[:3], p.read_text()) for p in presets.iterdir()], [('10-', 'disable reboot.target\n')])
        self.assertEqual(settings(CONF / 'files/ctrl-alt-del.conf'), ['[Manager]', 'CtrlAltDelBurstAction=none'])

    def test_core_dumps_are_not_stored(self):
        self.assertEqual(settings(CONF / 'files/no-core-dumps.conf'),
                         ['[Coredump]', 'Storage=none', 'ProcessSizeMax=0'])
        packaged = re.search(r'FILES:\$\{PN\} \+= "(.*?)"', (CONF / 'systemd-conf_%.bbappend').read_text(), re.S)[1]
        self.assertIn('${systemd_unitdir}/coredump.conf.d', packaged)

    def test_unused_protocols_are_blocked(self):
        # The exact set also keeps CAN, Bluetooth and USB storage out of the list.
        lines = settings(BASE / 'files' / MODPROBE)
        expected = [line for name in BLOCKED for line in (f'install {name} /bin/false', f'blacklist {name}')]
        self.assertCountEqual(lines, expected)
        recipe = BASE / 'base-files_%.bbappend'
        self.assertIn('file://' + MODPROBE, recipe.read_text())
        with tempfile.TemporaryDirectory() as root:
            install(recipe, root, BASE / 'files')
            self.assertEqual(settings(Path(root, 'etc', MODPROBE)), lines)

    def test_arm64_vm_kernel_has_no_cramfs(self):
        # Built in, modprobe.d would not block it.
        kernel = ROOT / 'meta-vm-extensions/recipes-kernel/linux'
        options = [line for line in (kernel / 'files/cramfs-off.cfg').read_text().splitlines() if 'CONFIG_' in line]
        self.assertEqual(options, ['# CONFIG_CRAMFS is not set'])
        self.assertRegex((kernel / 'linux-yocto_%.bbappend').read_text(),
                         r'(?m)^SRC_URI:append:vm-arm64-wendyos = " file://cramfs-off\.cfg"$')


if __name__ == '__main__':
    unittest.main()
