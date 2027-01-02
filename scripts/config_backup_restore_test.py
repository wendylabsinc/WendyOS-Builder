#!/usr/bin/env python3
"""Check what the boot-time restore takes from /config into /data.

/config is a plain partition anyone holding the disk can write, and the restore
unpacks as root. An identity is unpacked only if it is sealed to this device's
TPM; a plaintext archive an older image left is removed, never restored. The
archive of what is not secret is unpacked only into a plain /data, and only if
it holds nothing but regular files and folders. Runs restore_identity,
restore_plain and drop_legacy_archive, sourced from setup-etc-binds.sh, against
fixture directories, with a stand-in for systemd-creds.
"""
from pathlib import Path
import base64
import io
import os
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / 'recipes-core/wendyos-etc-binds/files/setup-etc-binds.sh'
GNU_TAR = 'GNU tar' in subprocess.run(['tar', '--version'], text=True, capture_output=True).stdout
NAME = 'wendyos-identity'

# Like the real one: a wrong name is refused, and a keyless ("null") credential
# is accepted unless --refuse-null is given.
FAKE_CREDS = r'''#!/bin/sh
echo "$*" >> "$CALLS"
[ "$1" = decrypt ] || exit 1
shift
name=""; refuse=0
while [ $# -gt 0 ]; do
    case $1 in
        --name=*) name=${1#*=} ;;
        --refuse-null) refuse=1 ;;
        --*) ;;
        *) break ;;
    esac
    shift
done
head=$(head -n 1 "$1") || exit 1
case $head in
    "FAKE-CRED key=tpm2 name=$name") ;;
    "FAKE-CRED key=null name=$name") [ "$refuse" = 0 ] || exit 1 ;;
    *) exit 1 ;;
esac
tail -n +2 "$1" | base64 -d > "$2"
'''


def archive(members, links=None):
    """links: the name and the target of each symbolic link to add."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w') as tar:
        for name, content in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tar.addfile(info)
    return data.getvalue()


def sealed(payload, key='tpm2', name=NAME):
    return f'FAKE-CRED key={key} name={name}\n'.encode() + base64.encodebytes(payload)


@unittest.skipUnless(GNU_TAR, 'the restore uses GNU tar options, as the image does')
class ConfigBackupRestoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.data = root / 'data'
        self.cred = root / 'config/backup/identity.cred'
        self.legacy = root / 'config/backup/configuration.tar'
        self.plain = root / 'config/backup/plain-items.tar'
        self.run = root / 'run'
        self.bin = root / 'bin'
        self.tpm = root / 'tpmrm0'
        self.calls = root / 'calls'
        self.shredded = root / 'shredded'
        # Not under self.run: tests check that the restore leaves nothing there.
        self.restore_failed = root / 'marker/wendyos/etc-restore-failed'
        for d in (self.data, self.cred.parent, self.run, self.bin):
            d.mkdir(parents=True)
        self.tpm.touch()
        creds = self.bin / 'systemd-creds'
        creds.write_text(FAKE_CREDS)
        udevadm = self.bin / 'udevadm'
        udevadm.write_text('#!/bin/sh\necho "udevadm $*" >> "$CALLS"\nexit 1\n')
        # mountpoint -d prints $MAJMIN, or fails like a directory that is no mount.
        mountpoint = self.bin / 'mountpoint'
        mountpoint.write_text('#!/bin/sh\n[ -n "$MAJMIN" ] || exit 1\necho "$MAJMIN"\n')
        for f in (creds, udevadm, mountpoint):
            f.chmod(0o755)
        self.sys = root / 'sys'
        self.majmin = ''

    def run_script(self, call):
        # shred is recorded, then really run, so a plain rm is a failure.
        script = f'''
            logger() {{ :; }}
            source "{SETUP}"
            TPM_DEV="{self.tpm}"
            RUN_DIR="{self.run}"
            SYS_DEV_BLOCK="{self.sys}"
            RESTORE_FAILED="{self.restore_failed}"
            shred() {{ printf '%s\\n' "$*" >> "{self.shredded}"; command shred "$@"; }}
            {call}
        '''
        env = dict(os.environ, PATH=f'{self.bin}:{os.environ["PATH"]}', CALLS=str(self.calls),
                   MAJMIN=self.majmin)
        return subprocess.run(['bash', '-c', script], text=True, capture_output=True, env=env)

    def restore(self):
        return self.run_script(f'restore_identity "{self.data}" "{self.cred}"')

    def drop_legacy(self):
        return self.run_script(f'drop_legacy_archive "{self.legacy}"')

    def restore_plain(self):
        return self.run_script(f'restore_plain "{self.data}" "{self.plain}"')

    def calls_made(self):
        return self.calls.read_text() if self.calls.exists() else ''

    def test_sealed_identity_is_restored_into_an_empty_data(self):
        self.cred.write_bytes(sealed(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n',
                                              'etc/wendyos/device-name': b'sealed\n'})))
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.data / 'etc/wendyos/device-uuid').read_bytes(), b'0b9e8a52\n')
        self.assertEqual((self.data / 'etc/wendyos/device-name').read_text(), 'sealed\n')
        self.assertFalse(self.cred.exists())
        self.assertEqual(list(self.run.iterdir()), [], 'the unsealed archive was left in /run')
        self.assertIn(f'--refuse-null --name={NAME} ', self.calls_made())

    def test_same_uuid_on_data_keeps_the_newer_files(self):
        (self.data / 'etc/wendyos').mkdir(parents=True)
        (self.data / 'etc/wendyos/device-uuid').write_text('0b9e8a52\n')
        (self.data / 'etc/wendyos/device-name').write_text('renamed since\n')
        self.cred.write_bytes(sealed(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n',
                                              'etc/wendyos/device-name': b'sealed\n',
                                              'etc/wendy-agent/device.pem': b'cert\n'})))
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.data / 'etc/wendyos/device-name').read_text(), 'renamed since\n')
        self.assertEqual((self.data / 'etc/wendy-agent/device.pem').read_bytes(), b'cert\n')
        self.assertFalse(self.cred.exists())

    def test_another_uuid_on_data_gives_way_to_the_sealed_identity(self):
        # A restore that failed once let the generators make a new identity.
        (self.data / 'etc/wendyos').mkdir(parents=True)
        (self.data / 'etc/wendyos/device-uuid').write_text('generated\n')
        (self.data / 'etc/wendyos/device-name').write_text('generated\n')
        (self.data / 'etc/wendyos/other').write_text('kept\n')
        self.cred.write_bytes(sealed(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n',
                                              'etc/wendyos/device-name': b'sealed\n'})))
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.data / 'etc/wendyos/device-uuid').read_bytes(), b'0b9e8a52\n')
        self.assertEqual((self.data / 'etc/wendyos/device-name').read_text(), 'sealed\n')
        self.assertEqual((self.data / 'etc/wendyos/other').read_text(), 'kept\n')
        self.assertFalse(self.cred.exists())

    def test_encrypted_data_is_never_restored_into(self):
        self.majmin = '253:0'
        uuid = self.sys / '253:0/dm/uuid'
        uuid.parent.mkdir(parents=True)
        uuid.write_text('CRYPT-LUKS2-0123456789abcdef-data\n')
        self.cred.write_bytes(sealed(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n'})))
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertTrue(self.cred.exists(), 'the unlock removes it, not the restore')
        self.assertEqual(self.calls_made(), '', 'nothing may be unsealed for an encrypted /data')

    def test_other_device_mapper_targets_are_not_taken_for_encryption(self):
        self.majmin = '253:1'
        uuid = self.sys / '253:1/dm/uuid'
        uuid.parent.mkdir(parents=True)
        uuid.write_text('LVM-abcdef\n')
        self.cred.write_bytes(sealed(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n'})))
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.data / 'etc/wendyos/device-uuid').read_bytes(), b'0b9e8a52\n')

    @unittest.skipIf(os.geteuid() == 0, 'a read-only directory does not stop root')
    def test_restore_cut_short_leaves_no_uuid_and_the_retry_completes_it(self):
        self.cred.write_bytes(sealed(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n',
                                              'etc/wendy-agent/device-key.pem': b'key\n'})))
        agent = self.data / 'etc/wendy-agent'
        agent.mkdir(parents=True)
        agent.chmod(0o555)
        try:
            result = self.restore()
        finally:
            agent.chmod(0o755)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.data / 'etc/wendyos/device-uuid').exists(),
                         'a uuid left by a failed restore makes the retry keep its files')
        self.assertTrue(self.cred.exists())
        result = self.restore()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((agent / 'device-key.pem').read_bytes(), b'key\n')
        self.assertEqual((self.data / 'etc/wendyos/device-uuid').read_bytes(), b'0b9e8a52\n')
        self.assertFalse(self.cred.exists())

    def test_credential_this_tpm_did_not_seal_is_refused_and_kept(self):
        planted = archive({'extensions/evil.raw': b'kernel module', 'etc/default/wendy-agent': b'repo'})
        cases = {'a keyless credential': sealed(planted, key='null'),
                 'a credential with another name': sealed(planted, name='other'),
                 'not a credential at all': planted}
        for name, content in cases.items():
            with self.subTest(name):
                self.cred.write_bytes(content)
                result = self.restore()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('does not unseal', result.stderr)
                self.assertEqual(list(self.data.iterdir()), [])
                self.assertTrue(self.cred.exists(), 'a credential that may be ours must be kept')
                self.assertEqual(list(self.run.iterdir()), [])

    def test_failed_extract_keeps_the_credential(self):
        self.cred.write_bytes(sealed(b'not a tar archive' * 64))
        result = self.restore()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('failed to extract', result.stderr)
        self.assertTrue(self.cred.exists())
        self.assertEqual(list(self.run.iterdir()), [])

    def test_failed_extract_skips_the_etc_overlay(self):
        self.cred.write_bytes(sealed(b'not a tar archive' * 64))
        result = self.restore()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.restore_failed.is_file(), 'the /etc overlay would be laid')
        self.assertIn('the /etc overlay is skipped on this boot', result.stdout)

    def test_etc_overlay_is_skipped_only_when_extracting_failed(self):
        good = archive({'etc/wendyos/device-uuid': b'0b9e8a52\n'})
        # name: (credential, what the restore must say)
        cases = {'a complete restore': (sealed(good), 'restore complete'),
                 'a credential that does not unseal': (sealed(good, key='null'), 'does not unseal'),
                 'no room in /run': (sealed(good), 'no room in /run'),
                 'no credential': (None, '')}
        for name, (content, said) in cases.items():
            with self.subTest(name):
                self.cred.unlink(missing_ok=True)
                self.restore_failed.unlink(missing_ok=True)
                if content is not None:
                    self.cred.write_bytes(content)
                if name == 'no room in /run':
                    self.run.rmdir()
                try:
                    result = self.restore()
                finally:
                    self.run.mkdir(exist_ok=True)
                self.assertIn(said, result.stdout + result.stderr)
                self.assertFalse(self.restore_failed.exists(), 'nothing failed to unpack, so the overlay stays on')

    def test_waits_for_the_tpm_only_when_it_is_absent(self):
        self.cred.write_bytes(sealed(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n'})))
        self.tpm.unlink()
        self.restore()
        self.assertIn(f'udevadm wait --timeout=90 {self.tpm}', self.calls_made())

    def test_nothing_to_restore_is_not_an_error(self):
        self.tpm.unlink()
        self.assertEqual(self.restore().returncode, 0)
        self.assertEqual(self.calls_made(), '', 'no credential, so no TPM wait and no unseal')

    def test_plain_items_are_restored_into_a_plain_data(self):
        self.plain.write_bytes(archive({'var/lib/alsa/asound.state': b'carried\n'}))
        result = self.restore_plain()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.data / 'var/lib/alsa/asound.state').read_bytes(), b'carried\n')
        self.assertFalse(self.plain.exists())
        self.assertEqual(self.calls_made(), '', 'nothing here needs the TPM')

    def test_plain_items_replace_a_file_that_data_holds(self):
        # Such a file was made after the wipe, or a power cut cut it short.
        alsa = self.data / 'var/lib/alsa'
        alsa.mkdir(parents=True)
        (alsa / 'asound.state').write_text('car')
        self.plain.write_bytes(archive({'var/lib/alsa/asound.state': b'carried\n',
                                        'var/lib/alsa/other': b'carried\n'}))
        result = self.restore_plain()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((alsa / 'asound.state').read_text(), 'carried\n')
        self.assertEqual((alsa / 'other').read_text(), 'carried\n')
        self.assertFalse(self.plain.exists())

    def test_plain_items_are_not_written_through_a_link_that_data_holds(self):
        outside = self.run / 'outside'
        outside.write_text('untouched\n')
        alsa = self.data / 'var/lib/alsa'
        alsa.mkdir(parents=True)
        (alsa / 'asound.state').symlink_to(outside)
        self.plain.write_bytes(archive({'var/lib/alsa/asound.state': b'carried\n'}))
        result = self.restore_plain()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outside.read_text(), 'untouched\n')
        self.assertFalse((alsa / 'asound.state').is_symlink())
        self.assertEqual((alsa / 'asound.state').read_text(), 'carried\n')

    def test_plain_archive_with_a_forbidden_member_is_refused_and_removed(self):
        good = {'var/lib/alsa/asound.state': b'carried\n'}
        # name: (archive, what the restore must say)
        cases = {'a symbolic link': (archive(good, links={'var/lib/alsa/root': '/'}),
                                     'other than regular files and folders'),
                 'a path with ..': (archive({**good, 'var/lib/../../../outside': b'x'}),
                                    'a path with ..')}
        for name, (content, said) in cases.items():
            with self.subTest(name):
                self.plain.write_bytes(content)
                result = self.restore_plain()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(said, result.stderr)
                self.assertEqual(list(self.data.iterdir()), [])
                self.assertFalse(self.plain.exists(), 'it would be refused again at every boot')

    def test_plain_archive_that_is_a_symlink_is_unlinked_not_followed(self):
        target = self.run / 'target'
        target.write_bytes(archive({'var/lib/alsa/asound.state': b'planted\n'}))
        self.plain.symlink_to(target)
        result = self.restore_plain()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertFalse(self.plain.is_symlink())
        self.assertTrue(target.exists())

    def test_plain_archive_that_cannot_be_read_is_removed(self):
        self.plain.write_bytes(b'not a tar archive' * 64)
        result = self.restore_plain()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertFalse(self.plain.exists(), 'it would be refused again at every boot')

    def test_plain_items_are_never_restored_into_an_encrypted_data(self):
        self.majmin = '253:0'
        uuid = self.sys / '253:0/dm/uuid'
        uuid.parent.mkdir(parents=True)
        uuid.write_text('CRYPT-LUKS2-0123456789abcdef-data\n')
        self.plain.write_bytes(archive({'var/lib/alsa/asound.state': b'carried\n'}))
        result = self.restore_plain()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertTrue(self.plain.exists(), 'the unlock removes it, not the restore')

    def test_no_plain_archive_is_not_an_error(self):
        self.assertEqual(self.restore_plain().returncode, 0)

    def test_legacy_plaintext_archive_is_shredded_not_restored(self):
        self.legacy.write_bytes(archive({'etc/wendyos/device-uuid': b'0b9e8a52\n'}))
        result = self.drop_legacy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.legacy.exists())
        self.assertEqual(list(self.data.iterdir()), [])
        self.assertIn(str(self.legacy), self.shredded.read_text(), 'the archive was not overwritten')

    def test_legacy_symlink_is_unlinked_not_followed(self):
        target = self.data / 'target'
        target.write_bytes(b'precious')
        self.legacy.symlink_to(target)
        result = self.drop_legacy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.legacy.is_symlink())
        self.assertEqual(target.read_bytes(), b'precious')
        self.assertFalse(self.shredded.exists())

    def test_no_legacy_archive_is_not_an_error(self):
        self.assertEqual(self.drop_legacy().returncode, 0)


if __name__ == '__main__':
    unittest.main()
