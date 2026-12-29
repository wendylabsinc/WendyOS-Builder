#!/usr/bin/env python3
"""Hold the Jetson container file list (l4t.csv), its recipes and its build check together.

nvidia-ctk drops a listed file the image lacks with only a warning at boot, so
the image build must fail instead.

Run: python3 -m unittest scripts/tegra_container_files_test.py
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEGRA = ROOT / "meta-tegra-extensions"
CSV = TEGRA / "recipes-support/nvidia-container-config/files/l4t-blacksail.csv"
IMAGE = ROOT / "conf/distro/include/tegra-image.inc"
GBM = TEGRA / "recipes-bsp/tegra-binaries/tegra-libraries-gbm-backend_%.bbappend"
PASSTHROUGH = TEGRA / "recipes-bsp/tegra-binaries/tegra-container-passthrough_%.bbappend"
CDI_SERVICE = TEGRA / "recipes-support/nvidia-container-config/files/wendyos-cdi-generate.service"
PACKAGES = TEGRA / "recipes-core/packagegroups/packagegroup-nvidia-container.bb"
LIST_DIR = "etc/nvidia-container-runtime/host-files-for-container.d"
ALT_ROOT = "usr/share/nvidia-container-passthrough"
EGL_DIR = "/usr/share/egl/egl_external_platform.d"
GBM_DIR = "/usr/lib/aarch64-linux-gnu/gbm"


def entries():
    rows = (line.split(",", 1) for line in CSV.read_text().splitlines()
            if line.strip() and not line.startswith("#"))
    return {path.strip(): kind.strip() for kind, path in rows}


class ContainerFileListTest(unittest.TestCase):
    def run_check(self, csv, files=(), links=()):
        body = re.search(r"^check_container_file_list\(\) \{\n(.*?)^\}", IMAGE.read_text(), re.M | re.S)
        self.assertIsNotNone(body, "tegra-image.inc has no check_container_file_list")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if csv is not None:
                (root / LIST_DIR).mkdir(parents=True)
                (root / LIST_DIR / "l4t.csv").write_text(csv)
            for name in files:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("")
            for name, target in links:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).symlink_to(target)
            # ${IMAGE_ROOTFS}, ${sysconfdir} and ${datadir} are valid shell expansions as written.
            env = {"PATH": os.environ["PATH"], "IMAGE_ROOTFS": tmp, "sysconfdir": "/etc", "datadir": "/usr/share"}
            # bitbake runs shell tasks with -e and provides bbfatal.
            return subprocess.run(["sh", "-eu"], input='bbfatal() { echo "$*" >&2; exit 1; }\n' + body[1],
                                  text=True, capture_output=True, env=env, check=False)

    def test_check_runs_on_every_jetson_image(self):
        self.assertRegex(IMAGE.read_text(),
                         r'(?m)^ROOTFS_POSTPROCESS_COMMAND:append = "[^"]*\bcheck_container_file_list\b')

    def test_check_accepts_files_links_folders_and_wildcards(self):
        csv = ("# comment\n\ndev, /dev/nvmap\nlib, /usr/lib/libcuda.so.1.1\nsym, /usr/lib/libcuda.so\n"
               "dir, /usr/local/cuda/include\nlib, /usr/lib/libcupti.so.*\n")
        result = self.run_check(csv, files=("usr/lib/libcuda.so.1.1", "usr/local/cuda/include/cuda.h",
                                            "usr/lib/libcupti.so.2026.1"),
                                links=(("usr/lib/libcuda.so", "libcuda.so.1.1"),))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_check_looks_in_the_container_folder_too(self):
        csv = "lib, /usr/lib/aarch64-linux-gnu/nvidia/libnvidia-egl-wayland.so.1.*\n"
        result = self.run_check(csv, files=(f"{ALT_ROOT}/usr/lib/aarch64-linux-gnu/nvidia/libnvidia-egl-wayland.so.1.1.11",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--alt-roots=/" + ALT_ROOT, CDI_SERVICE.read_text())

    def test_check_names_every_missing_entry(self):
        csv = "lib, /usr/lib/here.so\nlib, /usr/lib/gone.so.*\nsym, /usr/lib/gone-link.so\ndir, /usr/gone\n"
        result = self.run_check(csv, files=("usr/lib/here.so",))
        self.assertEqual(result.returncode, 1)
        for path in ("/usr/lib/gone.so.*", "/usr/lib/gone-link.so", "/usr/gone"):
            self.assertIn(path, result.stderr)
        self.assertNotIn("/usr/lib/here.so", result.stderr)

    def test_check_rejects_a_link_to_nothing(self):
        # nvidia-ctk follows links, so it drops one whose target is missing.
        result = self.run_check("sym, /usr/lib/libcuda.so\n", links=(("usr/lib/libcuda.so", "libcuda.so.1.1"),))
        self.assertEqual(result.returncode, 1)
        self.assertIn("/usr/lib/libcuda.so", result.stderr)

    def test_check_fails_without_the_list(self):
        result = self.run_check(None)
        self.assertEqual(result.returncode, 1)
        self.assertIn("l4t.csv", result.stderr)

    def test_list_lines_read_the_same_by_the_check_and_by_nvidia_ctk(self):
        # nvidia-ctk takes all text after the first comma as the path; the check splits on spaces too.
        text = CSV.read_text()
        self.assertTrue(text.endswith("\n"), "the check does not read a last line with no newline")
        for line in text.splitlines():
            if line.strip() and not line.startswith("#"):
                self.assertRegex(line, r"^(dev|lib|sym|dir), /\S+$")

    def test_egl_screen_entries_have_the_recipe_that_installs_them(self):
        listed = entries()
        # The GBM file comes from meta-tegra's egl-gbm recipe; the Wayland one from the bbappend.
        for name in ("15_nvidia_gbm.json", "10_nvidia_wayland.json"):
            self.assertEqual(listed.get(f"{EGL_DIR}/{name}"), "lib", name)
        self.assertIn("egl_external_platform.d/10_nvidia_wayland.json", PASSTHROUGH.read_text())
        self.assertEqual(listed.get("/usr/lib/aarch64-linux-gnu/nvidia/libnvidia-egl-wayland.so.1"), "sym")
        backends = {Path(path).name: kind for path, kind in listed.items() if path.startswith(GBM_DIR + "/")}
        self.assertEqual(backends, {"nvidia-drm_gbm.so": "sym", "tegra_gbm.so": "sym"})
        recipe = GBM.read_text()
        self.assertIn("${libdir}/aarch64-linux-gnu/gbm", recipe)
        for backend in backends:
            self.assertIn(backend, recipe)
        # The links and the library they point at must both reach the container.
        self.assertIn("ln -sf ../../libnvidia-allocator.so ", recipe)
        self.assertEqual(listed.get("/usr/lib/libnvidia-allocator.so"), "sym")
        self.assertEqual(listed.get("/usr/lib/libnvidia-egl-gbm.so.1"), "sym")
        packages = PACKAGES.read_text()
        for package in ("tegra-libraries-gbm-backend", "egl-gbm"):
            self.assertRegex(packages, r"(?m)^    " + re.escape(package) + r" \\$")


if __name__ == "__main__":
    unittest.main()
