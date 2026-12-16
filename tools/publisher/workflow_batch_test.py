#!/usr/bin/env python3
"""Run the checked-in publishing steps with local cloud/publisher substitutes."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BUILD_WORKFLOW = ROOT / ".github/workflows/build.yml"
DRIVER_WORKFLOW = ROOT / ".github/workflows/drivers.yml"


def step_script(name, workflow=BUILD_WORKFLOW):
    lines = workflow.read_text().splitlines()
    start = lines.index(f"      - name: {name}")
    start = lines.index("        run: |", start) + 1
    script = []
    for line in lines[start:]:
        if line.strip() and not line.startswith("          "):
            break
        script.append(line[10:])
    return "\n".join(script)


class WorkflowBatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for directory in ("bin", "run", "manifest-entries", "cloud", "wendyos/tools/publisher"):
            (self.root / directory).mkdir(parents=True)
        self.env = dict(os.environ, GITHUB_WORKSPACE=str(self.root),
                        RUNNER_TEMP=str(self.root / "run"), PR_NUMBER="270",
                        PUBLIC_BASE="https://test.invalid", TEST_ROOT=str(self.root))
        self.env["PATH"] = str(self.root / "bin") + os.pathsep + os.environ["PATH"]
        self.executable("bin/gcloud", "#!/bin/sh\necho test-token\n")
        self.executable("bin/go", "#!/bin/sh\nexit 0\n")
        self.executable("bin/curl", '''#!/usr/bin/env python3
import os, sys
from pathlib import Path
path = Path(os.environ["TEST_ROOT"]) / "cloud" / sys.argv[-1].rsplit("/", 1)[-1]
if not path.exists():
    sys.exit(22)
print(path.read_text())
''')
        self.executable("run/publisher", '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
batch = json.loads(Path(args[args.index("--master-manifest-batch") + 1]).read_text())
with (Path(os.environ["TEST_ROOT"]) / "calls.jsonl").open("a") as f:
    f.write(json.dumps({"args": args, "batch": batch}) + "\\n")
''')
        self.write_json("cloud/master.json", {"devices": {}})

    def executable(self, name, text):
        path = self.root / name
        path.write_text(text)
        path.chmod(0o755)

    def write_json(self, name, value):
        (self.root / name).write_text(json.dumps(value))

    def run_step(self, name, workflow=BUILD_WORKFLOW):
        result = subprocess.run([os.environ.get("PUBLISHER_TEST_BASH", "bash"), "-c",
                                 step_script(name, workflow)],
                                cwd=ROOT, env=self.env, text=True,
                                capture_output=True, timeout=20)
        calls = self.root / "calls.jsonl"
        return result, [json.loads(line) for line in calls.read_text().splitlines()] if calls.exists() else []

    def entry(self, name, device, nightly=False, **extra):
        self.write_json(f"manifest-entries/{name}.json",
                        dict(device=device, version="new", nightly=nightly, **extra))

    def test_pr_batches_all_devices_and_storage_variants(self):
        self.entry("iq", "iq", stability="experimental")
        self.entry("pi-sd", "pi", storage="sd")
        self.entry("pi-nvme", "pi", storage="nvme")
        result, calls = self.run_step("Update PR master manifest")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["args"][-4:], ["--pr", "270", "--access-token", "test-token"])
        self.assertEqual(len(calls[0]["batch"]), 3)
        self.assertTrue(all(row["nightly"] for row in calls[0]["batch"]))
        self.assertEqual(calls[0]["batch"][0]["stability"], "experimental")

    def test_driver_index_batches_unique_devices(self):
        self.env["MATRIX"] = json.dumps({"include": [
            {"device": "jetson-agx-thor"},
            {"device": "jetson-agx-orin"},
            {"device": "jetson-agx-thor"},
        ]})
        result, calls = self.run_step("Update PR master index", DRIVER_WORKFLOW)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["args"][-4:],
                         ["--pr", "270", "--access-token", "test-token"])
        self.assertEqual(calls[0]["batch"], [
            {"device": "jetson-agx-orin", "version": "pr-270",
             "nightly": True, "stability": "stable"},
            {"device": "jetson-agx-thor", "version": "pr-270",
             "nightly": True, "stability": "stable"},
        ])

    def test_release_preserves_driver_gate_and_channels(self):
        self.entry("held", "held", nightly=True)
        self.entry("stable", "stable", nightly=False)
        self.entry("nightly-sd", "nightly", nightly=True, storage="sd")
        self.entry("nightly-nvme", "nightly", nightly=True, storage="nvme")
        self.write_json("cloud/master.json", {"devices": {
            "held": {"latest": "no-drivers", "latest_nightly": "with-drivers"},
            "stable": {"latest": "no-drivers", "latest_nightly": "with-drivers"},
        }})
        for device in ("held", "stable", "nightly"):
            self.write_json(f"cloud/{device}.json", {"versions": {
                "no-drivers": {}, "with-drivers": {"extensions": [{"name": "driver"}]}, "new": {},
            }})
        result, calls = self.run_step("Update master manifest")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("leaving latest on with-drivers", result.stdout)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("--pr", calls[0]["args"])
        rows = {row["device"]: row for row in calls[0]["batch"]}
        self.assertEqual(set(rows), {"stable", "nightly"})
        self.assertFalse(rows["stable"]["nightly"])
        self.assertTrue(rows["nightly"]["nightly"])
        self.assertEqual(len(calls[0]["batch"]), 2)

    def test_aliases_are_marked_in_both_channels(self):
        self.entry("agx-emmc", "jetson-agx-orin", nightly=True, storage="emmc",
                   aliases=["jetson-agx-orin-emmc"])
        self.entry("agx-nvme", "jetson-agx-orin", nightly=True, storage="nvme")
        for step in ("Update PR master manifest", "Update master manifest"):
            with self.subTest(step=step):
                (self.root / "calls.jsonl").unlink(missing_ok=True)
                result, calls = self.run_step(step)
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = {row["device"]: row for row in calls[0]["batch"]}
                self.assertEqual(set(rows), {"jetson-agx-orin", "jetson-agx-orin-emmc"})
                self.assertEqual(rows["jetson-agx-orin-emmc"]["alias_of"], "jetson-agx-orin")
                self.assertEqual(rows["jetson-agx-orin-emmc"]["alias_storage"], "emmc")
                self.assertNotIn("alias_of", rows["jetson-agx-orin"])

    def test_all_devices_held_back_yields_empty_batch(self):
        self.entry("held", "held")
        self.write_json("cloud/master.json", {"devices": {"held": {"latest": "old"}}})
        self.write_json("cloud/held.json", {"versions": {"old": {"extensions": [{}]}, "new": {}}})
        result, calls = self.run_step("Update master manifest")
        self.assertEqual(result.returncode, 1)
        self.assertEqual([call["batch"] for call in calls], [[]])

    def test_no_entries_skips_publisher(self):
        for name in ("Update master manifest", "Update PR master manifest"):
            with self.subTest(name=name):
                result, calls = self.run_step(name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [])

    def test_malformed_entry_fails_before_publishing(self):
        (self.root / "manifest-entries/bad.json").write_text("bad JSON")
        for name in ("Update master manifest", "Update PR master manifest"):
            with self.subTest(name=name):
                result, calls = self.run_step(name)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])

    def run_guard(self, name, **env):
        output = self.root / "output"
        output.write_text("")
        result = subprocess.run(["bash", "-c", step_script(name)],
                                env=dict(self.env, GITHUB_OUTPUT=str(output), **env),
                                text=True, capture_output=True, timeout=20)
        return result, output.read_text()

    def test_version_override_is_refused_on_main_and_release_tags(self):
        cases = [
            ("refs/heads/main", "lab/x", 1),
            ("refs/tags/1.2.3", "abc123", 1),
            ("refs/tags/v1.2.3", "main", 1),
            ("refs/heads/main", "", 0),
            ("refs/tags/1.2.3", "", 0),
            ("refs/heads/lab/x", "some-sha", 0),
            ("refs/pull/7/merge", "", 0),
        ]
        for ref, version, code in cases:
            with self.subTest(ref=ref, version=version):
                result, _ = self.run_guard("Refuse a version override on main or a release tag",
                                           GITHUB_REF=ref, VERSION_INPUT=version)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)

    def test_signs_only_the_runs_own_commit_on_main_or_release_tags(self):
        checkout = self.root / "wendyos"  # created by setUp
        git = ["git", "-C", str(checkout), "-c", "user.name=t", "-c", "user.email=t@test.invalid",
               "-c", "commit.gpgsign=false"]
        subprocess.run(git + ["init", "-q"], check=True)
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "built"], check=True)
        built = subprocess.run(git + ["rev-parse", "HEAD"], check=True,
                               capture_output=True, text=True).stdout.strip()
        other = "0" * 40
        cases = [
            ("refs/heads/main", built, "sign=true\n"),
            ("refs/tags/1.2.3", built, "sign=true\n"),
            ("refs/tags/v1.2.3", built, "sign=true\n"),
            ("refs/pull/7/merge", built, "sign=false\n"),
            ("refs/heads/lab/x", other, "sign=false\n"),
            ("refs/tags/nightly-20261201", built, "sign=false\n"),
            # A trusted run that checked out other code fails instead.
            ("refs/heads/main", other, None),
            ("refs/tags/1.2.3", other, None),
        ]
        for ref, sha, expected in cases:
            with self.subTest(ref=ref, sha=sha):
                result, output = self.run_guard("Decide whether to sign", GITHUB_REF=ref, GITHUB_SHA=sha)
                self.assertEqual(result.returncode, 0 if expected else 1, result.stderr)
                self.assertEqual(output, expected or "")

    def test_upload_replays_the_staged_publisher_arguments(self):
        # The upload step must publish exactly what the stage step staged and
        # the signing steps signed, and the token must never reach the file.
        self.executable("run/publisher", '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with (Path(os.environ["TEST_ROOT"]) / "calls.jsonl").open("a") as f:
    f.write(json.dumps({"args": args}) + "\\n")
Path(args[args.index("--metadata-out") + 1]).write_text(json.dumps({"device": "dev"}))
''')
        (self.root / "wendyos/scripts").mkdir()
        self.executable("wendyos/scripts/resolve-artifacts.sh", '''#!/bin/sh
printf 'IMAGE_KIND=qcomflash-bundle\\nIMAGE_FILE="%s/a b-%s.tar"\\n' "$DEPLOY_DIR" "$STORAGE"
echo FLASHPACK_REQUIRED=false PASS_STORAGE=true
''')
        (self.root / "wendyos/.github").mkdir()
        self.write_json("wendyos/.github/device-artifacts.json", {"dev/sd": {"manifest_alias": "dev-alias"}})
        self.env.update(DEVICE="dev", MAP="nvme|b|m1 sd|b|m2", IS_RELEASE="false",
                        UPLOAD_VERSION="1.2.3", GITHUB_EVENT_NAME="push",
                        GITHUB_RUN_ID="9", GITHUB_RUN_ATTEMPT="2")

        result, staged = self.run_step("Compress files and stage manifest entries")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(staged), 2)
        for storage, call in zip(("nvme", "sd"), staged):
            self.assertEqual(call["args"][-3:], ["--stage-only", "--access-token", "test-token"])
            saved = (self.root / f"run/publisher-args-{storage}").read_text()
            self.assertNotIn("--access-token", saved)
            self.assertNotIn("test-token", saved)
        (self.root / "calls.jsonl").unlink()

        result, uploaded = self.run_step("Upload files and emit manifest entries")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([c["args"] for c in uploaded],
                         [[a for a in c["args"] if a != "--stage-only"] for c in staged])
        self.assertIn("--file", uploaded[1]["args"])
        self.assertIn(str(self.root / "build/tmp/deploy/images/m2/a b-sd.tar"), uploaded[1]["args"])
        sd = json.loads((self.root / "manifest-entry-dev-sd.json").read_text())
        self.assertEqual(sd, {"device": "dev", "aliases": ["dev-alias"],
                              "build_run_id": "9", "build_run_attempt": "2"})

if __name__ == "__main__":
    unittest.main()
