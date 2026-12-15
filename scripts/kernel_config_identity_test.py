"""Config-only kernel ABI changes must select different matching add-ons."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
from types import ModuleType, SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'recipes-kernel/linux/driver-extensions/kernel-config-identity.py'
spec = importlib.util.spec_from_file_location('kernel_config_identity', HELPER)
identity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(identity)

CONFIG = '''# Linux/arm64 7.3.0-rc4 Kernel Configuration
CONFIG_64BIT=y
CONFIG_LOCALVERSION="-wendyos"
# CONFIG_LOCALVERSION_AUTO is not set
CONFIG_MODULE_SIG=y
CONFIG_MODULE_SIG_KEY="certs/signing_key.pem"
CONFIG_MODVERSIONS=y
CONFIG_DUMMY=m
# CONFIG_DEBUG_INFO is not set
'''


class ConfigIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / '.config'
        self.config.write_text(CONFIG)

    def test_config_only_changes_get_distinct_release_suffixes(self):
        original = identity.update(self.config)
        self.assertRegex(original, r'^-wendyos-cfg[0-9a-f]{16}$')
        for old, new in [('CONFIG_DUMMY=m', 'CONFIG_DUMMY=y'),
                         ('CONFIG_MODVERSIONS=y', '# CONFIG_MODVERSIONS is not set'),
                         ('# CONFIG_DEBUG_INFO is not set', 'CONFIG_DEBUG_INFO=y')]:
            with self.subTest(setting=old):
                self.config.write_text(CONFIG.replace(old, new))
                self.assertNotEqual(original, identity.update(self.config))

    def test_repeated_configure_does_not_hash_its_own_suffix_or_rewrite(self):
        original = identity.update(self.config)
        before = self.config.stat().st_mtime_ns
        self.assertEqual(original, identity.update(self.config))
        self.assertEqual(before, self.config.stat().st_mtime_ns)
        self.assertEqual(self.config.read_text().count('-cfg'), 1)

    def test_resolved_options_ignore_comments_order_and_build_directory(self):
        original = identity.update(self.config)
        elsewhere = self.root / 'another-build'
        elsewhere.mkdir()
        relocated = elsewhere / '.config'
        relocated.write_text('# different generated header\n' + '\n'.join(reversed(CONFIG.splitlines())))
        self.assertEqual(original, identity.update(relocated))

    def test_signing_key_location_is_not_a_config_identity(self):
        original = identity.update(self.config)
        self.config.write_text(CONFIG.replace('certs/signing_key.pem', '/other-build/certs/key.pem'))
        self.assertEqual(original, identity.update(self.config))
        self.assertIn('CONFIG_MODULE_SIG_KEY="/other-build/certs/key.pem"', self.config.read_text())

    def test_existing_localversion_prefix_is_preserved_and_hashed(self):
        original = identity.update(self.config)
        self.config.write_text(CONFIG.replace('-wendyos', '-vendor-board'))
        changed = identity.update(self.config)
        self.assertTrue(changed.startswith('-vendor-board-cfg'))
        self.assertNotEqual(original.split('-cfg')[1], changed.split('-cfg')[1])

    def test_invalid_or_duplicate_localversion_fails_without_modifying_config(self):
        for text in [CONFIG.replace('CONFIG_LOCALVERSION="-wendyos"\n', ''),
                     CONFIG + 'CONFIG_LOCALVERSION="-other"\n',
                     CONFIG.replace('-wendyos', '../outside')]:
            with self.subTest(config=text):
                self.config.write_text(text)
                with self.assertRaises((KeyError, ValueError)):
                    identity.update(self.config)
                self.assertEqual(self.config.read_text(), text)

    def run_postfunc(self, patches):
        """Run the recipe's postfunc on CONFIG with these applied patches."""
        shutil.copy2(HELPER, self.root / HELPER.name)
        self.config.write_text(CONFIG)
        include = (ROOT / 'recipes-kernel/linux/driver-extensions.inc').read_text()
        body = include.split('python wendyos_set_kernel_config_identity() {\n', 1)[1].split('\n}', 1)[0]

        def fatal(message):
            raise ValueError(message)

        oe = ModuleType('oe')
        oe.patch = ModuleType('oe.patch')
        oe.patch.src_patches = lambda d: ['file://%s;patchname=%s' % (path, path.name) for path in patches]
        fetch = SimpleNamespace(decodeurl=lambda url: ('file', '', url[len('file://'):].split(';')[0], '', '', {}))
        values = {'B': str(self.root), 'UNPACKDIR': str(self.root)}
        saved = {name: sys.modules.get(name) for name in ('oe', 'oe.patch')}
        sys.modules.update({'oe': oe, 'oe.patch': oe.patch})
        try:
            exec(textwrap.dedent(body), {'d': SimpleNamespace(getVar=values.get),
                                        'bb': SimpleNamespace(fatal=fatal, note=lambda message: None, fetch=fetch)})
        finally:
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
        text = self.config.read_text()
        self.assertRegex(text, r'CONFIG_LOCALVERSION="-wendyos-cfg[0-9a-f]{16}"')
        return text.split('CONFIG_LOCALVERSION="', 1)[1].split('"', 1)[0]

    def test_real_bitbake_postfunc_updates_the_resolved_build_config(self):
        self.run_postfunc([])

    def test_edited_patch_changes_the_release_with_the_same_patch_count(self):
        first = self.root / '0001-fix.patch'
        second = self.root / '0002-fix.patch'
        first.write_text('--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n')
        second.write_text('--- a/y\n+++ b/y\n@@ -1 +1 @@\n-c\n+d\n')
        original = self.run_postfunc([first, second])
        self.assertEqual(original, self.run_postfunc([first, second]))
        second.write_text('--- a/y\n+++ b/y\n@@ -1 +1 @@\n-c\n+e\n')
        self.assertNotEqual(original, self.run_postfunc([first, second]))
        second.write_text('--- a/y\n+++ b/y\n@@ -1 +1 @@\n-c\n+d\n')
        self.assertEqual(original, self.run_postfunc([first, second]))
        self.assertNotEqual(original, self.run_postfunc([second, first]))

    def test_patch_digest_is_validated_and_hashed(self):
        plain = identity.update(self.config)
        self.config.write_text(CONFIG)
        hashed = identity.update(self.config, 'a' * 64)
        self.assertNotEqual(plain, hashed)
        self.config.write_text(CONFIG)
        self.assertNotEqual(hashed, identity.update(self.config, 'b' * 64))
        self.config.write_text(CONFIG)
        with self.assertRaises(ValueError):
            identity.update(self.config, 'not-a-digest')
        self.assertEqual(self.config.read_text(), CONFIG)

    def test_cli_reports_missing_config(self):
        result = subprocess.run([sys.executable, str(HELPER), str(self.root / 'missing')],
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('No such file', result.stderr)
    @unittest.skipUnless(os.environ.get('WENDY_KERNEL_SETLOCALVERSION'), 'optional pinned Linux script integration')
    def test_pinned_linux_release_changes_only_when_config_changes(self):
        # Invoke the real pinned kernel script the way the Qualcomm qcom-next
        # 7.3 build does: meta-qcom turns CONFIG_LOCALVERSION_AUTO off (so it
        # is absent from auto.conf) and passes its source suffix, the kernel
        # commit and the number of patches, as LOCALVERSION (KERNEL_LOCALVERSION,
        # exported by kernel.bbclass). Source identity remains the kernel's job.
        source = self.root / 'source'
        source.mkdir()
        (source / 'Makefile').write_text('VERSION = 7\nPATCHLEVEL = 3\nSUBLEVEL = 0\nEXTRAVERSION = -rc4\n')
        auto = self.root / 'include/config/auto.conf'
        auto.parent.mkdir(parents=True)
        source_suffix = '-g1a0586064ee1-p7'

        def release(config):
            self.config.write_text(config)
            suffix = identity.update(self.config)
            # auto.conf omits quotes around string-valued settings.
            auto.write_text('CONFIG_LOCALVERSION=' + suffix + '\n')
            result = subprocess.run(['sh', os.environ['WENDY_KERNEL_SETLOCALVERSION'], str(source)],
                                    cwd=self.root,
                                    env=os.environ | {'KERNELVERSION': '7.3.0-rc4', 'LOCALVERSION': source_suffix},
                                    text=True, capture_output=True, check=True)
            return result.stdout.strip()

        first = release(CONFIG)
        self.assertRegex(first, r'^7\.3\.0-rc4-wendyos-cfg[0-9a-f]{16}-g[0-9a-f]{12}-p[0-9]+$')
        self.assertEqual(first, release(CONFIG))
        changed = release(CONFIG.replace('CONFIG_DUMMY=m', 'CONFIG_DUMMY=y'))
        self.assertNotEqual(first, changed)
        self.assertTrue(first.endswith(source_suffix))
        self.assertTrue(changed.endswith(source_suffix))
        print('Pinned Linux releases:', first, changed)


if __name__ == '__main__':
    unittest.main()
