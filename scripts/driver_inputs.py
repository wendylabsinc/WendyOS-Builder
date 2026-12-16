"""Driver build inputs shared by CI (build-driver.sh) and the image build."""

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import sys

PCI_ID = re.compile(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{4}")
VERSION_TOKEN = re.compile(r"[A-Za-z0-9._+~-]+")


def _firmware_entries(manifest):
    """Yield (url, digest, path) after the checks build-driver.sh always made."""
    for entry in manifest.get("firmware", []):
        url, digest, path = (entry.get(k, "") for k in ("url", "sha256", "path"))
        if any(not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value)
               for value in (url, digest, path)):
            raise ValueError("firmware fields must be strings without control characters")
        p = PurePosixPath(path)
        if not url.startswith("https://"):
            raise ValueError("firmware URL must use https: %r" % url)
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("firmware sha256 must be 64 lowercase hex characters: %r" % digest)
        if not p.parts or p.is_absolute() or ".." in p.parts or path != p.as_posix():
            raise ValueError("unsafe firmware path: %r" % path)
        yield url, digest, path


def firmware_layout(manifest):
    """(downloadfilename, install path) per firmware entry."""
    return [(digest, path) for _, digest, path in _firmware_entries(manifest)]


def firmware_entry(manifest, path):
    """(url, sha256) of the one firmware entry installed at `path`."""
    found = [(url, digest) for url, digest, p in _firmware_entries(manifest) if p == path]
    if len(found) != 1:
        raise ValueError("expected one firmware entry for %r, found %d" % (path, len(found)))
    return found[0]


def firmware_uri(url, digest):
    """BitBake SRC_URI entry for one hash-pinned firmware file."""
    # Named by digest: bitbake appends the download name to a mirror path, and the
    # digest mirror serves sha256/<digest>.
    return "%s;downloadfilename=%s;sha256sum=%s" % (url, digest, digest)


def fetch_uris(manifest):
    """BitBake SRC_URI entries: the pinned git source plus hash-pinned firmware."""
    uris = []
    source = manifest.get("source") or {}
    if not source.get("devkit"):
        git, rev = source.get("git", ""), source.get("rev", "")
        if not isinstance(git, str) or not isinstance(rev, str) or not rev \
                or not git.startswith("https://"):
            raise ValueError("source needs devkit, or git (https) with a pinned rev")
        uris.append("git://%s;protocol=https;nobranch=1;rev=%s;destsuffix=driver-src"
                    % (git[len("https://"):], rev))
    for url, digest, _ in _firmware_entries(manifest):
        uris.append(firmware_uri(url, digest))
    return uris


def _kernel_parts(s):
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3])


def select_patches(manifest, kver):
    """Patches whose optional `kernel` constraint holds; a bad constraint is an error."""
    selected = []
    for entry in manifest.get("patches", []):
        spec = entry.get("kernel")
        if not isinstance(entry.get("file"), str) or not (spec is None or isinstance(spec, str)):
            raise ValueError("patch entries need a string file and an optional string kernel")
        if spec:
            m = re.match(r"^\s*(>=|<=|>|<|==)?\s*([0-9.]+)\s*$", spec)
            if not m:
                raise ValueError("unparseable kernel constraint: %r" % spec)
            op, want = m.group(1) or "==", _kernel_parts(m.group(2))
            have = _kernel_parts(kver)[: len(want)]
            if not {">=": have >= want, "<=": have <= want, ">": have > want,
                    "<": have < want, "==": have == want}[op]:
                continue
        selected.append(entry["file"])
    return selected


def check_vermagic(ko, kver):
    """Return the module's vermagic, requiring this kernel and modversions."""
    # Anchored at a printable-run start so a string that merely contains "vermagic=" is ignored.
    m = re.search(rb"(?<![\x20-\x7e\t])vermagic=([\x20-\x7e\t]*)", Path(ko).read_bytes())
    if not m or not m.group(1):
        raise ValueError("no vermagic in %s — the module would not load" % Path(ko).name)
    vermagic = m.group(1).decode("ascii")
    if not vermagic.startswith(kver + " "):
        raise ValueError("vermagic mismatch: module says '%s', devkit says '%s'" % (vermagic, kver))
    # Without modversions the Module.symvers CRCs are absent and insmod rejects the module.
    if "modversions" not in vermagic:
        raise ValueError("module built without modversions; check Module.symvers in the devkit")
    return vermagic


def _pci_ids(manifest, device):
    overrides = manifest.get("activation_by_device", {})
    if not isinstance(overrides, dict):
        raise ValueError("activation must be an object")
    activation = overrides.get(device, manifest.get("activation", {}))
    if not isinstance(activation, dict):
        raise ValueError("activation must be an object")
    ids = activation.get("pci_devices", [])
    if not isinstance(ids, list):
        raise ValueError("pci_devices must be a list")
    for pci in ids:
        if not isinstance(pci, str) or not PCI_ID.fullmatch(pci):
            raise ValueError("invalid activation PCI ID: %r" % pci)
    return [pci.lower() for pci in ids]


def sidecar_text(manifest, device):
    """The bundled add-on's sidecar: `version` then one `pci` line per card."""
    version = manifest.get("version", "")
    if not isinstance(version, str) or not VERSION_TOKEN.fullmatch(version):
        raise ValueError("invalid driver version: %r" % version)
    ids = _pci_ids(manifest, device)
    if not ids:
        raise ValueError("driver declares no activation PCI ID for %r" % device)
    text = "version %s\n" % version + "".join("pci %s\n" % pci for pci in ids)
    # Limits the boot script enforces; exceeding them would silently disable the driver.
    if text.count("\n") > 32 or len(text.encode()) > 4096:
        raise ValueError("sidecar exceeds 32 lines or 4096 bytes")
    return text


def udev_rules_text(name, pci_ids):
    """One rule per PCI ID that starts the late-activation unit when the card appears."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise ValueError("invalid driver name: %r" % name)
    lines = []
    for pci in pci_ids:
        if not isinstance(pci, str) or not PCI_ID.fullmatch(pci):
            raise ValueError("invalid PCI ID: %r" % pci)
        vendor, device = pci.lower().split(":")
        lines.append('ACTION=="add", SUBSYSTEM=="pci", ATTR{vendor}=="0x%s", '
                     'ATTR{device}=="0x%s", TAG+="systemd", '
                     'ENV{SYSTEMD_WANTS}+="wendyos-sysext-apply-late@%s.service"'
                     % (vendor, device, name))
    return "".join(line + "\n" for line in lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    patches = sub.add_parser("patches")
    patches.add_argument("manifest", type=Path)
    patches.add_argument("kver")
    firmware = sub.add_parser("firmware")
    firmware.add_argument("manifest", type=Path)
    vermagic = sub.add_parser("vermagic")
    vermagic.add_argument("ko", type=Path)
    vermagic.add_argument("kver")
    args = parser.parse_args()
    try:
        if args.command == "patches":
            for patch in select_patches(json.loads(args.manifest.read_text()), args.kver):
                print(patch)
        elif args.command == "firmware":
            for entry in _firmware_entries(json.loads(args.manifest.read_text())):
                print("%s\t%s\t%s" % entry)
        else:
            print(check_vermagic(args.ko, args.kver))
    except ValueError as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()
