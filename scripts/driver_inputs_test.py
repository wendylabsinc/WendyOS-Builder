"""Tests for the driver input helpers shared by CI and image builds."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.driver_inputs import (check_vermagic, fetch_uris, firmware_entry,
                                   firmware_layout, firmware_uri, select_patches,
                                   sidecar_text, udev_rules_text)
from scripts.resolve_driver_manifest import resolve

ROOT = Path(__file__).resolve().parents[1]


class DriverInputsTests(unittest.TestCase):
    def resolved(self, device):
        manifest = json.loads((ROOT / "drivers/intel-be202/driver.json").read_text())
        return resolve(manifest, device)

    def test_fetch_uris_pin_git_rev_and_firmware_hashes(self):
        resolved = self.resolved("jetson-orin-nano")
        uris = fetch_uris(resolved)
        git = [u for u in uris if u.startswith("git://")]
        self.assertEqual(len(git), 1)
        self.assertIn("rev=070e486a6d462c79bf6356832af28e45c1b94519", git[0])
        self.assertIn("protocol=https", git[0])
        self.assertIn("destsuffix=driver-src", git[0])
        self.assertEqual(sum("sha256sum=" in u for u in uris), len(resolved["firmware"]))

    def test_iq_variant_has_no_git_source(self):
        resolved = self.resolved("dragonwing-iq-9075")
        uris = fetch_uris(resolved)
        self.assertEqual([u for u in uris if u.startswith("git://")], [])
        self.assertEqual(sum("sha256sum=" in u for u in uris), len(resolved["firmware"]))

    def test_firmware_layout_pairs_download_name_with_path(self):
        layout = firmware_layout(self.resolved("raspberry-pi-5"))
        self.assertTrue(layout)
        for name, path in layout:
            self.assertRegex(name, r"^[0-9a-f]{64}$")
            self.assertFalse(path.startswith("/"))

    def test_firmware_downloads_are_named_by_digest(self):
        # The digest mirror serves sha256/<digest>, and bitbake appends the download
        # name to a mirror path, so the two must be the same.
        resolved = self.resolved("raspberry-pi-5")
        uris = [u for u in fetch_uris(resolved) if "sha256sum=" in u]
        self.assertEqual(len(uris), len(resolved["firmware"]))
        for uri in uris:
            params = dict(p.split("=", 1) for p in uri.split(";")[1:])
            self.assertEqual(params["downloadfilename"], params["sha256sum"])
        self.assertEqual(sorted(name for name, _ in firmware_layout(resolved)),
                         sorted(dict(p.split("=", 1) for p in u.split(";")[1:])["sha256sum"]
                                for u in uris))

    def test_firmware_entry_finds_one_path(self):
        manifest = json.loads((ROOT / "drivers/intel-be202/driver.json").read_text())
        url, digest = firmware_entry(manifest, "LICENCE.ibt_firmware")
        self.assertTrue(url.startswith("https://"))
        self.assertIn("LICENCE.ibt_firmware", url)
        layout = {path: name for name, path in firmware_layout(manifest)}
        self.assertEqual(digest, layout["LICENCE.ibt_firmware"])
        # The IQ variant takes this file from the kernel's linux-firmware instead.
        with self.assertRaises(ValueError):
            firmware_entry(self.resolved("dragonwing-iq-9075"), "LICENCE.ibt_firmware")

    def test_firmware_entry_rejects_a_repeated_path(self):
        entry = {"path": "a.bin", "url": "https://example.com/a.bin", "sha256": "0" * 64}
        with self.assertRaises(ValueError):
            firmware_entry({"firmware": [entry, dict(entry)]}, "a.bin")

    def test_firmware_uri_matches_fetch_uris(self):
        resolved = self.resolved("raspberry-pi-5")
        expected = [u for u in fetch_uris(resolved) if "sha256sum=" in u]
        got = [firmware_uri(*firmware_entry(resolved, path))
               for _, path in firmware_layout(resolved)]
        self.assertEqual(got, expected)

    def test_patches_follow_kernel_constraints(self):
        manifest = {"patches": [{"file": "a"}, {"file": "b", "kernel": ">=6.9"}]}
        self.assertEqual(select_patches(manifest, "6.8.12-tegra"), ["a"])
        self.assertEqual(select_patches(manifest, "6.9.1"), ["a", "b"])
        with self.assertRaises(ValueError):
            select_patches({"patches": [{"file": "a", "kernel": "~6"}]}, "6.8")

    def test_sidecar_uses_device_activation(self):
        version = self.resolved("raspberry-pi-5")["version"]
        self.assertEqual(sidecar_text(self.resolved("raspberry-pi-5"), "raspberry-pi-5"),
                         "version %s\npci 8086:272b\n" % version)
        # Jetson's default activation also wakes the bundled copy for an AX210.
        self.assertEqual(sidecar_text(self.resolved("jetson-orin-nano"), "jetson-orin-nano"),
                         "version %s\npci 8086:272b\npci 8086:2725\n" % version)

    def test_sidecar_requires_pci(self):
        with self.assertRaises(ValueError):
            sidecar_text({"version": "1", "activation": {}}, "")

    def test_sidecar_line_limit_matches_boot_script(self):
        def manifest(count):
            ids = ["8086:%04x" % i for i in range(count)]
            return {"version": "1", "activation": {"pci_devices": ids}}
        self.assertEqual(sidecar_text(manifest(31), "").count("\n"), 32)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            sidecar_text(manifest(32), "")

    def test_sidecar_byte_limit(self):
        manifest = {"version": "1" * 4100, "activation": {"pci_devices": ["8086:272b"]}}
        with self.assertRaisesRegex(ValueError, "exceeds"):
            sidecar_text(manifest, "")

    def test_fetch_uris_requires_a_source(self):
        with self.assertRaises(ValueError):
            fetch_uris({"source": {"local": "src"}})
        self.assertEqual(fetch_uris({"source": {"devkit": True}}), [])

    def test_malformed_inputs_raise_value_error(self):
        for call in (lambda: select_patches({"patches": [{}]}, "6.8"),
                     lambda: select_patches({"patches": [{"file": "a", "kernel": 6}]}, "6.8"),
                     lambda: sidecar_text({"version": "1", "activation": []}, ""),
                     lambda: sidecar_text({"version": "1", "activation":
                                           {"pci_devices": [5]}}, ""),
                     lambda: udev_rules_text('a"b', ["8086:272b"])):
            with self.assertRaises(ValueError):
                call()

    def test_firmware_rejects_unsafe_paths(self):
        entry = {"url": "https://fixture.invalid/fw", "sha256": "0" * 64, "path": "../x"}
        with self.assertRaises(ValueError):
            firmware_layout({"firmware": [entry]})

    def test_vermagic_requires_modversions(self):
        with tempfile.TemporaryDirectory() as directory:
            ko = Path(directory) / "m.ko"
            ko.write_bytes(b"vermagic=6.8.12 SMP mod_unload aarch64\0")
            with self.assertRaisesRegex(ValueError, "without modversions"):
                check_vermagic(ko, "6.8.12")
            ko.write_bytes(b"x\0vermagic=6.8.12 SMP mod_unload modversions aarch64\0")
            self.assertEqual(check_vermagic(ko, "6.8.12"),
                             "6.8.12 SMP mod_unload modversions aarch64")
            with self.assertRaisesRegex(ValueError, "vermagic mismatch"):
                check_vermagic(ko, "6.8.13")
            for blob in (b"no magic here", b"x\0vermagic=\0"):
                ko.write_bytes(blob)
                with self.assertRaisesRegex(ValueError, "no vermagic in m.ko"):
                    check_vermagic(ko, "6.8.12")

    def test_udev_rule_matches_each_pci_id(self):
        lines = udev_rules_text("intel-be202", ["8086:272B", "8086:272c"]).splitlines()
        self.assertEqual(lines[0],
            'ACTION=="add", SUBSYSTEM=="pci", ATTR{vendor}=="0x8086", '
            'ATTR{device}=="0x272b", TAG+="systemd", '
            'ENV{SYSTEMD_WANTS}+="wendyos-sysext-apply-late@intel-be202.service"')
        self.assertEqual(len(lines), 2)
        self.assertIn('ATTR{device}=="0x272c"', lines[1])

    def test_non_dict_activation_by_device_is_a_value_error(self):
        manifest = {"version": "1", "activation_by_device": ["x"]}
        with self.assertRaises(ValueError):
            sidecar_text(manifest, "jetson-orin-nano")

    def test_cli_firmware_prints_tab_separated_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "driver.json"
            path.write_text(json.dumps({"firmware": [
                {"url": "https://f.invalid/x", "sha256": "a" * 64, "path": "intel/x.sfi"}]}))
            result = subprocess.run(["python3", str(ROOT / "scripts/driver_inputs.py"),
                                     "firmware", str(path)], text=True, capture_output=True)
        self.assertEqual(result.stdout, "https://f.invalid/x\t%s\tintel/x.sfi\n" % ("a" * 64))


if __name__ == "__main__":
    unittest.main()
