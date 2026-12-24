#!/usr/bin/env python3
"""Write the CDI spec a driver manifest declares, if any, into an add-on payload."""

from __future__ import annotations

import json
import pathlib
import re
import sys

CDI_VERSION = "0.6.0"

# The agent enforces the same policy; change both together.
_LABEL = r"[A-Za-z0-9]([A-Za-z0-9_.-]*[A-Za-z0-9])?"
_KIND = re.compile(f"{_LABEL}/{_LABEL}")
_DEVICE_NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9_.:-]*[A-Za-z0-9])?")
_ENV = re.compile(r"(?!LD_|DYLD_|WENDY_)[A-Z_][A-Z0-9_]*=[^\0\r\n]*",
                  re.ASCII | re.IGNORECASE)
_PERMISSIONS = re.compile(r"[rwm]+")
_MAX_ENV_ENTRIES = 512
_MAX_ENV_ENTRY_BYTES = 32 * 1024


def _object(value: object, field: str, allowed: set[str]) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"{field} has unsupported field {unknown[0]!r}")
    return value


def _array(value: object, field: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be an array")
    return value


def _matches(pattern: re.Pattern, value: object) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _validate_node(node: object, field: str) -> None:
    node = _object(node, field, {"path", "type", "permissions"})
    path = node.get("path")
    if not isinstance(path, str) or not path.startswith("/dev/") or ".." in path:
        raise ValueError(f"{field}.path must be under /dev/ without '..'")
    if node.get("type", "c") not in ("c", "b"):
        raise ValueError(f"{field}.type must be 'c' or 'b'")
    if not _matches(_PERMISSIONS, node.get("permissions", "rwm")):
        raise ValueError(f"{field}.permissions must be a non-empty string of r, w and m")


def _validate_edits(edits: object, field: str) -> dict:
    edits = _object(edits, field, {"deviceNodes", "env"})
    for i, node in enumerate(_array(edits.get("deviceNodes", []), f"{field}.deviceNodes")):
        _validate_node(node, f"{field}.deviceNodes[{i}]")
    env = _array(edits.get("env", []), f"{field}.env")
    if len(env) > _MAX_ENV_ENTRIES:
        raise ValueError(f"{field}.env must have at most {_MAX_ENV_ENTRIES} entries")
    for i, entry in enumerate(env):
        if not _matches(_ENV, entry):
            raise ValueError(f"{field}.env[{i}] must be one line of NAME=value, and NAME "
                             "must not start with LD_, DYLD_ or WENDY_")
        if len(entry.encode()) > _MAX_ENV_ENTRY_BYTES:
            raise ValueError(f"{field}.env[{i}] must be at most {_MAX_ENV_ENTRY_BYTES} bytes")
    return edits


def validate_cdi(cdi: object) -> None:
    cdi = _object(cdi, "cdi", {"kind", "devices", "containerEdits"})
    if not _matches(_KIND, cdi.get("kind")):
        raise ValueError(f"kind must be vendor/class, got {cdi.get('kind')!r}")
    _validate_edits(cdi.get("containerEdits", {}), "containerEdits")
    devices = _array(cdi.get("devices"), "devices")
    if not devices:
        raise ValueError("devices must not be empty")
    names = set()
    for i, device in enumerate(devices):
        field = f"devices[{i}]"
        device = _object(device, field, {"name", "containerEdits"})
        name = device.get("name")
        if not _matches(_DEVICE_NAME, name):
            raise ValueError(f"{field}.name is not a valid device name: {name!r}")
        if name == "all":
            raise ValueError(f"{field}.name 'all' is reserved")
        if name in names:
            raise ValueError(f"{field}.name {name!r} is a duplicate")
        names.add(name)
        edits = _validate_edits(device.get("containerEdits"), f"{field}.containerEdits")
        if not edits.get("deviceNodes"):
            raise ValueError(f"{field} must declare at least one device node")


def write_spec(cdi: dict, payload: pathlib.Path) -> pathlib.Path:
    validate_cdi(cdi)
    path = payload / "cdi" / f"{cdi['kind']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    spec = {"cdiVersion": CDI_VERSION, **cdi}
    path.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"usage: {argv[0]} <driver.json> <payload-dir>", file=sys.stderr)
        return 2
    try:
        manifest = json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("driver manifest must be a JSON object")
        if "cdi" in manifest:
            write_spec(manifest["cdi"], pathlib.Path(argv[2]))
    except (OSError, ValueError) as exc:
        print(f"driver.json cdi: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
