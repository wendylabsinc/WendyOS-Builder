#!/usr/bin/env python3
"""Check that /tmp, /var/tmp and /dev/shm are mounted nodev,nosuid,noexec."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE_FILES = ROOT / 'recipes-core/base-files'
DROP_IN = ROOT / 'recipes-core/systemd-conf/files/tmp-mount-noexec.conf'
WANTED = {'nodev', 'nosuid', 'noexec'}
# The OE-core line, which the Jetson images use.
STOCK = 'tmpfs                /var/volatile        tmpfs      defaults              0  0\n'


def entries(fstab):
    return [line.split() for line in fstab.splitlines() if line.strip() and line[0] != '#']


class TmpNoexecTest(unittest.TestCase):
    def harden(self, fstab):
        recipe = (BASE_FILES / 'base-files_%.bbappend').read_text()
        # The board files install the fstab, so the last append must follow them.
        last = recipe[recipe.rindex('\nrequire '):]
        body = re.search(r'(?ms)^do_install:append\(\) \{\n(.*?)^\}', last)[1]
        with tempfile.TemporaryDirectory() as root:
            target = Path(root, 'etc/fstab')
            target.parent.mkdir()
            target.write_text(fstab)
            script = body.replace('${D}', root).replace('${sysconfdir}', '/etc')
            subprocess.run(['sh', '-eu'], input=script, text=True, check=True)
            return target.read_text()

    def test_every_fstab(self):
        fstabs = {path.name: path.read_text() for path in (BASE_FILES / 'files').glob('*fstab')}
        self.assertGreaterEqual(len(fstabs), 7)
        fstabs['oe-core'] = STOCK
        ours = ('/var/volatile', '/dev/shm')
        for name, text in fstabs.items():
            with self.subTest(fstab=name):
                hardened = self.harden(text)
                for mount in ours:
                    found = [entry for entry in entries(hardened) if entry[1] == mount]
                    self.assertEqual([entry[2] for entry in found], ['tmpfs'], mount)
                    self.assertLessEqual(WANTED, set(found[0][3].split(',')))
                # Every other line stays as it was, comments included.
                self.assertEqual([line for line in hardened.splitlines() if line.split()[1:2] not in ([m] for m in ours) or line[0] == '#'],
                                 [line for line in text.splitlines() if line.split()[1:2] != ['/var/volatile'] or line[0] == '#'])

    def test_tmp_drop_in(self):
        options = re.findall(r'(?m)^Options=(.*)$', DROP_IN.read_text())
        self.assertEqual(len(options), 1)
        # Options= replaces the whole line, so the upstream limits must be here too.
        self.assertLessEqual(WANTED | {'mode=1777', 'size=50%%', 'nr_inodes=1m'}, set(options[0].split(',')))

    def test_raspberry_pi_keeps_tmp_in_ram(self):
        # Without volatile-tmp in this list, OE-core removes tmp.mount from the image.
        files = [*(ROOT / 'classes').glob('*.bbclass'), *(ROOT / 'conf').rglob('*.inc'), *(ROOT / 'conf').rglob('*.conf')]
        lines = [line for path in files for line in path.read_text().splitlines() if line.lstrip().startswith('FILESYSTEM_PERMS_TABLES')]
        self.assertEqual([line for line in lines if ':remove' not in line or 'volatile-tmp' in line], [])


if __name__ == '__main__':
    unittest.main()
