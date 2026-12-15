#!/usr/bin/env python3
"""Check that no shipped bootloader stops at a prompt someone at the console can use.

GRUB (x86, Dragonwing): the entry editor and the command line are locked, and
every entry still boots with no login. U-Boot (every Pi): no autoboot countdown.
The VM configs are left open on purpose; a VM console is the developer's own.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
GRUB_CONFIGS = ('meta-x86-extensions/files/wic/grubAB.cfg',
                'meta-qcom-extensions/files/grub/grubAB-qcom.cfg')
UBOOT = ROOT / 'meta-rpi-extensions/recipes-bsp/u-boot'


def code(path):
    """The file's lines with comments and blank lines dropped."""
    return [line.strip() for line in (ROOT / path).read_text().splitlines()
            if line.strip() and not line.strip().startswith('#')]


class BootloaderPromptLockTest(unittest.TestCase):
    def test_grub_locks_the_editor_and_the_command_line(self):
        for path in GRUB_CONFIGS:
            with self.subTest(config=path):
                lines = code(path)
                self.assertIn('set superusers=""', lines)
                self.assertIn('export superusers', lines)
                # grubenv is writable from the running system; it must not get the last word.
                self.assertLess(lines.index('load_env'), lines.index('set superusers=""'))
                self.assertFalse([line for line in lines if line.startswith(('password', 'unset superusers'))])

    def test_every_grub_entry_boots_without_a_login(self):
        # A restricted entry on a locked GRUB waits for a username forever: a headless brick.
        for path in GRUB_CONFIGS:
            with self.subTest(config=path):
                entries = [line for line in code(path) if line.startswith('menuentry ')]
                self.assertEqual(len(entries), 3)
                for entry in entries:
                    self.assertRegex(entry, r'^menuentry "[^"]*" --unrestricted \{$')

    def test_every_pi_boots_without_the_uboot_countdown(self):
        self.assertIn('CONFIG_BOOTDELAY=-2', code(UBOOT / 'files/bootdelay.cfg'))
        append = (UBOOT / 'u-boot_%.bbappend').read_text()
        self.assertRegex(append, re.compile(r'^SRC_URI:append:rpi = "[^"]*file://bootdelay\.cfg', re.M))


if __name__ == '__main__':
    unittest.main()
