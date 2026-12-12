"""Unit tests for per-generation version identity stamping (#17 replace-install fix).

Synthetic binary-manifest inputs only: the patcher locates UTF-16LE version names and
the 8-byte versionCode attribute inside a raw AndroidManifest.xml byte blob, so the
tests build minimal blobs containing exactly one known old name/code each.
"""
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

CODE_ATTR_PREFIX = b"\x08\x00\x00\x10"


def _code_attr(code: int) -> bytes:
    return CODE_ATTR_PREFIX + struct.pack("<I", code)


def _manifest(name: str, code: int) -> bytes:
    """Minimal blob with exactly one known version name and one versionCode attr."""
    filler = b"\x02\x00\x00\x00" + bytes(range(64))
    return (filler + name.encode("utf-16le") + _code_attr(code) + b"\x00" * 32)


class PatchManifestIdentityTests(unittest.TestCase):
    def test_default_target_is_v16_116(self):
        out = MOD._patch_manifest_identity(_manifest("1.4.2-recompv15", 0x73))
        self.assertIn("1.4.2-recompv16".encode("utf-16le"), out)
        self.assertIn(_code_attr(0x74), out)

    def test_same_length_name_advances_with_code(self):
        out = MOD._patch_manifest_identity(_manifest("1.4.2-recompv15", 0x73), version_code=117)
        self.assertIn("1.4.2-recompv17".encode("utf-16le"), out)
        self.assertNotIn("1.4.2-recompv15".encode("utf-16le"), out)
        self.assertIn(_code_attr(0x75), out)

    def test_longer_name_kept_but_code_still_advances(self):
        # recompv116 is longer than recompv15; the AXML string pool cannot shift, so
        # the name stays and only versionCode moves (the code governs replace-installs).
        out = MOD._patch_manifest_identity(_manifest("1.4.2-recompv15", 0x73), version_code=216)
        self.assertIn("1.4.2-recompv15".encode("utf-16le"), out)
        self.assertNotIn("1.4.2-recompv116".encode("utf-16le"), out)
        self.assertIn(_code_attr(0xD8), out)

    def test_v1_source_default_replaces_unconditionally(self):
        # Legacy default path keeps the shipped behavior: v1 -> recompv16 even though
        # the byte lengths differ (the real base_res ships v15, so this only matters
        # for synthetic/old inputs).
        out = MOD._patch_manifest_identity(_manifest("1.4.2-recompv1", 0x65))
        self.assertIn("1.4.2-recompv16".encode("utf-16le"), out)
        self.assertIn(_code_attr(0x74), out)

    def test_unknown_name_raises(self):
        with self.assertRaises(RuntimeError):
            MOD._patch_manifest_identity(_manifest("9.9.9-weird", 0x73))

    def test_unknown_code_raises(self):
        with self.assertRaises(RuntimeError):
            MOD._patch_manifest_identity(_manifest("1.4.2-recompv15", 0x99))


class PatchBaseResourceIdentityTests(unittest.TestCase):
    def _base_res_zip(self, name: str, code: int) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("AndroidManifest.xml", _manifest(name, code))
            z.writestr("resources.arsc", b"\x00" * 16)
        return buf.getvalue()

    def test_manifest_inside_zip_is_patched(self):
        out = MOD._patch_base_resource_identity(
            self._base_res_zip("1.4.2-recompv15", 0x73), version_code=118)
        with zipfile.ZipFile(io.BytesIO(out)) as z:
            manifest = z.read("AndroidManifest.xml")
            self.assertEqual(z.read("resources.arsc"), b"\x00" * 16)
        self.assertIn(_code_attr(0x76), out if isinstance(out, bytes) else b"")
        self.assertIn(_code_attr(0x76), manifest)


if __name__ == "__main__":
    unittest.main()