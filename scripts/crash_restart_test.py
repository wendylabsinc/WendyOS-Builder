#!/usr/bin/env python3
"""Check that every board restarts after a kernel crash, on Jetson only once the boot check has run."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
UPDATE = ROOT / 'meta-tegra-extensions/recipes-core/wendyos-update'
QCOM = ROOT / 'meta-qcom-extensions/recipes-kernel/linux'
VERIFY_DROPINS = '${D}${systemd_system_unitdir}/wendyos-update-verify.service.d'
RESTART = '10-restart-after-crash.conf'
# Kernel recipe and board group -> the fragment that sets the 10 seconds.
KERNEL_FRAGMENTS = {
    ('meta-rpi-extensions/recipes-kernel/linux/linux-raspberrypi_%.bbappend', 'rpi'): 'panic.cfg',
    ('meta-qcom-extensions/recipes-kernel/linux/linux-qcom-next_%.bbappend', 'qcom-wendyos'): 'panic.cfg',
    ('meta-vm-extensions/recipes-kernel/linux/linux-yocto_%.bbappend', 'vm-wendyos'): 'panic.cfg',
    ('meta-x86-extensions/recipes-kernel/linux/linux-yocto_%.bbappend', 'x86-wendyos'): 'x86-kernel.cfg',
}
OTHER_KERNELS = {
    # Arduino UNO Q also uses the Dragonwing recipe above.
    'meta-arduino-extensions/recipes-kernel/linux/linux-qcom-next_%.bbappend',
    # Orange Pi has it in the start options, Jetson after the boot check.
    'meta-rockchip-extensions/recipes-kernel/linux/linux-yocto_%.bbappend',
    'meta-tegra-extensions-jp7/recipes-kernel/linux/linux-noble-nvidia-tegra_%.bbappend',
}


def settings(path):
    """The section and Key=value lines of a unit file, without comments."""
    lines = [line.strip() for line in path.read_text().splitlines()]
    return [line for line in lines if line and line[0] not in '#;']


def tracked(*patterns):
    for pattern in patterns:
        found = [path for path in ROOT.glob(pattern) if path.is_file()
                 and not path.relative_to(ROOT).parts[0].startswith(('build', '.'))]
        if not found:
            raise AssertionError(pattern + ' matches no file, so nothing is checked')
        yield from found


class CrashRestartTest(unittest.TestCase):
    def assert_shipped(self, recipe, name, directory):
        text = recipe.read_text()
        self.assertIn('file://' + name, text)
        self.assertRegex(text, r'(?m)^\s*install -m 0644 \$\{UNPACKDIR\}/' + re.escape(name)
                         + r' ' + re.escape(directory) + r'/$')

    def test_restart_is_set_after_the_boot_check(self):
        # ExecStartPost runs only after `wendyos-update verify-boot` returned.
        self.assertEqual(settings(UPDATE / 'files' / RESTART),
                         ['[Service]', "ExecStartPost=-/bin/sh -c 'echo 10 > /proc/sys/kernel/panic'"])
        # The drop-in has an effect only while the unit keeps this name.
        self.assertIn('/systemd/wendyos-update-verify.service ', (ROOT / 'recipes-core/wendyos-update/wendyos-update_0.1.0.bb').read_text())
        recipe = UPDATE / 'wendyos-update_%.bbappend'
        self.assert_shipped(recipe, RESTART, VERIFY_DROPINS)
        self.assertIn('\nFILES:${PN}:append:class-target = " ${systemd_system_unitdir}/wendyos-update-verify.service.d"\n',
                      recipe.read_text())

    def test_other_boards_have_it_in_the_kernel(self):
        for (recipe, group), name in KERNEL_FRAGMENTS.items():
            with self.subTest(recipe=recipe):
                self.assertRegex((ROOT / recipe).read_text(),
                                 rf'(?m)^SRC_URI:append:{group} = "[^"]*file://{re.escape(name)}["\s]')
        # One value everywhere: a second fragment could override the first.
        values = [line for path in tracked('meta-*/**/*.cfg', 'recipes-kernel/**/*.cfg')
                  for line in re.findall(r'(?m)^CONFIG_PANIC_TIMEOUT=.*$', path.read_text(errors='replace'))]
        self.assertEqual(values, ['CONFIG_PANIC_TIMEOUT=10'] * len(KERNEL_FRAGMENTS))

    def test_orange_pi_has_it_in_the_start_options(self):
        self.assertRegex((ROOT / 'meta-rockchip-extensions/recipes-bsp/wendyos-boot-scr/files/boot-ab-rockchip.cmd.in').read_text(),
                         r'(?m)^setenv bootargs "[^"]* panic=10[ "]')

    def test_every_kernel_is_known(self):
        # A new kernel recipe needs its own way to restart: add it to one of the lists.
        found = {str(path.relative_to(ROOT)) for path in tracked('meta-*/recipes-kernel/linux/linux-*.bb*')}
        self.assertEqual(found, {recipe for recipe, _ in KERNEL_FRAGMENTS} | OTHER_KERNELS)

    def test_nothing_sets_it_before_the_boot_check(self):
        # The Jetson firmware gives each slot 3 unconfirmed boots and there is no
        # recovery system, so fast restarts before the boot check can use up both slots.
        early = [str(path.relative_to(ROOT)) for path in tracked('**/*.conf')
                 if re.search(r'(?m)^\s*-?kernel[./]panic\s*=', path.read_text(errors='replace'))]
        self.assertEqual(early, [])
        jetson = [str(path.relative_to(ROOT)) for path in
                  tracked('meta-tegra*/**/*', 'recipes-kernel/linux/**/*', 'conf/machine/jetson-*', 'conf/machine/include/jetson-*',
                          'conf/distro/include/tegra-*', 'conf/template/**/*tegra*', 'conf/template/boards/jetson-*/*')
                  if re.search(r'(?m)^[^#\n]*(CONFIG_PANIC_TIMEOUT=|\bpanic=)', path.read_text(errors='replace'))]
        self.assertEqual(jetson, [])

    def test_dragonwing_never_writes_crash_logs_to_uefi(self):
        # Off in the kernel: these boards also restart after a crash before the boot check.
        self.assertEqual([line for line in (QCOM / 'linux-qcom-next/efi-pstore-off.cfg').read_text().splitlines() if 'CONFIG_' in line],
                         ['# CONFIG_EFI_VARS_PSTORE is not set'])
        self.assertRegex((QCOM / 'linux-qcom-next_%.bbappend').read_text(),
                         r'(?m)^SRC_URI:append:qcom-wendyos = " file://efi-pstore-off\.cfg"$')
        turned_on = [str(path.relative_to(ROOT)) for path in
                     tracked('meta-qcom-extensions/**/*.cfg', 'meta-arduino-extensions/**/*.cfg', 'recipes-kernel/linux/**/*.cfg')
                     if re.search(r'(?m)^CONFIG_EFI_VARS_PSTORE=', path.read_text(errors='replace'))]
        self.assertEqual(turned_on, [])


if __name__ == '__main__':
    unittest.main()
