"""Exercise the shipped apply script in an isolated filesystem with mock commands."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
APPLY = ROOT / "recipes-core/wendyos-sysext-apply/files/wendyos-sysext-apply.sh"


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ("data/extensions/enabled/test-kernel", "run/extensions",
                     "usr/lib/modules-load.d", "usr/lib/extension-release.d",
                     "usr/lib/wendyos-driver-activation.d",
                     "usr/lib/wendyos-driver-payloads/card/modules/test-kernel",
                     "sys/module/oldwifi",
                     "sys/module/cfg80211", "sys/bus/pci/devices/card", "bin"):
            (self.root / name).mkdir(parents=True)
        (self.root / "data/extensions/enabled/test-kernel/card.raw").touch()
        self.payload = self.root / "usr/lib/wendyos-driver-payloads/card"
        (self.payload / "modules/test-kernel/newwifi.ko").touch()
        (self.payload / "modules-load.conf").write_text("newwifi\n")
        (self.root / "usr/lib/extension-release.d/extension-release.card").write_text(
            "WENDYOS_KERNEL=test-kernel\n")
        (self.root / "sys/bus/pci/devices/card/vendor").write_text("0x8086\n")
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x272b\n")
        self.activation = self.root / "usr/lib/wendyos-driver-activation.d/card.conf"
        self.activation.write_text("pci 8086:272b\nreplace oldwifi\nreplace cfg80211\n"
                                   "reload btusb\nrestart-service wpa_supplicant.service\n")
        source = APPLY.read_text()
        for prefix in ("/data/extensions", "/run/", "/usr/lib/",
                       "/opt/wendyos/", "/sys/module/", "/sys/bus/pci/devices/",
                       "/sys/class/net/", "/proc/"):
            source = source.replace(prefix, str(self.root) + prefix)
        (self.root / "proc/sys/kernel").mkdir(parents=True)
        (self.root / "proc/sys/kernel/modprobe").write_text("/sbin/modprobe\n")
        self.script = self.root / "apply.sh"
        self.script.write_text(source)
        self.log = self.root / "commands.log"
        mock = '''#!/bin/sh
cmd=${0##*/}
printf '%s %s\n' "$cmd" "$*" >> "$TEST_LOG"
case "$cmd" in
    uname) echo test-kernel ;;
    mountpoint) exit 1 ;;
    systemd-sysext) [ -z "${REFRESH_HOOK:-}" ] || "$REFRESH_HOOK" ;;
    timeout) shift 2; exec "$@" ;;
    date)
        counter="$TEST_LOG.clock"
        now=100
        [ ! -f "$counter" ] || now=$(cat "$counter")
        echo "$((now + ${CLOCK_STEP:-0}))" > "$counter"
        echo "$now" ;;
    depmod)
        counter="$TEST_LOG.depmod-count"
        n=0
        [ ! -f "$counter" ] || n=$(cat "$counter")
        n=$((n+1)); echo "$n" > "$counter"
        case " ${FAIL_DEPMOD:-} " in *" $n "*) echo "injected depmod failure $n" >&2; exit 1 ;; esac ;;
    nmcli)
        shift 2 # --wait seconds
        case "$*" in
            '-g GENERAL.TYPE,GENERAL.NM-MANAGED device show '* )
                [ "$5" != "${FAIL_ROLE:-}" ] || exit 1
                if [ "$5" = "${DELAY_ROLE:-}" ] && [ ! -e "$TEST_LOG.role-delayed" ]; then
                    touch "$TEST_LOG.role-delayed"; exit 1
                fi
                if [ -f "$TEST_NET/$5/nm-info" ]; then
                    cat "$TEST_NET/$5/nm-info"
                else
                    printf 'wifi\\nyes\\n'
                fi ;;
            '-g GENERAL.CON-UUID device show '* )
                [ "${FAIL_CAPTURE:-0}" = 0 ] || exit 1
                if [ -f "$TEST_NET/$5/uuid" ]; then
                    cat "$TEST_NET/$5/uuid"
                else
                    printf '%s\\n' "${CONNECTION_UUID-12345678-1234-1234-1234-123456789abc}"
                fi ;;
            '-g connection.interface-name,match.interface-name connection show uuid '* )
                [ "${FAIL_BINDING_QUERY:-0}" = 0 ] || exit 1
                printf '%s\\n%s\\n' "${PROFILE_INTERFACE_NAME:-}" "${PROFILE_MATCH_INTERFACE_NAME:-}" ;;
            '-g GENERAL.STATE device show '* )
                [ -z "${STATE_HOOK:-}" ] || "$STATE_HOOK" "$5"
                if [ "${CHECK_WIFI_PRESENT:-0}" = 1 ]; then
                    [ -d "$TEST_NET/$5" ] || exit 1
                fi
                if [ "${REDISCOVER_DEVICE:-0}" = 1 ] && [ -e "$TEST_LOG.restore-count" ] && [ ! -e "$TEST_LOG.rediscovered" ]; then
                    touch "$TEST_LOG.rediscovered"; echo '20 (unavailable)'
                else
                    echo '100 (connected)'
                fi ;;
            'connection up '* )
                if [ -n "${PROFILE_INTERFACE_NAME:-}" ] && [ "$6" != "$PROFILE_INTERFACE_NAME" ]; then
                    echo 'device not compatible: mismatching interface name' >&2
                    exit 1
                fi
                if [ "${CHECK_WIFI_PRESENT:-0}" = 1 ]; then
                    [ -d "$TEST_NET/$6" ] || exit 1
                fi
                counter="$TEST_LOG.restore-count"
                n=0; [ ! -f "$counter" ] || n=$(cat "$counter")
                n=$((n+1)); echo "$n" > "$counter"
                case " ${FAIL_RESTORE:-} " in *" $n "*) exit 1 ;; esac ;;
        esac ;;
    iw)
        [ "$2" != "${FAIL_IW:-}" ] || exit 1
        if [ -f "$TEST_NET/$2/iw-type" ]; then
            printf 'type '; cat "$TEST_NET/$2/iw-type"
        else
            echo 'type managed'
        fi ;;
    systemctl)
        if [ "${FAIL_SERVICE:-0}" != 0 ] && [ ! -e "$TEST_LOG.service-failed" ]; then
            touch "$TEST_LOG.service-failed"; exit 1
        fi ;;
    rmmod) [ "${2:-}" != "${FAIL_UNLOAD:-}" ] || exit 1 ;;
    sleep) [ -z "${SLEEP_HOOK:-}" ] || "$SLEEP_HOOK" ;;
    modprobe)
        [ -z "${MODPROBE_HOOK:-}" ] || "$MODPROBE_HOOK" "$@" || exit 1
        if [ "${1:-}" = -- ] && [ "${2:-}" = oldwifi ] && [ -n "${REQUIRE_OLD_MODULE:-}" ]; then
            [ "$(cat "$REQUIRE_OLD_MODULE" 2>/dev/null)" = old-module ] || exit 1
        fi
        if [ "${1:-}" = -r ] && [ "${3:-}" = "${UNINDEXED_MODULE:-}" ]; then
            echo "Module ${3} not found" >&2; exit 1
        fi
        if [ "${1:-}" = -- ] && [ "${2:-}" = "${SIGNAL_ON_LOAD:-}" ]; then
            kill -"${TEST_SIGNAL:-TERM}" "$PPID"
            exit 1
        fi
        if [ "${1:-}" = -r ] && [ "${3:-}" = "${FAIL_UNLOAD:-}" ]; then
            exit 1
        fi
        if [ "${1:-}" = -- ] && [ "${2:-}" = "${FAIL_LOAD:-}" ]; then
            exit 1
        fi ;;
esac
exit 0
'''
        for name in ("uname", "mountpoint", "systemd-sysext", "depmod", "udevadm", "modprobe",
                     "systemctl", "timeout", "nmcli", "iw", "date", "sleep", "rmmod"):
            path = self.root / "bin" / name
            path.write_text(mock)
            path.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.root / "bin") + os.pathsep + os.environ["PATH"],
                        TEST_LOG=str(self.log), TEST_NET=str(self.root / "sys/class/net"),
                        WENDYOS_SYSEXT_APPLY_LOCKED="1")

    def run_apply(self, subject="card"):
        result = subprocess.run(["sh", str(self.script), subject], env=self.env,
                                capture_output=True, text=True, check=False)
        calls = self.log.read_text().splitlines()
        return result, calls

    def previous_payload(self):
        previous = self.root / "previous-payload"
        self.payload.rename(previous)
        self.payload.mkdir()
        (self.payload / "modules/test-kernel").mkdir(parents=True)
        (self.payload / "modules/test-kernel/oldwifi.ko").write_text("old-module")
        (self.payload / "modules-load.conf").write_text("oldwifi\n")
        (self.payload / "firmware").mkdir()
        (self.payload / "firmware/card.bin").write_text("old-firmware")
        exposed = self.root / "usr/lib/modules/test-kernel/updates/wendyos/card"
        exposed.mkdir(parents=True)
        old_module = exposed / "oldwifi.ko"
        old_module.symlink_to(self.payload / "modules/test-kernel/oldwifi.ko")
        firmware = self.root / "usr/lib/firmware/card.bin"
        firmware.parent.mkdir(parents=True)
        firmware.symlink_to(self.payload / "firmware/card.bin")
        hook = self.root / "refresh"
        hook.write_text(f"#!/bin/sh\nrm -rf '{exposed}' '{firmware}' '{self.payload}'\n"
                        f"cp -R '{previous}' '{self.payload}'\n"
                        f"rm -rf '{self.root}/usr/lib/wendyos-driver-state'\n")
        hook.chmod(0o755)
        self.env.update(REFRESH_HOOK=str(hook), REQUIRE_OLD_MODULE=str(old_module))
        return old_module, firmware

    def test_real_files_survive_refresh_and_repeated_failed_activation(self):
        old_module, firmware = self.previous_payload()
        self.env["FAIL_SERVICE"] = "1"
        for attempt in range(2):
            (self.root / "commands.log.service-failed").unlink(missing_ok=True)
            result, calls = self.run_apply()
            self.assertNotEqual(result.returncode, 0, result.stderr)
            self.assertIn("activation rolled back", result.stderr)
            self.assertNotIn("rollback incomplete", result.stderr)
            self.assertEqual(old_module.read_text(), "old-module")
            self.assertEqual(firmware.read_text(), "old-firmware")
            self.assertFalse(old_module.is_symlink())
            self.assertEqual(list((self.root / "run").glob("wendyos-driver-plan.*")), [])
            state = self.root / "usr/lib/wendyos-driver-state/card/modules-load.conf"
            self.assertEqual(state.read_text(), "oldwifi\n")

    def test_rolled_back_owner_still_blocks_a_later_conflicting_package(self):
        self.previous_payload()
        (self.root / "data/extensions/enabled/test-kernel/zeta.raw").touch()
        zeta = self.root / "usr/lib/wendyos-driver-payloads/zeta/modules/test-kernel"
        zeta.mkdir(parents=True)
        (zeta / "oldwifi.ko").write_text("conflicting-module")
        self.env["FAIL_SERVICE"] = "1"
        result, _ = self.run_apply("")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("zeta conflicts with package card", result.stderr)
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/zeta/oldwifi.ko").exists())

    def test_capture_failure_preserves_old_exposure_after_refresh(self):
        self.with_wifi()
        old_module, firmware = self.previous_payload()
        self.env["FAIL_CAPTURE"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))
        self.assertEqual(old_module.read_text(), "old-module")
        self.assertEqual(firmware.read_text(), "old-firmware")

    def test_boot_pci_skip_preserves_previous_exposure_after_refresh(self):
        old_module, firmware = self.previous_payload()
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        result, _ = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no matching PCI device", result.stderr)
        self.assertEqual(old_module.read_text(), "old-module")
        self.assertEqual(firmware.read_text(), "old-firmware")
        self.assertFalse(old_module.is_symlink())
        state = self.root / "usr/lib/wendyos-driver-state/card/modules-load.conf"
        self.assertEqual(state.read_text(), "oldwifi\n")

    def test_prior_restore_failure_on_skip_is_reported(self):
        self.previous_payload()
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        self.env["FAIL_DEPMOD"] = "2"
        result, _ = self.run_apply("")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not restore previous exposure", result.stderr)

    def test_kernel_mismatch_preserves_previous_exposure(self):
        old_module, firmware = self.previous_payload()
        (self.root / "usr/lib/extension-release.d/extension-release.card").write_text(
            "WENDYOS_KERNEL=other-kernel\n")
        result, _ = self.run_apply("card")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(old_module.read_text(), "old-module")
        self.assertEqual(firmware.read_text(), "old-firmware")

    def test_malformed_metadata_preserves_previous_exposure(self):
        old_module, firmware = self.previous_payload()
        self.activation.write_text("replace invalid module\n")
        result, _ = self.run_apply("card")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(old_module.read_text(), "old-module")
        self.assertEqual(firmware.read_text(), "old-firmware")

    def test_missing_subject_image_fails_before_refresh(self):
        result, calls = self.run_apply("missing")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no enabled image named 'missing'", result.stderr)
        self.assertFalse(any(c.startswith("systemd-sysext") for c in calls))

        (self.root / "data/extensions/enabled/test-kernel/card.raw").unlink()
        self.log.unlink()
        result, calls = self.run_apply("card")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no enabled image named 'card'", result.stderr)
        self.assertFalse(any(c.startswith("systemd-sysext") for c in calls))

    def test_initial_depmod_failure_preserves_old_exposure(self):
        old_module, firmware = self.previous_payload()
        self.env["FAIL_DEPMOD"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))
        self.assertEqual(old_module.read_text(), "old-module")
        self.assertEqual(firmware.read_text(), "old-firmware")

    def test_incomplete_snapshot_refuses_refresh(self):
        old_module, _ = self.previous_payload()
        state = self.root / "usr/lib/wendyos-driver-state/card"
        state.mkdir(parents=True)
        (state / "files").write_text(str(old_module) + ".missing\n")
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing refresh", result.stderr)
        self.assertFalse(any(c.startswith("systemd-sysext") for c in calls))
        self.assertEqual(old_module.read_text(), "old-module")

    def test_success_records_private_metadata_and_replacement_receipt(self):
        old_module, _ = self.previous_payload()
        result, _ = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(old_module.exists())
        state = self.root / "usr/lib/wendyos-driver-state/card"
        self.assertEqual((state / "modules-load.conf").read_text(), "newwifi\n")
        self.assertIn("oldwifi", (state / "replaced-modules").read_text())
        self.assertTrue((state / "generation").read_text().strip())

    def test_replacement_order(self):
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        operations = [line for line in calls if line.startswith(("rmmod", "modprobe -r", "modprobe -- ", "systemctl"))]
        self.assertEqual(operations, ["rmmod -- oldwifi", "rmmod -- cfg80211",
                                     "modprobe -- newwifi", "modprobe -- btusb",
                                     "systemctl try-restart -- wpa_supplicant.service"])

    def test_loaded_addon_can_unload_after_refresh_removes_its_index_entry(self):
        self.env["UNINDEXED_MODULE"] = "oldwifi"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rmmod -- oldwifi", calls)
        self.assertNotIn("modprobe -r -- oldwifi", calls)
        self.assertIn("modprobe -- newwifi", calls)

    def test_explicit_install_fails_on_absent_hardware(self):
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(line.startswith(("modprobe", "systemctl")) for line in calls))
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card").exists())

    def test_unrelated_install_does_not_reload(self):
        (self.root / "data/extensions/enabled/test-kernel/other.raw").touch()
        result, calls = self.run_apply("other")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(line.startswith(("rmmod", "modprobe -r", "systemctl")) for line in calls))

    def test_unload_failure_does_not_insert_mixed_stack(self):
        self.env["FAIL_UNLOAD"] = "cfg80211"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("prior modules restored", result.stderr)
        self.assertIn("modprobe -- oldwifi", calls)
        self.assertNotIn("modprobe -- newwifi", calls)
        self.assertIn("systemctl try-restart -- wpa_supplicant.service", calls)

    def test_load_failure_unexposes_payload_and_restores_old_stack(self):
        self.backport_dependency_graph()
        self.activation.write_text(self.activation.read_text()+"reload btusb\n")
        (self.payload / "firmware").mkdir()
        (self.payload / "firmware/card.bin").write_text("replacement")
        firmware = self.root / "usr/lib/firmware/card.bin"
        firmware.parent.mkdir(parents=True)
        firmware.write_text("base")
        self.env["FAIL_LOAD"] = "btusb"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("activation rolled back", result.stderr)
        self.assertIn("rmmod -- newwifi", calls)
        self.assertLess(calls.index("modprobe -- cfg80211"), calls.index("modprobe -- brcmfmac"))
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card/newwifi.ko").exists())
        self.assertEqual(firmware.read_text(), "base")

    def test_external_holder_blocks_replacement_before_unload(self):
        holders = self.root / "sys/module/cfg80211/holders"
        holders.mkdir()
        (holders / "unexpected").touch()
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected depends on it", result.stderr)
        self.assertFalse(any(line.startswith(("rmmod", "modprobe -r")) for line in calls))

    def test_failed_rollback_reports_reboot_requirement(self):
        self.backport_dependency_graph(BUSY_ATTEMPTS=100)
        self.activation.write_text(self.activation.read_text()+"reload btusb\n")
        self.env["FAIL_LOAD"] = "btusb"
        result, _ = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rollback incomplete", result.stderr)
        self.assertIn("reboot required", result.stderr)

    def test_failed_rollback_does_not_reexpose_cdi_spec(self):
        self.cdi_spec(self.payload)
        self.backport_dependency_graph(BUSY_ATTEMPTS=100)
        self.activation.write_text(self.activation.read_text()+"reload btusb\n")
        self.env["FAIL_LOAD"] = "btusb"
        result, _ = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rollback incomplete", result.stderr)
        # The module search path is preserved for the surviving graph; the devices are not.
        self.assertTrue((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card/newwifi.ko").is_symlink())
        self.assertFalse(os.path.lexists(self.exposed_cdi()))

    def test_malformed_metadata_fails_before_module_changes(self):
        self.activation.write_text("replace invalid module\n")
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(line.startswith(("modprobe", "systemctl")) for line in calls))

    def test_legacy_addon_loads_without_activation_metadata(self):
        self.activation.unlink()
        (self.root / "usr/lib/modules-load.d/card.conf").write_text("newwifi\n")
        for child in sorted(self.payload.rglob("*"), reverse=True):
            child.unlink() if child.is_file() else child.rmdir()
        self.payload.rmdir()
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)
        self.assertFalse(any(line.startswith(("rmmod", "modprobe -r", "systemctl")) for line in calls))

    def test_alphabetically_first_payload_wins_module_collision(self):
        (self.root / "data/extensions/enabled/test-kernel/zeta.raw").touch()
        zeta = self.root / "usr/lib/wendyos-driver-payloads/zeta"
        (zeta / "modules/test-kernel").mkdir(parents=True)
        (zeta / "modules/test-kernel/newwifi.ko").touch()
        (zeta / "modules-load.conf").write_text("newwifi\n")
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("zeta conflicts with package card", result.stderr)
        self.assertTrue((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card/newwifi.ko").is_symlink())
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/zeta").exists())
        self.assertEqual(calls.count("modprobe -- newwifi"), 1)

    def test_collision_skip_preserves_disjoint_previous_exposure(self):
        old_module, firmware = self.previous_payload()
        (self.root / "data/extensions/enabled/test-kernel/alpha.raw").touch()
        alpha = self.root / "usr/lib/wendyos-driver-payloads/alpha/modules/test-kernel"
        alpha.mkdir(parents=True)
        (alpha / "newwifi.ko").write_text("alpha-module")
        result, _ = self.run_apply("alpha")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("card conflicts with package alpha", result.stderr)
        self.assertEqual(old_module.read_text(), "old-module")
        self.assertEqual(firmware.read_text(), "old-firmware")

    def test_new_package_cannot_take_claim_from_active_package(self):
        old_module, firmware = self.previous_payload()
        # Refresh the same card payload while installing an earlier-named add-on.
        prior_image = self.root / "previous-payload"
        (prior_image / "modules/test-kernel/newwifi.ko").unlink()
        (prior_image / "modules/test-kernel/oldwifi.ko").write_text("old-module")
        (prior_image / "modules-load.conf").write_text("oldwifi\n")
        (prior_image / "firmware").mkdir()
        (prior_image / "firmware/card.bin").write_text("old-firmware")
        (self.root / "data/extensions/enabled/test-kernel/alpha.raw").touch()
        alpha = self.root / "usr/lib/wendyos-driver-payloads/alpha/modules/test-kernel"
        alpha.mkdir(parents=True)
        (alpha / "oldwifi.ko").write_text("alpha-module")
        result, _ = self.run_apply("alpha")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("alpha conflicts with package card", result.stderr)
        self.assertEqual(old_module.read_text(), "old-module")
        self.assertEqual(firmware.read_text(), "old-firmware")
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/alpha").exists())

    def test_dash_and_underscore_module_names_collide(self):
        (self.payload / "modules/test-kernel/newwifi.ko").unlink()
        (self.payload / "modules/test-kernel/shared-name.ko").touch()
        (self.root / "data/extensions/enabled/test-kernel/zeta.raw").touch()
        zeta = self.root / "usr/lib/wendyos-driver-payloads/zeta/modules/test-kernel"
        zeta.mkdir(parents=True)
        (zeta / "shared_name.ko").touch()
        result, _ = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("module:shared_name", result.stderr)

    def test_ineligible_earlier_payload_does_not_reserve_claims(self):
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        (self.root / "data/extensions/enabled/test-kernel/zeta.raw").touch()
        zeta = self.root / "usr/lib/wendyos-driver-payloads/zeta"
        (zeta / "modules/test-kernel").mkdir(parents=True)
        (zeta / "modules/test-kernel/newwifi.ko").touch()
        (zeta / "modules-load.conf").write_text("newwifi\n")
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)
        self.assertTrue((self.root / "usr/lib/modules/test-kernel/updates/wendyos/zeta/newwifi.ko").is_symlink())

    def with_wifi(self):
        (self.root / "sys/class/net/wlan0").mkdir(parents=True, exist_ok=True)
        self.activation.write_text(self.activation.read_text() + "restore-wifi-connection wlan0\n")

    def with_pci_wifi(self):
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        for name, vendor, device in (("wlan0", "0x14e4", "0x43a0"),
                                     ("wlan1", "0x8086", "0x272b")):
            pci = self.root / "sys/bus/pci/devices" / ("0000:01:00.0" if name == "wlan1" else "onboard")
            pci.mkdir(parents=True)
            (pci / "vendor").write_text(vendor + "\n")
            (pci / "device").write_text(device + "\n")
            net = self.root / "sys/class/net" / name
            net.mkdir(parents=True)
            (net / "device").symlink_to(pci)
        (self.root / "sys/module/brcmfmac").mkdir()
        (self.root / "sys/module/brcmfmac_cyw").mkdir()
        brcm_holders = self.root / "sys/module/brcmfmac/holders"
        brcm_holders.mkdir()
        (brcm_holders / "brcmfmac_cyw").touch()
        holders = self.root / "sys/module/cfg80211/holders"
        holders.mkdir()
        (holders / "brcmfmac").touch()
        (holders / "brcmfmac_cyw").touch()
        self.activation.write_text("pci 8086:272b\nreplace brcmfmac_cyw\nreplace brcmfmac\nreplace cfg80211\n"
                                   "restart-service wpa_supplicant.service\nrestore-wifi-pci 8086:272b\n")

    def rename_pci_wifi_on_reload(self, *, rollback=False, missing=False):
        self.with_pci_wifi()
        hook = self.root / "reload-hook"
        hook.write_text('''#!/bin/sh
if [ "$1" = -- ] && [ "$2" = newwifi ]; then
    rm -rf "$TEST_NET/wlan0"
    if [ "${CARD_MISSING:-0}" = 1 ]; then
        rm -rf "$TEST_NET/wlan1"
    else
        mv "$TEST_NET/wlan1" "$TEST_NET/wlan0"
    fi
    # Another card of the same model takes the old name. Model matching alone
    # would reconnect the wrong hardware; the saved PCI path must win.
    mkdir -p "$TEST_NET/wlan1"
    ln -s "$OTHER_CARD" "$TEST_NET/wlan1/device"
elif [ "$1" = -- ] && [ "$2" = brcmfmac ] && [ "${RENAME_ROLLBACK:-0}" = 1 ]; then
    mv "$TEST_NET/wlan0" "$TEST_NET/wlan2"
fi
''')
        hook.chmod(0o755)
        other = self.root / "sys/bus/pci/devices/0000:02:00.0"
        other.mkdir()
        (other / "vendor").write_text("0x8086\n")
        (other / "device").write_text("0x272b\n")
        self.env.update(MODPROBE_HOOK=str(hook), TEST_NET=str(self.root / "sys/class/net"),
                        OTHER_CARD=str(other), CHECK_WIFI_PRESENT="1",
                        RENAME_ROLLBACK=str(int(rollback)), CARD_MISSING=str(int(missing)),
                        CLOCK_STEP="1")

    def additional_pci_interface(self, name, *, role="managed", nm_type="wifi",
                                 managed="yes", uuid="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                                 after_reload=False):
        parent = self.root / ("interface-fixtures" if after_reload else "sys/class/net")
        net = parent / name
        net.mkdir(parents=True)
        (net / "device").symlink_to(self.root / "sys/bus/pci/devices/0000:01:00.0")
        (net / "nm-info").write_text(f"{nm_type}\n{managed}\n")
        (net / "iw-type").write_text(role + "\n")
        (net / "uuid").write_text(uuid + "\n")
        if after_reload:
            hook = self.root / "reload-hook"
            source = hook.read_text() if hook.exists() else "#!/bin/sh\n"
            hook.write_text(source + '''
if [ "$1" = -- ] && [ "$2" = newwifi ]; then
    cp -R "$EXTRA_INTERFACE" "$TEST_NET/$EXTRA_NAME"
fi
''')
            hook.chmod(0o755)
            self.env.update(MODPROBE_HOOK=str(hook), EXTRA_INTERFACE=str(net), EXTRA_NAME=name)
        return net

    def first_pci_activation(self, *, ready=True, delayed=False, role="managed"):
        self.with_pci_wifi()
        # No station or saved connection exists on a first installation.
        net = self.root / "sys/class/net/wlan1"
        fixture = self.root / "new-station"
        net.rename(fixture)
        (fixture / "iw-type").write_text(role + "\n")
        (fixture / "nm-info").write_text("wifi\nno\n")
        hook = self.root / "first-activation-hook"
        hook.write_text('''#!/bin/sh
if [ "$1" = -- ] && [ "$2" = newwifi ]; then
    rm -rf "$TEST_NET/wlan0"
    [ "${READY_ON_LOAD:-0}" = 0 ] || cp -R "$STATION_FIXTURE" "$TEST_NET/wlan7"
elif [ "$1" = -- ] && [ "$2" = brcmfmac ]; then
    mkdir -p "$TEST_NET/wlan0"
fi
''')
        hook.chmod(0o755)
        self.env.update(MODPROBE_HOOK=str(hook), STATION_FIXTURE=str(fixture),
                        READY_ON_LOAD=str(int(ready and not delayed)))
        if delayed:
            sleeper = self.root / "delayed-station"
            sleeper.write_text('''#!/bin/sh
[ -d "$TEST_NET/wlan7" ] || cp -R "$STATION_FIXTURE" "$TEST_NET/wlan7"
''')
            sleeper.chmod(0o755)
            self.env["SLEEP_HOOK"] = str(sleeper)

    def backport_dependency_graph(self, **flags):
        """Model observed kmod implicit loads and sysfs holder ownership."""
        self.first_pci_activation(ready=False)
        for mod in ('backdep', 'cfg80211', 'compat', 'lateleaf'):
            (self.payload / f'modules/test-kernel/{mod}.ko').touch()
        model = self.root / 'module-model.py'
        model.write_text(r"""#!/usr/bin/env python3
import os, shutil, sys
from pathlib import Path
root=Path(os.environ['MODEL_ROOT']); modules=root/'sys/module'; net=root/'sys/class/net'
mode,*args=sys.argv[1:]
def add(name, deps=(), backport=False):
    path=modules/name; path.mkdir(exist_ok=True); (path/'holders').mkdir(exist_ok=True)
    if backport: (path/'backport').touch()
    for dep in deps:
        (modules/dep/'holders').mkdir(parents=True,exist_ok=True)
        (modules/dep/'holders'/name).touch()
def remove(name):
    path=modules/name
    if list((path/'holders').glob('*')): return 1
    if name=='backdep':
        counter=root/'busy'; n=int(counter.read_text()) if counter.exists() else 0
        if n<int(os.environ.get('BUSY_ATTEMPTS','0')):
            counter.write_text(str(n+1)); return 1
    shutil.rmtree(path,ignore_errors=True)
    for holder in modules.glob('*/holders/'+name): holder.unlink()
    return 0
def deps():
    add('compat'); add('cfg80211',('compat',),True); add('backdep',('cfg80211',))
if mode=='rmmod':
    sys.exit(remove(args[-1]))
if mode=='helper-race':
    if not (root/'helper-raced').exists():
        deps(); add('lateleaf',('backdep',)); (root/'helper-raced').touch()
    sys.exit(0)
if mode=='tick':
    if os.environ.get('ASYNC_LEAF') and not (root/'late-loaded').exists():
        if (root/'usr/lib/modules/test-kernel/updates/wendyos/card/cfg80211.ko').exists(): sys.exit(0)
        counter=root/'helper-ticks'; n=int(counter.read_text()) if counter.exists() else 0
        counter.write_text(str(n+1))
        if n>=4:
            exposed=root/'usr/lib/modules/test-kernel/updates/wendyos/card/cfg80211.ko'
            assert not exposed.exists(), 'candidate lookup still exposed'
            deps(); add('lateleaf',('backdep',)); (root/'late-loaded').touch()
            (root/'proc/333/comm').unlink()
    sys.exit(0)
if not args or args[0]=='--dry-run': sys.exit(0)
if args[0]=='-r':
    # kmod removes the requested leaf, but may leave the implicit backport core.
    if remove(args[-1]): sys.exit(1)
    if args[-1]=='newwifi': remove('backdep')
    sys.exit(0)
name=args[-1]
if name==os.environ.get('FAIL_LOAD'): sys.exit(1)
if name=='newwifi':
    shutil.rmtree(net/'wlan0',ignore_errors=True)
    deps()
    if os.environ.get('FOREIGN_HOLDER'):
        add('foreign',('cfg80211',))
    if os.environ.get('FAIL_AFTER_DEPS'): sys.exit(1)
    add(name,('backdep',))
    if os.environ.get('ASYNC_LEAF'):
        (root/'proc/333').mkdir(exist_ok=True)
        (root/'proc/333/comm').write_text('kmod\n')
elif name in ('brcmfmac','brcmfmac_cyw'):
    if (modules/'cfg80211/backport').exists(): sys.exit(1)
    add(name)
    if name=='brcmfmac': (net/'wlan0').mkdir(exist_ok=True)
else:
    add(name)
""")
        model.chmod(0o755)
        hook=self.root/'dependency-hook'
        hook.write_text(f'#!/bin/sh\nexec python3 "{model}" modprobe "$@"\n')
        hook.chmod(0o755)
        rmmod=self.root/'bin/rmmod'
        rmmod.write_text(f'#!/bin/sh\nprintf "rmmod %s\\n" "$*" >> "$TEST_LOG"\nexec python3 "{model}" rmmod "$@"\n')
        tick=self.root/'dependency-tick'
        tick.write_text(f'#!/bin/sh\nexec python3 "{model}" tick\n')
        tick.chmod(0o755)
        self.env.update(MODEL_ROOT=str(self.root), MODPROBE_HOOK=str(hook), SLEEP_HOOK=str(tick),
                        **{key:str(value) for key,value in flags.items()})

    def assert_dependency_rollback(self, result, calls):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('activation rolled back and prior modules restored', result.stderr)
        self.assertNotIn('rollback incomplete', result.stderr)
        self.assertFalse((self.root/'sys/module/cfg80211/backport').exists())
        self.assertTrue((self.root/'sys/class/net/wlan0').exists())
        for module in ('newwifi','backdep','lateleaf'):
            self.assertFalse((self.root/'sys/module'/module).exists())

    def test_readiness_rollback_unloads_implicit_backport_dependencies(self):
        self.backport_dependency_graph()
        result,calls=self.run_apply()
        self.assert_dependency_rollback(result,calls)
        self.assertIn('rmmod -- cfg80211',calls)
        self.assertIn('rmmod -- compat',calls)
        self.assertFalse((self.root/'sys/module/compat').exists())

    def test_partial_modprobe_failure_unloads_unjournalled_dependencies(self):
        self.backport_dependency_graph(FAIL_AFTER_DEPS=1)
        result,calls=self.run_apply()
        self.assert_dependency_rollback(result,calls)
        self.assertIn('modprobe newwifi failed',result.stderr)
        self.assertNotIn('modprobe -r -- newwifi',calls)

    def test_rollback_retries_transient_busy_candidate(self):
        self.backport_dependency_graph(BUSY_ATTEMPTS=2)
        result,calls=self.run_apply()
        self.assert_dependency_rollback(result,calls)
        self.assertGreaterEqual(calls.count('rmmod -- backdep'),3)

    def test_rollback_rescans_late_autoloaded_payload_leaf(self):
        self.backport_dependency_graph(ASYNC_LEAF=1)
        result,calls=self.run_apply()
        self.assert_dependency_rollback(result,calls)
        self.assertTrue((self.root/'late-loaded').exists())
        self.assertIn('rmmod -- lateleaf',calls)

    def test_rollback_rechecks_modules_after_last_helper_exits(self):
        self.backport_dependency_graph()
        model=self.root/'module-model.py'
        self.script.write_text(self.script.read_text().replace(
            'module_helpers_active() (',
            f'module_helpers_active() (\n    python3 "{model}" helper-race'))
        result,calls=self.run_apply()
        self.assert_dependency_rollback(result,calls)
        self.assertTrue((self.root/'helper-raced').exists())
        self.assertIn('rmmod -- lateleaf',calls)

    def test_rollback_preserves_preexisting_nonreplaced_payload_module(self):
        self.backport_dependency_graph()
        (self.root/'sys/module/compat').mkdir()
        result,calls=self.run_apply()
        self.assert_dependency_rollback(result,calls)
        self.assertTrue((self.root/'sys/module/compat').exists())
        self.assertNotIn('rmmod -- compat',calls)

    def test_rollback_waits_for_configured_helper_alias_and_fails_closed(self):
        self.backport_dependency_graph()
        (self.root/'proc/sys/kernel/modprobe').write_text('/usr/sbin/custom-module-loader\n')
        (self.root/'proc/444').mkdir()
        (self.root/'proc/444/comm').write_text('custom-module-l\n')
        result,calls=self.run_apply()
        self.assertNotEqual(result.returncode,0)
        self.assertIn('module helpers did not quiesce during rollback',result.stderr)
        self.assertIn('rollback incomplete',result.stderr)
        self.assertNotIn('modprobe -- brcmfmac',calls)
        self.assertTrue((self.root/'proc/444/comm').exists())

    def test_rollback_never_unloads_foreign_holder_or_restores_incompatible_base(self):
        self.backport_dependency_graph(FOREIGN_HOLDER=1)
        result,calls=self.run_apply()
        self.assertNotEqual(result.returncode,0)
        self.assertIn('rollback could not unload candidate module cfg80211',result.stderr)
        self.assertIn('activation rollback incomplete',result.stderr)
        self.assertNotIn('modprobe -- brcmfmac',calls)
        self.assertNotIn('rmmod -- foreign',calls)
        self.assertTrue((self.root/'sys/module/foreign').exists())
        self.assertTrue((self.root/'usr/lib/modules/test-kernel/updates/wendyos/card/cfg80211.ko').exists())

    def test_first_pci_activation_requires_station_without_association_or_nm_ownership(self):
        self.first_pci_activation()
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("iw dev wlan7 info", calls)
        self.assertEqual(self.restores(calls), [])
        self.assertFalse(any("GENERAL.STATE" in c for c in calls))
        self.assertFalse((self.root / "sys/class/net/wlan0").exists())

    def test_first_pci_activation_waits_for_delayed_station(self):
        self.first_pci_activation(delayed=True)
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls.count("sleep 1"), 1)
        self.assertIn("iw dev wlan7 info", calls)
        self.assertEqual(self.restores(calls), [])

    def assert_readiness_rollback(self, result, calls):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no station interface appeared", result.stderr)
        self.assertIn("activation rolled back", result.stderr)
        self.assertNotIn("rollback incomplete", result.stderr)
        self.assertIn("modprobe -- brcmfmac", calls)
        self.assertIn("modprobe -- brcmfmac_cyw", calls)
        self.assertTrue((self.root / "sys/class/net/wlan0").exists())
        self.assertEqual(self.restores(calls), [])
        self.assertLessEqual(calls.count("sleep 1"), 10)
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card/newwifi.ko").exists())

    def test_first_pci_activation_probe_failure_rolls_back_onboard_wifi(self):
        self.first_pci_activation(ready=False)
        self.assert_readiness_rollback(*self.run_apply())

    def test_first_pci_activation_rejects_nonstation_interface(self):
        self.first_pci_activation(role="NAN")
        self.assert_readiness_rollback(*self.run_apply())

    def test_first_pci_activation_retries_kernel_inspection_failure(self):
        self.first_pci_activation()
        self.env["FAIL_IW"] = "wlan7"
        self.assert_readiness_rollback(*self.run_apply())

    def test_pci_readiness_requires_every_matched_card(self):
        self.first_pci_activation()
        other = self.root / "sys/bus/pci/devices/0000:02:00.0"
        other.mkdir()
        (other / "vendor").write_text("0x8086\n")
        (other / "device").write_text("0x272b\n")
        result, calls = self.run_apply()
        self.assert_readiness_rollback(result, calls)
        self.assertIn(str(other), result.stderr)

    def test_pci_readiness_rejects_replacement_card_of_same_model(self):
        self.first_pci_activation()
        hook = self.root / "first-activation-hook"
        card = self.root / "sys/bus/pci/devices/0000:01:00.0"
        other = card.with_name("0000:02:00.0")
        hook.write_text(hook.read_text() + f'''
if [ "$1" = -- ] && [ "$2" = newwifi ]; then
    mv '{card}' '{other}'
    rm "$TEST_NET/wlan7/device"
    ln -s '{other}' "$TEST_NET/wlan7/device"
fi
''')
        self.assert_readiness_rollback(*self.run_apply())

    def test_pci_readiness_uses_shared_wall_clock_deadline(self):
        self.first_pci_activation(ready=False)
        self.env["CLOCK_STEP"] = "3"
        result, calls = self.run_apply()
        self.assert_readiness_rollback(result, calls)
        self.assertLess(calls.count("sleep 1"), 10)

    def test_pi_without_card_never_unloads_onboard_wifi(self):
        self.first_pci_activation(ready=False)
        (self.root / "sys/bus/pci/devices/0000:01:00.0/device").write_text("0x1234\n")
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no matching PCI device", result.stderr)
        self.assertFalse(any(c.startswith(("modprobe", "rmmod")) for c in calls))
        self.assertTrue((self.root / "sys/class/net/wlan0").exists())

    def test_pci_capture_ignores_nonstation_and_unmanaged_profiles(self):
        self.with_pci_wifi()
        self.additional_pci_interface("wnanndi0", nm_type="generic", managed="no", role="NAN")
        self.additional_pci_interface("ap0", role="AP")
        self.additional_pci_interface("mon0", role="monitor")
        self.additional_pci_interface("unmanaged0", managed="no")
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        captures = [c for c in calls if c.startswith("nmcli ") and "GENERAL.CON-UUID" in c]
        self.assertEqual(captures, ["nmcli --wait 5 -g GENERAL.CON-UUID device show wlan1"])
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan1", self.restores(calls)[0])

    def test_pci_capture_rejects_multiple_active_stations_before_unload(self):
        self.with_pci_wifi()
        self.additional_pci_interface("wlan2")
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("multiple active stations", result.stderr)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))
        self.assertEqual(self.restores(calls), [])

    def test_pci_capture_ignores_nan_absent_from_networkmanager(self):
        self.with_pci_wifi()
        self.additional_pci_interface("wanan0", role="Unknown mode (13)")
        self.env["FAIL_ROLE"] = "wanan0"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith("nmcli ") and "wanan0" in c for c in calls))
        self.assertEqual(len(self.restores(calls)), 1)

    def test_renamed_pci_restore_ignores_nan_absent_from_networkmanager(self):
        self.rename_pci_wifi_on_reload()
        self.additional_pci_interface("wanan0", role="Unknown mode (13)", after_reload=True)
        self.env["FAIL_ROLE"] = "wanan0"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith("nmcli ") and "wanan0" in c for c in calls))
        self.assertIn("ifname wlan0", self.restores(calls)[0])

    def test_pci_restore_prefers_saved_station_name(self):
        self.with_pci_wifi()
        self.additional_pci_interface("wlan2", uuid="--")
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan1", self.restores(calls)[0])

    def test_pci_restore_ignores_virtual_interface_recreated_after_reload(self):
        self.with_pci_wifi()
        self.additional_pci_interface("wnanndi0", nm_type="generic", managed="no",
                                      role="NAN", after_reload=True)
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan1", self.restores(calls)[0])

    def test_renamed_pci_restore_ignores_recreated_ap(self):
        self.rename_pci_wifi_on_reload()
        self.additional_pci_interface("ap0", role="AP", after_reload=True)
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan0", self.restores(calls)[0])

    def test_pci_restore_does_not_prefer_saved_name_reused_by_ap_on_same_card(self):
        self.rename_pci_wifi_on_reload()
        hook = self.root / "reload-hook"
        hook.write_text(hook.read_text() + '''
if [ "$1" = -- ] && [ "$2" = newwifi ]; then
    rm "$TEST_NET/wlan1/device"
    ln -s "$TEST_NET/wlan0/device" "$TEST_NET/wlan1/device"
    echo AP > "$TEST_NET/wlan1/iw-type"
    # Keep the second card operational after its old name becomes an AP.
    mkdir -p "$TEST_NET/wlan3"
    ln -s "$OTHER_CARD" "$TEST_NET/wlan3/device"
fi
''')
        self.env["CLOCK_STEP"] = "0"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan0", self.restores(calls)[0])

    def test_renamed_pci_restore_retries_station_inspection_during_rediscovery(self):
        self.rename_pci_wifi_on_reload()
        self.env["DELAY_ROLE"] = "wlan0"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "commands.log.role-delayed").exists())
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan0", self.restores(calls)[0])

    def test_renamed_pci_rollback_ignores_recreated_nan(self):
        self.rename_pci_wifi_on_reload(rollback=True)
        self.additional_pci_interface("wnanndi0", nm_type="generic", managed="no",
                                      role="NAN", after_reload=True)
        self.env["FAIL_SERVICE"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("prior modules restored", result.stderr)
        self.assertNotIn("rollback incomplete", result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan2", self.restores(calls)[0])

    def test_renamed_pci_restore_rejects_ambiguous_stations(self):
        self.rename_pci_wifi_on_reload()
        self.additional_pci_interface("wlan2", uuid="--", after_reload=True)
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not restore wlan1", result.stderr)
        self.assertEqual(self.restores(calls), [])

    def test_pci_restore_never_substitutes_nonstation_interface(self):
        self.rename_pci_wifi_on_reload(missing=True)
        self.additional_pci_interface("ap0", role="AP", after_reload=True)
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.restores(calls), [])

    def test_pci_capture_nm_inspection_failure_prevents_unload(self):
        self.with_pci_wifi()
        self.env["FAIL_ROLE"] = "wlan1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot inspect wlan1", result.stderr)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))

    def test_pci_capture_kernel_inspection_failure_prevents_unload(self):
        self.with_pci_wifi()
        self.env["FAIL_IW"] = "wlan1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot inspect wlan1", result.stderr)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))

    def restores(self, calls):
        return [c for c in calls if c.startswith("nmcli --wait") and " connection up " in c]

    def test_boot_skips_absent_hardware(self):
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith("modprobe") for c in calls))

    def test_explicit_install_fails_on_collision(self):
        (self.root / "data/extensions/enabled/test-kernel/zeta.raw").touch()
        zeta = self.root / "usr/lib/wendyos-driver-payloads/zeta/modules/test-kernel"
        zeta.mkdir(parents=True)
        (zeta / "newwifi.ko").touch()
        result, _ = self.run_apply("zeta")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("zeta conflicts with package card", result.stderr)

    def test_wifi_restored_after_partial_unload_failure(self):
        self.with_wifi()
        self.env["FAIL_UNLOAD"] = "cfg80211"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertLess(calls.index("modprobe -- oldwifi"), calls.index(self.restores(calls)[0]))
        self.assertIn("prior modules restored", result.stderr)

    def test_pci_wifi_restore_ignores_onboard_interface(self):
        self.with_pci_wifi()
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rmmod -- brcmfmac_cyw", calls)
        self.assertIn("rmmod -- brcmfmac", calls)
        self.assertLess(calls.index("rmmod -- brcmfmac_cyw"), calls.index("rmmod -- brcmfmac"))
        self.assertLess(calls.index("rmmod -- brcmfmac"), calls.index("rmmod -- cfg80211"))
        self.assertIn("nmcli --wait 5 -g GENERAL.CON-UUID device show wlan1", calls)
        self.assertNotIn("nmcli --wait 5 -g GENERAL.CON-UUID device show wlan0", calls)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan1", self.restores(calls)[0])

    def test_pci_wifi_capture_failure_prevents_onboard_unload(self):
        self.with_pci_wifi()
        self.env["FAIL_CAPTURE"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot capture wlan1", result.stderr)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))

    def test_pci_capture_rejects_name_bound_profile_before_rename(self):
        self.rename_pci_wifi_on_reload()
        self.env["PROFILE_INTERFACE_NAME"] = "wlan1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("restricted by interface name", result.stderr)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))
        self.assertEqual(self.restores(calls), [])
        self.assertTrue((self.root / "sys/class/net/wlan1").exists())
        self.assertFalse(any("connection modify" in c for c in calls))

    def test_pci_capture_rejects_name_match_profile_before_unload(self):
        self.with_pci_wifi()
        self.env["PROFILE_MATCH_INTERFACE_NAME"] = "wlan1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("restricted by interface name", result.stderr)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))
        self.assertEqual(self.restores(calls), [])

    def test_pci_capture_binding_query_failure_prevents_unload(self):
        self.with_pci_wifi()
        self.env["FAIL_BINDING_QUERY"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot inspect wlan1 profile binding", result.stderr)
        self.assertFalse(any(c.startswith("rmmod") for c in calls))
        self.assertEqual(self.restores(calls), [])

    def test_named_interface_restore_keeps_name_bound_profile_support(self):
        self.with_wifi()
        self.env["PROFILE_INTERFACE_NAME"] = "wlan0"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan0", self.restores(calls)[0])
        self.assertFalse(any("connection.interface-name" in c for c in calls))

    def test_pci_wifi_restore_accepts_uppercase_pci_id(self):
        self.with_pci_wifi()
        self.activation.write_text(self.activation.read_text().replace(
            "restore-wifi-pci 8086:272b", "restore-wifi-pci 8086:272B"))
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan1", self.restores(calls)[0])

    def test_pci_restore_rechecks_identity_after_nm_readiness(self):
        self.with_pci_wifi()
        other = self.root / "sys/bus/pci/devices/onboard"
        hook = self.root / "swap-after-readiness"
        hook.write_text(f"#!/bin/sh\n[ \"$1\" != wlan1 ] || ln -sfn '{other}' '{self.root}/sys/class/net/wlan1/device'\n")
        hook.chmod(0o755)
        self.env["STATE_HOOK"] = str(hook)
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not restore", result.stderr)
        self.assertEqual(self.restores(calls), [])

    def test_oversized_metadata_fails_before_module_changes(self):
        self.activation.write_text("#" + "x" * 65536)
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("oversized activation metadata", result.stderr)
        self.assertFalse(any(c.startswith(("modprobe ", "rmmod ")) for c in calls))

    def test_excessive_metadata_lines_fail_before_module_changes(self):
        self.activation.write_text("replace oldwifi\n" * 257)
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("malformed activation metadata", result.stderr)
        self.assertFalse(any(c.startswith(("modprobe ", "rmmod ")) for c in calls))

    def test_pci_wifi_restore_resolves_renamed_card(self):
        self.rename_pci_wifi_on_reload()
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("device show wlan1", next(c for c in calls if "GENERAL.CON-UUID" in c))
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan0", self.restores(calls)[0])

    def test_pci_wifi_rollback_resolves_card_again(self):
        self.rename_pci_wifi_on_reload(rollback=True)
        self.env["FAIL_SERVICE"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("prior modules restored", result.stderr)
        self.assertNotIn("rollback incomplete", result.stderr)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("ifname wlan2", self.restores(calls)[0])

    def test_missing_pci_wifi_never_restores_another_card(self):
        self.rename_pci_wifi_on_reload(missing=True)
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not restore wlan1", result.stderr)
        self.assertEqual(self.restores(calls), [])

    def test_wifi_restored_after_payload_index_failure(self):
        self.with_wifi()
        self.env["FAIL_DEPMOD"] = "2"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertIn("activation rolled back", result.stderr)
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card/newwifi.ko").exists())

    def test_wifi_restored_after_module_load_failure(self):
        self.with_wifi()
        self.env["FAIL_LOAD"] = "btusb"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.restores(calls)), 1)
        self.assertLess(calls.index("modprobe -- oldwifi"), calls.index(self.restores(calls)[0]))

    def test_failed_capture_prevents_unload(self):
        self.with_wifi()
        self.env["FAIL_CAPTURE"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cannot capture wlan0", result.stderr)
        self.assertFalse(any(c.startswith(("rmmod", "modprobe -r")) for c in calls))

    def test_first_install_without_interface_needs_no_capture(self):
        self.with_wifi()
        (self.root / "sys/class/net/wlan0").rmdir()
        self.env["FAIL_CAPTURE"] = "1"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith("nmcli") for c in calls))

    def test_disconnected_interface_needs_no_restoration(self):
        self.with_wifi()
        self.env["CONNECTION_UUID"] = "--"
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.restores(calls), [])

    def test_failed_reconnect_rolls_back_and_restores_old_connection(self):
        self.with_wifi()
        self.env["FAIL_RESTORE"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.restores(calls)), 2)
        self.assertIn("modprobe -- oldwifi", calls)
        self.assertIn("activation rolled back", result.stderr)

    def test_reconnect_retries_when_nm_rediscovers_recreated_device(self):
        self.with_wifi()
        self.env.update(FAIL_RESTORE="1", REDISCOVER_DEVICE="1")
        result, calls = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.restores(calls)), 2)
        self.assertNotIn("modprobe -- oldwifi", calls)

    def test_failed_reconnect_during_rollback_reports_incomplete(self):
        self.with_wifi()
        self.env.update(FAIL_LOAD="btusb", FAIL_RESTORE="1")
        result, _ = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rollback incomplete", result.stderr)
        self.assertNotIn("activation rolled back", result.stderr)

    def test_wifi_deadline_exhaustion_is_failure(self):
        self.with_wifi()
        self.env["CLOCK_STEP"] = "30"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not restore wlan0", result.stderr)
        self.assertEqual(self.restores(calls), [])

    def test_both_rollback_paths_report_depmod_failure(self):
        for cause in ("expose", "load"):
            with self.subTest(cause=cause):
                counter = self.root / "commands.log.depmod-count"
                counter.unlink(missing_ok=True)
                self.env["FAIL_DEPMOD"] = "2 3" if cause == "expose" else "3"
                self.env["FAIL_LOAD"] = "btusb" if cause == "load" else ""
                result, calls = self.run_apply()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("injected depmod failure 3", result.stderr)
                self.assertIn("could not rebuild module index during rollback", result.stderr)
                self.assertIn("rollback incomplete", result.stderr)
                self.assertNotIn("activation rolled back", result.stderr)
                # A failed index closure cannot safely restore the base graph.
                self.assertNotIn("modprobe -- oldwifi", calls)

    def test_signals_exit_without_claiming_rollback(self):
        for signal, status in (("HUP", 129), ("INT", 130), ("TERM", 143)):
            with self.subTest(signal=signal):
                self.env.update(SIGNAL_ON_LOAD="btusb", TEST_SIGNAL=signal)
                result, _ = self.run_apply()
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn("interrupted", result.stderr)
                self.assertIn("reboot required", result.stderr)
                self.assertNotIn("activation rolled back", result.stderr)
                self.assertEqual(list((self.root / "run").glob("wendyos-driver-plan.*")), [])

    def test_option_shaped_service_is_rejected(self):
        self.activation.write_text("restart-service --help\n")
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("malformed activation metadata", result.stderr)
        self.assertFalse(any(c.startswith("systemctl") for c in calls))

    def test_service_failure_restores_wifi_during_rollback(self):
        self.with_wifi()
        self.env["FAIL_SERVICE"] = "1"
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("modprobe -- oldwifi", calls)
        self.assertEqual(len(self.restores(calls)), 1)

    def cdi_spec(self, payload, text="new-spec"):
        spec = payload / "cdi/wendy.sh/test.json"
        spec.parent.mkdir(parents=True)
        spec.write_text(text)
        return spec

    def exposed_cdi(self):
        return self.root / "usr/lib/wendyos-cdi/wendy.sh/test.json"

    def test_cdi_spec_exposed_when_active(self):
        spec = self.cdi_spec(self.payload)
        result, _ = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.exposed_cdi().is_symlink())
        self.assertEqual(self.exposed_cdi().resolve(), spec.resolve())

    def test_same_cdi_kind_collision_skips_second_package(self):
        spec = self.cdi_spec(self.payload)
        (self.root / "data/extensions/enabled/test-kernel/card2.raw").touch()
        card2 = self.root / "usr/lib/wendyos-driver-payloads/card2"
        (card2 / "modules/test-kernel").mkdir(parents=True)
        (card2 / "modules/test-kernel/otherwifi.ko").touch()
        (card2 / "modules-load.conf").write_text("otherwifi\n")
        (self.root / "usr/lib/wendyos-driver-activation.d/card2.conf").write_text("pci 8086:272b\n")
        self.cdi_spec(card2)
        result, _ = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("card2 conflicts with package card on cdi:wendy.sh/test", result.stderr)
        self.assertEqual(self.exposed_cdi().resolve(), spec.resolve())
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card2").exists())

    def refresh_discards_exposure(self):
        hook = self.root / "refresh"
        hook.write_text(f"#!/bin/sh\nrm -rf '{self.exposed_cdi()}' "
                        f"'{self.root}/usr/lib/modules/test-kernel/updates/wendyos' "
                        f"'{self.root}/usr/lib/wendyos-driver-state'\n")
        hook.chmod(0o755)
        self.env["REFRESH_HOOK"] = str(hook)

    def add_other_driver(self, name):
        (self.root / f"data/extensions/enabled/test-kernel/{name}.raw").touch()
        other = self.payload.parent / name
        (other / "modules/test-kernel").mkdir(parents=True)
        (other / "modules/test-kernel/other.ko").touch()
        (other / "modules-load.conf").write_text("other\n")
        return other

    def test_new_package_cannot_take_cdi_kind_from_active_package(self):
        self.cdi_spec(self.payload, "active")
        self.refresh_discards_exposure()
        result, _ = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.cdi_spec(self.add_other_driver("alpha"))
        result, _ = self.run_apply("alpha")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("alpha conflicts with package card on cdi:wendy.sh/test", result.stderr)
        self.assertEqual(self.exposed_cdi().read_text(), "active")

    def test_unrelated_install_preserves_only_previously_active_cdi(self):
        spec = self.cdi_spec(self.payload, "active")
        self.activation.write_text("pci 8086:1234\npci 8086:272B\n")
        self.refresh_discards_exposure()
        result, _ = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        # A refresh can change the payload even though this run skips activation.
        with (self.root / "refresh").open("a") as hook:
            hook.write(f"echo untested > '{spec}'\n")
        self.log.write_text("")
        self.add_other_driver("other")
        result, calls = self.run_apply("other")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("modprobe -- newwifi", calls)
        self.assertEqual(self.exposed_cdi().read_text(), "active")

    def test_lost_pci_match_drops_cdi_but_keeps_module_recovery(self):
        self.cdi_spec(self.payload)
        self.refresh_discards_exposure()
        result, _ = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        for _ in range(2):
            result, _ = self.run_apply("")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("no matching PCI device", result.stderr)
            self.assertFalse(os.path.lexists(self.exposed_cdi()))
            files = (self.root / "usr/lib/wendyos-driver-state/card/files").read_text()
            self.assertNotIn(str(self.exposed_cdi()), files)
            self.assertIn("newwifi.ko", files)

    def check_cdi_replacement(self, name):
        self.cdi_spec(self.payload, "old")
        self.refresh_discards_exposure()
        result, _ = self.run_apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        (self.activation.parent / f"{name}.conf").write_text("pci 8086:1234\n")
        self.cdi_spec(self.add_other_driver(name), "replacement")
        result, _ = self.run_apply(name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.exposed_cdi().read_text(), "replacement")

    def test_cdi_replacement_sorts_before_absent_provider(self):
        self.check_cdi_replacement("alpha")

    def test_cdi_replacement_sorts_after_absent_provider(self):
        self.check_cdi_replacement("second")

    def test_unrelated_install_does_not_advertise_failed_cdi_provider(self):
        self.cdi_spec(self.payload)
        self.refresh_discards_exposure()
        self.env["FAIL_LOAD"] = "newwifi"
        result, _ = self.run_apply("")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("activation rolled back", result.stderr)
        self.assertFalse(os.path.lexists(self.exposed_cdi()))
        self.add_other_driver("other")
        self.log.write_text("")
        result, calls = self.run_apply("other")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- other", calls)
        self.assertNotIn("modprobe -- newwifi", calls)
        self.assertFalse(os.path.lexists(self.exposed_cdi()))
        self.assertFalse((self.root / "usr/lib/wendyos-driver-state/card/files").exists())

    def test_cdi_not_visible_during_failed_module_load(self):
        self.cdi_spec(self.payload)
        hook = self.root / "observe"
        marker = self.root / "visible"
        hook.write_text(f"""#!/bin/sh
if [ "$1" = -- ] && [ "$2" = newwifi ] && [ -f '{self.exposed_cdi()}' ]; then
    touch '{marker}'
fi
""")
        hook.chmod(0o755)
        self.env.update(MODPROBE_HOOK=str(hook), FAIL_LOAD="newwifi")
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("modprobe -- newwifi", calls)
        self.assertFalse(marker.exists())
        self.assertFalse(os.path.lexists(self.exposed_cdi()))

    def test_cdi_publication_failure_rolls_back_activation(self):
        self.cdi_spec(self.payload)
        self.exposed_cdi().parent.parent.mkdir()
        self.exposed_cdi().parent.touch()
        result, calls = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("modprobe -- newwifi", calls)
        self.assertIn("activation rolled back", result.stderr)
        self.assertFalse((self.root / "usr/lib/wendyos-driver-state/card/files").exists())
        self.assertFalse((self.root / "usr/lib/modules/test-kernel/updates/wendyos/card/newwifi.ko").exists())

    def test_prior_cdi_exposure_survives_failed_refresh(self):
        self.with_wifi()
        old_module, firmware = self.previous_payload()
        old_spec = self.cdi_spec(self.payload, "old-spec")
        self.exposed_cdi().parent.mkdir(parents=True)
        self.exposed_cdi().symlink_to(old_spec)
        state = self.root / "usr/lib/wendyos-driver-state/card"
        state.mkdir(parents=True)
        (state / "files").write_text(f"{old_module}\n{firmware}\n{self.exposed_cdi()}\n")
        with (self.root / "refresh").open("a") as hook:
            hook.write(f"rm -f '{self.exposed_cdi()}'\n")
        self.env["FAIL_CAPTURE"] = "1"
        result, _ = self.run_apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("reboot required", result.stderr)
        self.assertFalse(self.exposed_cdi().is_symlink())
        self.assertEqual(self.exposed_cdi().read_text(), "old-spec")

    def test_late_run_exposes_cdi_spec(self):
        self.with_builtin()
        self.cdi_spec(self.payload)
        device = self.root / "sys/bus/pci/devices/card/device"
        device.write_text("0x1234\n")
        result, _ = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(os.path.lexists(self.exposed_cdi()))
        device.write_text("0x272b\n")
        result, _ = self.run_late()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.exposed_cdi().is_symlink())

    def with_builtin(self, conf="version 1.0\npci 8086:272b\n", raw=True):
        (self.root / "data/extensions/enabled/test-kernel/card.raw").unlink()
        bundled = self.root / "opt/wendyos/builtin-drivers"
        bundled.mkdir(parents=True, exist_ok=True)
        if raw:
            (bundled / "card.raw").touch()
        if conf is not None:
            (bundled / "card.conf").write_text(conf)

    def reset_builtin(self):
        # Undo a previous with_builtin() so each subTest starts from the setUp state.
        bundled = self.root / "opt/wendyos/builtin-drivers"
        for leftover in bundled.glob("*") if bundled.is_dir() else []:
            leftover.unlink()
        (self.root / "data/extensions/enabled/test-kernel/card.raw").touch()

    def linked(self):
        return sorted(p.name for p in (self.root / "run/extensions").iterdir())

    def run_late(self, name="card"):
        result = subprocess.run(["sh", str(self.script), "--late", name], env=self.env,
                                capture_output=True, text=True, check=False)
        return result, self.log.read_text().splitlines()

    def test_late_skips_active_payload(self):
        self.with_builtin()
        state = self.root / "usr/lib/wendyos-driver-state/card"
        state.mkdir(parents=True)
        (state / "files").touch()
        result, calls = self.run_late()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith("systemd-sysext") for c in calls))

    def test_late_skips_disabled(self):
        self.with_builtin()
        disabled = self.root / "data/extensions/disabled"
        disabled.mkdir(parents=True)
        (disabled / "card").touch()
        result, calls = self.run_late()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith("systemd-sysext") for c in calls))

    def test_late_marker_does_not_block_staged_data_copy(self):
        disabled = self.root / "data/extensions/disabled"
        disabled.mkdir(parents=True)
        (disabled / "card").touch()
        result, calls = self.run_late()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)

    def test_late_activates_like_subject(self):
        self.with_builtin()
        result, calls = self.run_late()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)

    def test_late_rejects_bad_name(self):
        result, _ = self.run_late("../x")
        self.assertNotEqual(result.returncode, 0)

    def test_builtin_without_card_never_merges(self):
        self.with_builtin()
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith(("systemd-sysext", "depmod")) for c in calls))
        self.assertEqual(self.linked(), [])

    def test_builtin_with_card_activates(self):
        self.with_builtin()
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)
        link = self.root / "run/extensions/card.raw"
        self.assertTrue(os.readlink(link).endswith("opt/wendyos/builtin-drivers/card.raw"))

    def test_staged_fallback_preserves_origin_and_rollback(self):
        self.with_builtin()
        raw = self.root / "data/extensions/enabled/test-kernel/card.raw"
        marker = raw.with_suffix(".raw.fallback")
        builtin = self.root / "opt/wendyos/builtin-drivers/card.raw"
        link = self.root / "run/extensions/card.raw"

        def check(expected):
            result, _ = self.run_apply("")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(os.readlink(link)), expected)

        marker.touch()
        check(builtin)
        os.link(marker, raw)
        check(builtin)
        builtin.unlink()
        check(raw)
        builtin.touch()
        check(builtin)
        raw.unlink()
        raw.touch()
        check(raw)

    def stage_fallback(self):
        raw = self.root / "data/extensions/enabled/test-kernel/card.raw"
        marker = raw.with_suffix(".raw.fallback")
        marker.touch()
        os.link(marker, raw)
        return raw

    def test_fallback_covers_unusable_builtin(self):
        for conf in (None, "garbage\n", "version 1.0\n"):
            with self.subTest(conf=conf):
                self.reset_builtin()
                self.with_builtin(conf=conf)
                raw = self.stage_fallback()
                result, calls = self.run_apply("")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(os.readlink(self.root / "run/extensions/card.raw")), raw)
                self.assertIn("modprobe -- newwifi", calls)
                raw.with_suffix(".raw.fallback").unlink()

    def test_fallback_waits_for_late_card_of_valid_builtin(self):
        self.with_builtin()
        self.stage_fallback()
        device = self.root / "sys/bus/pci/devices/card/device"
        present = device.read_text()
        device.write_text("0x1234\n")
        result, _ = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / "run/extensions/card.raw").is_symlink())
        device.write_text(present)
        result, _ = self.run_late()
        self.assertEqual(result.returncode, 0, result.stderr)
        link = self.root / "run/extensions/card.raw"
        self.assertTrue(os.readlink(link).endswith("opt/wendyos/builtin-drivers/card.raw"))

    def test_disabled_marker_keeps_fallback_hidden(self):
        disabled = self.root / "data/extensions/disabled"
        disabled.mkdir(parents=True)
        (disabled / "card").touch()
        for conf in ("version 1.0\npci 8086:272b\n", "garbage\n"):
            with self.subTest(conf=conf):
                self.reset_builtin()
                self.with_builtin(conf=conf)
                raw = self.stage_fallback()
                result, _ = self.run_apply("")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((self.root / "run/extensions/card.raw").is_symlink())
                raw.with_suffix(".raw.fallback").unlink()

    def test_data_copy_shadows_builtin(self):
        self.with_builtin()
        (self.root / "data/extensions/enabled/test-kernel/card.raw").touch()
        result, _ = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        link = self.root / "run/extensions/card.raw"
        self.assertTrue(os.readlink(link).endswith("data/extensions/enabled/test-kernel/card.raw"))

    def test_legacy_flat_copy_shadows_builtin(self):
        self.with_builtin()
        (self.root / "data/extensions/enabled/card.raw").touch()
        result, _ = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        link = self.root / "run/extensions/card.raw"
        self.assertTrue(os.readlink(link).endswith("data/extensions/enabled/card.raw"))

    def test_disabled_marker_keeps_builtin_off(self):
        self.with_builtin()
        (self.root / "data/extensions/disabled").mkdir()
        (self.root / "data/extensions/disabled/card").touch()
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(c.startswith(("systemd-sysext", "depmod")) for c in calls))

    def test_builtin_subject_mode(self):
        self.with_builtin()
        result, calls = self.run_apply("card")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)

    def test_builtin_disabled_subject_fails(self):
        self.with_builtin()
        (self.root / "data/extensions/disabled").mkdir()
        (self.root / "data/extensions/disabled/card").touch()
        result, _ = self.run_apply("card")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no enabled image named 'card'", result.stderr)

    def test_builtin_any_listed_pci_matches(self):
        self.with_builtin(conf="version 1.0\npci 1234:5678\npci 8086:272B\n")
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)

    def test_builtin_malformed_sidecar_is_ignored(self):
        for conf in ("pci nothex\n", "pci 8086:272b\nreplace x\n", "version 1.0\n",
                     "version 1 2\npci 8086:272b\n", "version a\nversion b\npci 8086:272b\n",
                     "version a/b\npci 8086:272b\n", "pci 8086:272b\n" * 33,
                     "# " + "x" * 4100 + "\npci 8086:272b\n"):
            with self.subTest(conf=conf[:30]):
                self.reset_builtin()
                self.with_builtin(conf=conf)
                result, _ = self.run_apply("")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("malformed builtin sidecar for card", result.stderr)
                self.assertEqual(self.linked(), [])

    def test_builtin_sidecar_comments_and_blanks_allowed(self):
        self.with_builtin(conf="# c\n\nversion 1.0+r~1\n\npci 8086:272b\n")
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("modprobe -- newwifi", calls)

    def test_builtin_half_present_is_ignored(self):
        for kwargs in ({"raw": False}, {"conf": None}):
            with self.subTest(**kwargs):
                self.reset_builtin()
                self.with_builtin(**kwargs)
                result, _ = self.run_apply("")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.linked(), [])

    def test_builtin_without_card_is_not_linked_beside_other_addons(self):
        self.with_builtin()
        (self.root / "data/extensions/enabled/test-kernel/other.raw").touch()
        (self.root / "sys/bus/pci/devices/card/device").write_text("0x1234\n")
        self.run_apply("")
        self.assertEqual(self.linked(), ["other.raw"])

    def test_builtin_disabled_at_runtime_is_unlinked_and_unmerged(self):
        self.with_builtin()
        bundled = self.root / "opt/wendyos/builtin-drivers/card.raw"
        (self.root / "run/extensions/card.raw").symlink_to(bundled)
        (self.root / "data/extensions/disabled").mkdir()
        (self.root / "data/extensions/disabled/card").touch()
        result, calls = self.run_apply("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.linked(), [])
        self.assertTrue(any(c.startswith("systemd-sysext") and "unmerge" in c for c in calls))


if __name__ == "__main__":
    unittest.main()
