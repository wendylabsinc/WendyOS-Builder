#!/usr/bin/env python3
"""Execute the recipe installer for network-manager and journal combinations."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / 'recipes-core/systemd-conf/systemd-conf_%.bbappend'
FILES = RECIPE.parent / 'files'


class NetworkOwnershipTest(unittest.TestCase):
    def test_install_and_fetch_policy(self):
        recipe = RECIPE.read_text()
        body = re.search(r'^do_install:append\(\) \{\n(.*?)^\}', recipe, re.M | re.S)[1]
        for manager in ('networkmanager', 'systemd-networkd', ''):
            for journal in ('0', '1'):
                with self.subTest(manager=manager, journal=journal), tempfile.TemporaryDirectory() as tmp:
                    values = {
                        'D': tmp, 'UNPACKDIR': str(FILES),
                        'systemd_unitdir': '/usr/lib/systemd',
                        'systemd_system_unitdir': '/usr/lib/systemd/system',
                        'WENDYOS_NET_MANAGER': manager,
                        'WENDYOS_PERSIST_JOURNAL_LOGS': journal,
                        'WENDYOS_JOURNAL_MAX_MB': '128', 'libexecdir': '/usr/libexec',
                    }
                    script = re.sub(r'\$\{([A-Za-z_][A-Za-z0-9_]*)\}', lambda m: values[m[1]], body)
                    subprocess.run(['sh', '-eu'], input=script, text=True, check=True)
                    installed = {str(p.relative_to(tmp)): p for p in Path(tmp).rglob('*') if p.is_file()}
                    expected = {
                        'usr/lib/systemd/networkd.conf.d/50-wendyos-agent-policy.conf': 'wendyos-agent-policy.conf',
                        'usr/lib/systemd/system.conf.d/10-wendyos-ctrl-alt-del.conf': 'ctrl-alt-del.conf',
                        'usr/lib/systemd/coredump.conf.d/10-wendyos-no-core-dumps.conf': 'no-core-dumps.conf',
                        'usr/lib/systemd/system/tmp.mount.d/10-wendyos-noexec.conf': 'tmp-mount-noexec.conf',
                    }
                    if manager == 'networkmanager':
                        expected.update({
                            'usr/lib/systemd/system/systemd-networkd-wait-online.service.d/10-wendyos-skip.conf': 'networkd-wait-online-skip.conf',
                            'usr/lib/systemd/system/NetworkManager-wait-online.service.d/10-wendyos-any.conf': 'networkmanager-wait-online-any.conf',
                        })
                        for name in ('80-wired.network', '80-wifi-adhoc.network'):
                            expected[f'usr/lib/systemd/network/{name}.d/50-wendyos-networkmanager.conf'] = 'networkd-networkmanager-unmanaged.conf'
                    elif manager == 'systemd-networkd':
                        expected['usr/lib/systemd/system/systemd-networkd-wait-online.service.d/10-wendyos-any.conf'] = 'networkd-wait-online-any.conf'
                    if journal == '1':
                        expected.update({
                            'usr/lib/systemd/journald.conf.d/10-wendyos-persistent.conf': 'journald-persistent.conf',
                            'usr/lib/systemd/system/var-log.mount': 'var-log.mount',
                            'usr/lib/systemd/system/systemd-journal-flush.service.d/10-wendyos-clock.conf': 'journal-flush-after-clock.conf',
                            'usr/lib/systemd/system/wendyos-journal-cleanup.service': 'wendyos-journal-cleanup.service',
                            'usr/lib/systemd/system/wendyos-journal-cleanup.timer': 'wendyos-journal-cleanup.timer',
                            'usr/libexec/wendyos-journal-cleanup': 'wendyos-journal-cleanup.sh',
                        })
                    self.assertEqual(installed.keys(), expected.keys())
                    for target, source in expected.items():
                        self.assertEqual(installed[target].read_text(), (FILES / source).read_text().replace('@JOURNAL_MAX_MB@', '128'))
                        self.assertEqual(installed[target].stat().st_mode & 0o777, 0o755 if source.endswith('.sh') else 0o644)
                    # The build stops at a file that no package lists. The first four are from OE-core.
                    packaged = [f'usr/lib/systemd/{name}.d' for name in ('journald.conf', 'logind.conf', 'system.conf')]
                    packaged += ['usr/lib/systemd/network']
                    listed = re.search(r'^FILES:\$\{PN\} \+= "(.*?)"', recipe, re.M | re.S)[1].replace('\\', '').split()
                    packaged += [re.sub(r'\$\{(\w+)\}', lambda m: values[m[1]], name).strip('/') for name in listed]
                    if journal == '1':
                        units = re.search(r"^SYSTEMD_SERVICE:.*?'([^']*)'", recipe, re.M)[1].split()
                        self.assertEqual(units, ['var-log.mount', 'wendyos-journal-cleanup.timer'])
                        packaged += ['usr/lib/systemd/system/' + unit for unit in units]
                    for target in installed:
                        self.assertTrue(any(target == name or target.startswith(name + '/') for name in packaged), target)
                    # Evaluate only the recipe's conditional source selections,
                    # to catch an installed drop-in missing from fetched inputs.
                    class Data:
                        def getVar(self, key):
                            return values.get(key)
                    expanded = re.sub(r'\$\{@([^}]+)\}', lambda m: str(eval(m[1], {'d': Data()}))
                                      if 'WENDYOS_NET_MANAGER' in m[1] or 'WENDYOS_PERSIST_JOURNAL_LOGS' in m[1]
                                      else '', recipe)
                    fetched = set(re.findall(r'file://([^\s\"]+)', expanded))
                    self.assertTrue(set(expected.values()).issubset(fetched))
                    self.assertNotIn('wendyos-network-online.preset', fetched)


if __name__ == '__main__':
    unittest.main()
