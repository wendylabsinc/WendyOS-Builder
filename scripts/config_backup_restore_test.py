#!/usr/bin/env python3
"""Check what the boot-time restore takes from /config into /data.

/config is a plain partition anyone holding the disk can write. The restore
unpacks an archive from it as root, so on an encrypted /data it may only take
the archive that volume's own conversion wrote. Runs restore_backup, sourced
from setup-etc-binds.sh, against fixture directories.
"""
from pathlib import Path
import hashlib
import io
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / 'recipes-core/wendyos-etc-binds/files/setup-etc-binds.sh'
GNU_TAR = 'GNU tar' in subprocess.run(['tar', '--version'], text=True, capture_output=True).stdout


def archive(members):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w') as tar:
        for name, content in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return data.getvalue()


@unittest.skipUnless(GNU_TAR, 'the restore uses GNU tar options, as the image does')
class ConfigBackupRestoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / 'data'
        self.tar = Path(tmp.name) / 'config/backup/configuration.tar'
        self.shredded = Path(tmp.name) / 'shredded'
        self.data.mkdir()
        self.tar.parent.mkdir(parents=True)

    def restore(self, encrypted):
        # shred is recorded, then really run, so a plain rm is a failure.
        script = f'''
            logger() {{ :; }}
            source "{SETUP}"
            shred() {{ printf '%s\\n' "$*" >> "{self.shredded}"; command shred "$@"; }}
            restore_backup "{self.data}" "{self.tar}" "{encrypted}"
        '''
        return subprocess.run(['bash', '-c', script], text=True, capture_output=True)

    def write(self, members, recorded=None):
        content = archive(members)
        self.tar.write_bytes(content)
        if recorded is not None:
            (self.data / '.backup-sha256').write_text(recorded(content) + '\n')

    def test_encrypted_data_takes_the_archive_its_conversion_recorded(self):
        self.write({'etc/wendyos/device-uuid': b'0b9e8a52\n'}, lambda c: hashlib.sha256(c).hexdigest())
        result = self.restore(1)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.data / 'etc/wendyos/device-uuid').read_bytes(), b'0b9e8a52\n')
        self.assertFalse(self.tar.exists())
        self.assertFalse((self.data / '.backup-sha256').exists())
        self.assertIn(str(self.tar), self.shredded.read_text(), 'the archive was not overwritten')

    def test_encrypted_data_refuses_an_archive_it_did_not_record(self):
        planted = {'extensions/evil.raw': b'kernel module', 'etc/default/wendy-agent': b'repo'}
        cases = {'no checksum in the volume': None,
                 'a checksum of another archive': lambda c: hashlib.sha256(b'the real one').hexdigest(),
                 'an empty checksum': lambda c: ''}
        for name, recorded in cases.items():
            with self.subTest(name):
                self.write(planted, recorded)
                result = self.restore(1)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('not restored into the encrypted /data', result.stderr)
                self.assertFalse((self.data / 'extensions').exists())
                self.assertFalse((self.data / 'etc').exists())
                self.assertTrue(self.tar.exists(), 'a refused archive must be left in place')

    def test_plain_data_takes_any_archive_and_keeps_existing_files(self):
        (self.data / 'etc/wendyos').mkdir(parents=True)
        (self.data / 'etc/wendyos/device-name').write_text('kept\n')
        self.write({'etc/wendyos/device-uuid': b'0b9e8a52\n', 'etc/wendyos/device-name': b'replaced\n'})
        result = self.restore(0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.data / 'etc/wendyos/device-uuid').read_bytes(), b'0b9e8a52\n')
        self.assertEqual((self.data / 'etc/wendyos/device-name').read_text(), 'kept\n')
        self.assertFalse(self.tar.exists())

    def test_nothing_to_restore_is_not_an_error(self):
        for encrypted in (0, 1):
            with self.subTest(encrypted=encrypted):
                self.assertEqual(self.restore(encrypted).returncode, 0)


if __name__ == '__main__':
    unittest.main()
