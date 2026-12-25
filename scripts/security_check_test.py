#!/usr/bin/env python3
"""Run security-check.sh on a fake device made from the settings the images ship."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'recipes-core'
MASK = 'systemctl show -p LoadState --value ctrl-alt-del.target'
BURST = 'systemctl show -p CtrlAltDelBurstAction --value'
FIREWALL = 'ip6tables -w 5 -S FORWARD'
MOUNT = 'findmnt -T %s -no OPTIONS'
LOGS = 'findmnt -M /var/log -no FSTYPE'
JOURNAL = f'var/log/journal/{"a" * 32}/system.journal'
DUMPS = 'usr/lib/systemd/coredump.conf.d/10-wendyos-no-core-dumps.conf'
DROP_RULE = '-A FORWARD -m comment --comment wendy-scoped-ipv6-forwarding -j DROP'
# The right values that the kernel or systemd sets, not our files.
KERNEL = {
    'net/ipv4/tcp_syncookies': '1', 'net/ipv6/conf/all/forwarding': '1',
    'net/ipv4/icmp_echo_ignore_broadcasts': '1', 'net/ipv4/icmp_ignore_bogus_error_responses': '1',
    **{f'net/{ip}/conf/{name}/accept_source_route': '0' for ip in ('ipv4', 'ipv6') for name in ('all', 'default', 'eth0')},
}


def shipped(path, pattern):
    return re.search(pattern, (FILES / path).read_text(), re.M)[1]


def shipped_sysctls():
    values = {'kernel/panic': shipped('../meta-tegra-extensions/recipes-core/wendyos-update/files/10-restart-after-crash.conf', r'echo (\d+) > /proc/sys/kernel/panic')}
    for line in (FILES / 'base-files/files/sysctl.d/99-wendyos-hardening.conf').read_text().splitlines():
        if '=' in line and line[0] != '#':
            key, value = (part.strip() for part in line.lstrip('-').split('='))
            for name in ('all', 'default', 'eth0') if '*' in key else ('',):
                values[key.replace('.', '/').replace('*', name)] = value
    return values


class SecurityCheckTest(unittest.TestCase):
    def setUp(self):
        self.files = {
            **{'proc/sys/' + key: value for key, value in {**KERNEL, **shipped_sysctls()}.items()},
            'proc/modules': 'can_raw 1 0 - Live 0x0', 'proc/filesystems': 'nodev\ttmpfs\n\text4',
            'etc/systemd/coredump.conf': '[Coredump]\n#Storage=external',
            'etc/machine-id': 'a' * 32, JOURNAL: '',
            DUMPS: (FILES / 'systemd-conf/files/no-core-dumps.conf').read_text(),
        }
        # Every command the script may run, with its exact arguments.
        self.answers = {
            MASK: 'masked' if shipped('systemd/systemd_%.bbappend', r'^    ln -sf /dev/null \S+/(ctrl-alt-del)\.target$') else '',
            BURST: shipped('systemd-conf/files/ctrl-alt-del.conf', r'^CtrlAltDelBurstAction=(\w+)'),
            'modprobe -c': (FILES / 'base-files/files/modprobe.d/wendyos-unused-protocols.conf').read_text(),
            FIREWALL: '-P FORWARD ACCEPT\n' + DROP_RULE,
            MOUNT % '/tmp': shipped('systemd-conf/files/tmp-mount-noexec.conf', r'^Options=(.*)$'),
            MOUNT % '/var/tmp': shipped('base-files/base-files_%.bbappend', r'"tmpfs  /var/volatile  tmpfs  (\S+)'),
            MOUNT % '/dev/shm': shipped('base-files/base-files_%.bbappend', r'"tmpfs  /dev/shm  tmpfs  (\S+)'),
            LOGS: 'ext4',
        }

    def run_check(self, vanished=None):
        """Return the failed lines."""
        with tempfile.TemporaryDirectory() as tmp:
            root, tools = Path(tmp, 'root'), Path(tmp, 'bin')
            tools.mkdir()
            for name, text in self.files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text + '\n')
            if vanished:
                (root / vanished).parent.mkdir(parents=True)
                (root / vanished).symlink_to('nowhere')
            fakes = {}
            for number, (command, answer) in enumerate(self.answers.items()):
                tool, arguments = command.split(' ', 1)
                (tools / f'answer{number}').write_text(answer + '\n')
                fakes[tool] = fakes.get(tool, '#!/bin/sh\n') + f'[ "$*" = "{arguments}" ] && exec cat "{tools}/answer{number}"\n'
            for tool, script in fakes.items():
                (tools / tool).write_text(script + f'echo "unexpected: {tool} $*" >&2; exit 1\n')
                (tools / tool).chmod(0o755)
            result = subprocess.run(['sh', ROOT / 'scripts/security-check.sh'], text=True, capture_output=True,
                                    env={'PATH': f'{tools}:{os.environ["PATH"]}', 'CHECK_ROOT': str(root)})
            self.assertEqual(result.stderr, '')
            failed = [line for line in result.stdout.splitlines() if line.startswith('FAIL')]
            self.assertEqual(result.returncode, 1 if failed else 0, result.stdout)
            return failed

    def assert_one_failure(self, changes, name, value):
        """Change one file or command answer, or remove it, and expect one failed line."""
        with self.subTest(name=name, value=value):
            before = dict(changes)
            changes[name] = value
            if value is None:
                del changes[name]
            self.assertEqual(len(self.run_check()), 1)
            changes.clear()
            changes.update(before)

    def test_shipped_settings_pass(self):
        self.assertEqual(self.run_check(), [])

    def test_wrong_or_missing_sysctl_fails(self):
        for name in [name for name in self.files if name.startswith('proc/sys/') and not name.endswith('/forwarding')]:
            self.assert_one_failure(self.files, name, '7')
            if '/conf/' not in name or '/all/' in name:
                self.assert_one_failure(self.files, name, None)

    def test_wrong_command_answer_fails(self):
        self.assert_one_failure(self.answers, MASK, 'loaded')
        self.assert_one_failure(self.answers, BURST, 'reboot-force')
        self.assert_one_failure(self.answers, FIREWALL, DROP_RULE + '\n-A FORWARD -j ACCEPT')
        for folder in ('/tmp', '/var/tmp', '/dev/shm'):
            for option in ('nodev', 'nosuid', 'noexec'):
                self.assert_one_failure(self.answers, MOUNT % folder, ','.join({'nodev', 'nosuid', 'noexec'} - {option}))
        for filesystem in ('tmpfs', 'ext4\ntmpfs', ''):  # '' is a plain folder, when /data is missing
            self.assert_one_failure(self.answers, LOGS, filesystem)
        self.assert_one_failure(self.files, JOURNAL, None)
        self.assert_one_failure(self.files, JOURNAL.replace('var/', 'run/'), '')  # still in RAM
        blocked = self.answers['modprobe -c']
        for line in blocked.splitlines():
            if line[0] != '#':
                self.assert_one_failure(self.answers, 'modprobe -c', blocked.replace(line + '\n', ''))

    def test_loaded_or_built_in_module_fails(self):
        self.assert_one_failure(self.files, 'proc/modules', 'sctp 1 0 - Live 0x0')
        self.assert_one_failure(self.files, 'proc/filesystems', '\tcramfs')

    def test_coredump_files_apply_in_the_order_of_systemd(self):
        self.files['etc/systemd/coredump.conf'] = '[Coredump]\nStorage=external'
        self.assertEqual(self.run_check(), [])
        self.assert_one_failure(self.files, 'etc/systemd/coredump.conf.d/60-debug.conf', '[Coredump]\nStorage=external')
        self.assert_one_failure(self.files, DUMPS.replace('usr/lib', 'etc'), '[Coredump]\nProcessSizeMax=0\nStorage=external')

    def test_two_failures_set_the_exit_code(self):
        self.answers[MASK] = 'loaded'
        self.files['proc/sys/kernel/panic'] = '0'
        self.assertEqual(len(self.run_check()), 2)

    def test_vanished_interface_is_skipped(self):
        self.assertEqual(self.run_check(vanished='proc/sys/net/ipv4/conf/gone/accept_redirects'), [])

    def test_no_firewall_rule_needed_without_forwarding(self):
        self.answers[FIREWALL] = '-P FORWARD ACCEPT'
        self.assertEqual(len(self.run_check()), 1)
        self.files['proc/sys/net/ipv6/conf/all/forwarding'] = '0'
        self.assertEqual(self.run_check(), [])


if __name__ == '__main__':
    unittest.main()
