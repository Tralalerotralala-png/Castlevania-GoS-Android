from __future__ import annotations

import importlib.util
import io
import struct
import sys
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ANDROID_PY = REPO / "android-builder" / "app" / "src" / "main" / "python"


def _load_module():
    if str(ANDROID_PY) not in sys.path:
        sys.path.insert(0, str(ANDROID_PY))
    spec = importlib.util.spec_from_file_location(
        "gos_android_ondevice_identity", ANDROID_PY / "gos_android_ondevice.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()

def resources(code=120, es=0x30000, duplicate=False):
    body = ("org.gosrecomp.android\0org.gosrecomp.bootstrap.SaveActivity\0"
            "1.4.2-recompv20\0").encode("utf-16le")
    body += struct.pack("<II", 0x10000008, code) * (2 if duplicate else 1)
    body += struct.pack("<II", 0x11000008, es)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as base:
        base.writestr("AndroidManifest.xml", struct.pack("<II", 0x80003, len(body)+8)+body)
        base.writestr("resources.arsc", b"table")
    return output.getvalue()


class IdentityTests(unittest.TestCase):
    def test_preserves_compiled_resources_and_name(self):
        for es in (0x30000, 0x30001):
            base = resources(es=es)
            for code in (120, 121, 216):
                result = MOD._checked_base_resources(base, es == 0x30001, code)
                with zipfile.ZipFile(io.BytesIO(result)) as apk, zipfile.ZipFile(io.BytesIO(resources(code, es))) as expected:
                    for name in expected.namelist():
                        self.assertEqual(apk.read(name), expected.read(name))

    def test_rejects_stale_or_ambiguous_input(self):
        for base in (resources(116), resources(duplicate=True), resources(es=0x30001)):
            with self.assertRaises(RuntimeError):
                MOD._checked_base_resources(base, False, 121)

    def test_rejects_downgrade_or_overflow(self):
        for code in (119, 2147483648, -1):
            with self.assertRaises(ValueError):
                MOD._checked_base_resources(resources(), False, code)
