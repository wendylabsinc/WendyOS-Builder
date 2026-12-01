#!/usr/bin/env python3
"""Check that no board config turns the SSH server on by default.

WENDYOS_SSHD is off for the fleet (conf/template/include/local/common.inc) and
a build opts in through auto.conf or local.conf. A default set for one board
ships sshd in that board's release image, and one scoped to the board's
override (WENDYOS_SSHD:<board>) also beats WENDYOS_SSHD = "0" in local.conf.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSIGNMENT = re.compile(r'^[ \t]*(WENDYOS_SSHD(?::[\w:-]+)?)[ \t]*[?:+.]*=[+.]?[ \t]*(.*)$', re.M)
# The one exception: a VM is a local developer target, and scripts/run-vm.sh
# forwards a host port to its sshd. Drop it here if that default is turned off.
VM_DEFAULT = ('conf/distro/include/vm-image.inc', 'WENDYOS_SSHD:vm-wendyos')


def sshd_on_defaults():
    """Each (file, variable) under conf/ that sets WENDYOS_SSHD to anything but "0"."""
    found = []
    for path in sorted(p for p in (ROOT / 'conf').rglob('*') if p.is_file()):
        for name, value in ASSIGNMENT.findall(path.read_text()):
            if value.strip().strip('"\'') != '0':
                found.append((path.relative_to(ROOT).as_posix(), name))
    return found


class SshdDefaultTest(unittest.TestCase):
    def test_only_the_vm_turns_sshd_on_by_default(self):
        self.assertEqual(sshd_on_defaults(), [VM_DEFAULT])


if __name__ == '__main__':
    unittest.main()
