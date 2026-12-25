#!/usr/bin/env python3
"""Check that every board keeps its logs on /data and that old log folders are deleted."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'recipes-core/systemd-conf/files'
THIS = 'f' * 32


class SettingsTest(unittest.TestCase):
    def lines(self, name):
        files = [path for pattern in ('*.conf', '*.inc', '*.bb', '*.bbappend', '*.bbclass')
                 for path in ROOT.rglob(pattern) if 'build' not in path.relative_to(ROOT).parts]
        self.assertGreater(len(files), 100)
        return [line.strip() for path in files for line in path.read_text(errors='replace').splitlines()
                if re.match(rf'\s*{name}\b[\w:-]*\s*[?:+.]*=', line)]

    def test_no_board_keeps_logs_in_ram(self):
        lines = self.lines('WENDYOS_PERSIST_JOURNAL_LOGS')
        self.assertIn('WENDYOS_PERSIST_JOURNAL_LOGS ??= "${@\'0\' if d.getVar(\'WENDYOS_OTA\') == \'none\' else \'1\'}"', lines)
        self.assertEqual([line for line in lines if '??=' not in line and not line.endswith('= "1"')], [])

    def test_limits_are_whole_numbers(self):
        limits = [re.fullmatch(r'WENDYOS_JOURNAL_MAX_MB \?{1,2}= "([1-9]\d*)"', line) for line in self.lines('WENDYOS_JOURNAL_MAX_MB')]
        self.assertNotIn(None, limits)
        self.assertEqual(sorted(int(limit[1]) for limit in limits), [128, 128, 512])

    def test_logs_go_to_the_disk(self):
        journald = (FILES / 'journald-persistent.conf').read_text()
        self.assertIn('\nStorage=persistent\n', journald)
        self.assertIn('\nSystemMaxUse=@JOURNAL_MAX_MB@M\n', journald)
        self.assertIn('\nWhat=/data/log\nWhere=/var/log\n', (FILES / 'var-log.mount').read_text())
        self.assertIn('\nFILESYSTEM_PERMS_TABLES:remove = "${@\'files/fs-perms-volatile-log.txt\' if '
                      'd.getVar(\'WENDYOS_PERSIST_JOURNAL_LOGS\') == \'1\' else \'\'}"\n',
                      (ROOT / 'conf/distro/wendyos.conf').read_text())

    def test_timer_starts_the_clean_up(self):
        timer = (FILES / 'wendyos-journal-cleanup.timer').read_text()
        self.assertIn('\nOnBootSec=5min\n', timer)
        self.assertIn('\n[Install]\nWantedBy=timers.target\n', timer)

    def test_service_starts_the_installed_script(self):
        recipe = (FILES.parent / 'systemd-conf_%.bbappend').read_text()
        self.assertIn('${D}${libexecdir}/wendyos-journal-cleanup\n', recipe)
        service = (FILES / 'wendyos-journal-cleanup.service').read_text()
        self.assertIn('\nExecStart=/usr/libexec/wendyos-journal-cleanup /var/log/journal @JOURNAL_MAX_MB@\n', service)
        self.assertIn('\nReadWritePaths=/var/log/journal\n', service)
        self.assertIn('\nConditionPathIsMountPoint=/var/log\n', service)


class CleanupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.logs, self.id_file = Path(tmp.name, 'journal'), Path(tmp.name, 'machine-id')
        self.logs.mkdir()
        self.id_file.write_text(THIS + '\n')

    def folder(self, name, size_mb, age):
        """Make one folder. A higher age is older. The folder itself gets the opposite date."""
        path = self.logs / name
        path.mkdir()
        (path / 'system.journal').write_bytes(b'x' * (size_mb << 20))
        os.utime(path / 'system.journal', (1_700_000_000 - age,) * 2)
        os.utime(path, (1_700_000_000 + age,) * 2)

    def clean(self, limit_mb, ok=True):
        result = subprocess.run(['sh', FILES / 'wendyos-journal-cleanup.sh', self.logs, str(limit_mb), self.id_file],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        self.assertEqual(result.stderr == '', ok, result.stderr)
        return sorted(path.name[:1] for path in self.logs.iterdir())

    def test_keeps_the_newest_folders_up_to_the_limit(self):
        self.folder(THIS, 9, age=50)  # this version, never counted or deleted
        for age, name in enumerate('abcd'):
            self.folder(name * 32, 2, age)
        self.assertEqual(self.clean(5), ['a', 'b', 'f'])
        self.assertEqual(self.clean(5), ['a', 'b', 'f'])

    def test_deletes_everything_older_than_the_first_that_does_not_fit(self):
        for age, (name, size) in enumerate((('a', 2), ('b', 9), ('c', 1))):
            self.folder(name * 32, size, age)
        self.assertEqual(self.clean(5), ['a'])

    def test_keeps_the_last_version_even_if_it_is_too_big(self):
        self.folder('a' * 32, 9, age=0)
        self.folder('b' * 32, 1, age=1)
        self.assertEqual(self.clean(5), ['a'])

    def test_half_deleted_folder_counts_as_the_oldest(self):
        self.folder('a' * 32, 4, age=1)
        self.folder('b' * 32, 4, age=0)
        (self.logs / ('b' * 32) / 'system.journal').rename(self.logs / ('b' * 32) / 'system@1.journal')
        self.assertEqual(self.clean(5), ['a'])

    def test_leaves_other_names_and_an_empty_folder_alone(self):
        self.assertEqual(self.clean(5), [])
        for age, name in enumerate(('a' * 32, 'remote', 'b' * 31, 'c' * 32 + '.old', 'D' * 32, 'e' * 32 + ' x')):
            self.folder(name, 9, age)
        (self.logs / ('9' * 32)).symlink_to(self.id_file.parent)
        self.assertEqual(self.clean(5), ['D', 'a', 'b', 'c', 'e', 'r'])
        self.assertTrue(self.id_file.exists())  # only the link is deleted

    def test_deletes_nothing_without_a_machine_id(self):
        for age, name in enumerate('ab'):
            self.folder(name * 32, 9, age)
        for text in ('', 'uninitialized\n'):
            self.id_file.write_text(text)
            self.assertEqual(self.clean(5, ok=False), ['a', 'b'])


if __name__ == '__main__':
    unittest.main()
