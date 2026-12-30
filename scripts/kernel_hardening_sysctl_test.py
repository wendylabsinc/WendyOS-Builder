#!/usr/bin/env python3
"""Check the kernel hardening sysctls every image ships."""
from fnmatch import fnmatch
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE_FILES = ROOT / 'recipes-core/base-files'
NAME = 'sysctl.d/99-wendyos-hardening.conf'
CONF = BASE_FILES / 'files' / NAME
EXPECTED = {
    'kernel.dmesg_restrict': '1',
    'kernel.kptr_restrict': '1',
    'kernel.unprivileged_bpf_disabled': '1',
    'kernel.yama.ptrace_scope': '1',
    'net.core.bpf_jit_harden': '2',
    'net.ipv4.conf.*.accept_redirects': '0',
    'net.ipv4.conf.*.send_redirects': '0',
    'net.ipv4.conf.*.log_martians': '1',
    'net.ipv6.conf.*.accept_redirects': '0',
    'net.ipv6.conf.*.accept_ra': '0',
}


def assignments(text):
    """Keys in dotted form, as sysctl.d(5) also accepts slashes and a leading dash."""
    pairs = []
    for line in text.splitlines():
        line = line.strip()
        if line and line[0] not in '#;' and '=' in line:
            key, value = line.split('=', 1)
            pairs.append((key.strip().lstrip('-').replace('/', '.'), value.strip()))
    return pairs


class KernelHardeningSysctlTest(unittest.TestCase):
    def test_values(self):
        pairs = assignments(CONF.read_text())
        self.assertEqual(dict(pairs), EXPECTED)
        self.assertEqual(len(pairs), len(EXPECTED), 'a key is set twice')

    def test_base_files_installs_it(self):
        recipe = (BASE_FILES / 'base-files_%.bbappend').read_text()
        self.assertIn('file://' + NAME, recipe)
        self.assertRegex(recipe, r'(?m)^\s*install -m 0644 \$\{UNPACKDIR\}/' + re.escape(NAME)
                         + r' \$\{D\}\$\{sysconfdir\}/sysctl\.d/')

    def test_no_other_file_sets_the_same_keys(self):
        others = [path for path in ROOT.glob('**/*.conf')
                  if path != CONF and 'build' not in path.relative_to(ROOT).parts]
        self.assertTrue(others)
        clashes = [(str(path.relative_to(ROOT)), key) for path in others
                   for key, _ in assignments(path.read_text(errors='replace'))
                   # An exact key in any file beats a pattern.
                   if any(fnmatch(key, name) for name in EXPECTED)]
        self.assertEqual(clashes, [])

    def test_no_image_forwards_ipv6_by_itself(self):
        # The agent adds a DROP rule only when it turns forwarding on itself.
        files = [str(path.relative_to(ROOT)) for path in ROOT.glob('**/*.conf')
                 if 'build' not in path.relative_to(ROOT).parts
                 and any(re.fullmatch(r'net\.ipv6\.conf\..+\.forwarding', key)
                         for key, _ in assignments(path.read_text(errors='replace')))]
        self.assertEqual(files, [])


if __name__ == '__main__':
    unittest.main()
