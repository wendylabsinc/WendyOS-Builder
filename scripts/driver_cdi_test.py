import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts.driver_cdi import main, validate_cdi, write_spec


def spec(node=None, **overrides):
    node = {"path": "/dev/wendyos_hello", **(node or {})}
    device = {"name": "hello", "containerEdits": {"deviceNodes": [node]}}
    return {"kind": "wendy.sh/test", "devices": [device], **overrides}


def device_edits(edits):
    return spec(devices=[{"name": "hello", "containerEdits": edits}])


def spec_env(*env):
    return spec(containerEdits={"env": list(env)})


class DriverCdiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.payload = self.tmp / "payload"

    def run_main(self, manifest):
        path = self.tmp / "driver.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = main(["driver_cdi.py", str(path), str(self.payload)])
        return code, stderr.getvalue()

    def test_valid_spec_written_at_kind_path(self):
        path = write_spec(spec(), self.payload)
        self.assertEqual(path, self.payload / "cdi" / "wendy.sh" / "test.json")
        written = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(written, {"cdiVersion": "0.6.0", **spec()})

    def test_accepts_every_allowed_field(self):
        nodes = [{"path": "/dev/hello0", "type": "b", "permissions": "rwm"}]
        validate_cdi(spec({"type": "c", "permissions": "rw"},
                          containerEdits={"deviceNodes": nodes, "env": ["HELLO_1="]}))

    def test_accepts_env(self):
        for entry in ("HELLO_1=", "_x=a=b", "OLD_LD_PATH=/x", "WENDYX=1", "HELLO=caf\u00e9"):
            with self.subTest(entry):
                validate_cdi(spec_env(entry))

    def test_rejects(self):
        hello = spec()["devices"][0]
        cases = {
            "hooks in device edits": device_edits({"hooks": []}),
            "mounts in spec edits": spec(containerEdits={"mounts": []}),
            "intelRdt": device_edits({"intelRdt": {}}),
            "unknown top-level key": spec(annotations={}),
            "cdiVersion supplied": spec(cdiVersion="0.6.0"),
            "unknown device key": spec(devices=[{**hello, "annotations": {}}]),
            "path outside /dev": spec({"path": "/sys/x"}),
            "path missing": device_edits({"deviceNodes": [{"type": "c"}]}),
            "path traversal": spec({"path": "/dev/../etc/x"}),
            "hostPath": spec({"hostPath": "/dev/wendyos_hello"}),
            "major": spec({"major": 1}),
            "fileMode": spec({"fileMode": 438}),
            "type p": spec({"type": "p"}),
            "permissions not a string": spec({"permissions": 6}),
            "permissions null": spec({"permissions": None}),
            "permissions empty": spec({"permissions": ""}),
            "permissions x": spec({"permissions": "x"}),
            "permissions rwx": spec({"permissions": "rwx"}),
            "env leading digit": spec_env("1BAD=x"),
            "env leading space": spec_env(" LD_PRELOAD=x"),
            "env non-ASCII name": spec_env("HELLO\u212a=x"),
            "env without equals": spec_env("NOEQUALS"),
            "env not a string": spec_env(1),
            "env NUL": spec_env("HELLO=a\0b"),
            "env CR": spec_env("HELLO=a\rb"),
            "env LF": spec_env("HELLO=x\n"),
            "env reserved": spec_env("LD_PRELOAD=x"),
            "env reserved lower case": spec_env("ld_preload=x"),
            "env reserved DYLD": spec_env("Dyld_X=x"),
            "env reserved WENDY": spec_env("WENDY_APP_ID=x"),
            "env reserved wendy": spec_env("HELLO=1", "wendy_app_id=x"),
            "env too many": spec_env(*["A=1"] * 513),
            "env too long": spec_env("A=" + "\u00e9" * 16384),
            "device env": device_edits({**hello["containerEdits"], "env": ["LD_PRELOAD=x"]}),
            "device without containerEdits": spec(devices=[{"name": "hello"}]),
            "device without nodes": spec(
                devices=[hello, {"name": "extra", "containerEdits": {"env": ["HELLO=1"]}}],
                containerEdits=hello["containerEdits"]),
            "device with empty nodes": device_edits({"deviceNodes": []}),
            "device name all": spec(devices=[{**hello, "name": "all"}]),
            "device name newline": spec(devices=[{**hello, "name": "hello\n"}]),
            "duplicate device names": spec(devices=[hello, hello]),
            "empty devices": spec(devices=[]),
            "kind without class": spec(kind="hailo.ai"),
            "kind bad vendor": spec(kind="-bad/x"),
            "kind traversal": spec(kind="../x"),
            "kind two slashes": spec(kind="a/b/c"),
            "kind trailing newline": spec(kind="wendy.sh/test\n"),
            "cdi not an object": [],
            "containerEdits null": spec(containerEdits=None),
            "deviceNodes not an array": device_edits({"deviceNodes": {}}),
        }
        for name, cdi in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    write_spec(cdi, self.payload)
                self.assertFalse(self.payload.exists())

    def test_error_names_the_offending_field(self):
        with self.assertRaisesRegex(ValueError, r"devices\[0\].*deviceNodes\[0\].*major"):
            validate_cdi(spec({"major": 1}))

    def test_main_without_cdi_writes_nothing(self):
        self.assertEqual(self.run_main({"name": "plain"}), (0, ""))
        self.assertFalse((self.payload / "cdi").exists())

    def test_main_writes_spec(self):
        self.assertEqual(self.run_main({"cdi": spec()}), (0, ""))
        self.assertTrue((self.payload / "cdi" / "wendy.sh" / "test.json").is_file())

    def test_main_reports_invalid_spec(self):
        code, stderr = self.run_main({"cdi": spec(kind="hailo.ai")})
        self.assertEqual(code, 1)
        self.assertRegex(stderr, r"^driver\.json cdi: kind .*\n$")
        self.assertFalse(self.payload.exists())


if __name__ == "__main__":
    unittest.main()
