"""Unit tests for tools/shaders/diagnose_text_assets.py (synthetic inputs only).

Covers the pure triage logic used by the missing-text investigation (#12/#16/
#17): bundle classification, donor-vs-converted comparison verdicts, and the
name filter. UnityPy-dependent paths are exercised manually against real donor
bundles; these tests keep CI dependency-free.
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DIAG = REPO / "tools" / "shaders" / "diagnose_text_assets.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("diagnose_text_assets", DIAG)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _font(name: str, sha: str, size: int = 1024) -> dict:
    return {
        "name": name,
        "path_id": "1",
        "byte_size": size,
        "font_data_entries": 8,
        "font_data_sha256": sha,
    }


class ClassifyTests(unittest.TestCase):
    def test_text_bundle_hints(self):
        self.assertTrue(MOD.classify_bundle("ui_tmp.97ebf1ce.ab"))
        self.assertTrue(MOD.classify_bundle("a01_p001a_1_mat.hash.ab"))
        self.assertFalse(MOD.classify_bundle("bgm_menu_a.hash.ab"))


class CompareTests(unittest.TestCase):
    def _donor(self, **over) -> "MOD.BundleReport":
        base = dict(
            path="d/ui_tmp.ab", size_bytes=100, unityfs=True,
            cab_platforms=[9], object_counts={"Font": 1, "Material": 5},
            fonts=[_font("DFHanCommon", "aa" * 32)], materials=["Font Material"],
        )
        base.update(over)
        return MOD.BundleReport(**base)

    def _converted(self, **over) -> "MOD.BundleReport":
        base = dict(
            path="c/ui_tmp.ab", size_bytes=101, unityfs=True,
            cab_platforms=[13], object_counts={"Font": 1, "Material": 5},
            fonts=[_font("DFHanCommon", "aa" * 32)], materials=["Font Material"],
        )
        base.update(over)
        return MOD.BundleReport(**base)

    def _verdicts(self, donor, converted):
        diff = MOD.compare(donor, converted)
        return {v["check"]: v for v in diff["verdicts"]}

    def test_clean_roundtrip_is_ok(self):
        verdicts = self._verdicts(self._donor(), self._converted())
        self.assertTrue(all(v["ok"] for v in verdicts.values()), verdicts)
        self.assertIn("cab-platform-patched-to-android", verdicts)
        self.assertIn("font-bytes-intact:DFHanCommon", verdicts)

    def test_unpatched_cab_platform_fails(self):
        verdicts = self._verdicts(self._donor(), self._converted(cab_platforms=[9]))
        self.assertFalse(verdicts["cab-platform-patched-to-android"]["ok"])

    def test_corrupted_font_bytes_fail(self):
        bad = _font("DFHanCommon", "bb" * 32)
        verdicts = self._verdicts(
            self._donor(), self._converted(fonts=[bad]))
        self.assertFalse(verdicts["font-bytes-intact:DFHanCommon"]["ok"])

    def test_missing_font_name_fails(self):
        verdicts = self._verdicts(
            self._donor(), self._converted(fonts=[]))
        self.assertFalse(verdicts["same-font-names"]["ok"])

    def test_object_count_drift_fails(self):
        verdicts = self._verdicts(
            self._donor(object_counts={"Font": 1, "Material": 5}),
            self._converted(object_counts={"Font": 0, "Material": 5}))
        self.assertFalse(verdicts["object-count:Font"]["ok"])
        self.assertTrue(verdicts["object-count:Material"]["ok"])

    def test_missing_side_reported(self):
        verdicts = self._verdicts(self._donor(), MOD.BundleReport(path="c/ui_tmp.ab", exists=False))
        self.assertFalse(verdicts["both-sides-present"]["ok"])


class IterBundlesTests(unittest.TestCase):
    def test_filter_and_suffix_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ui_tmp.aaa.ab").write_bytes(b"x")
            (root / "bgm.aaa.ab").write_bytes(b"x")
            (root / "notes.txt").write_text("x")
            all_ab = MOD.iter_bundles(root, None)
            self.assertEqual(len(all_ab), 2)
            filtered = MOD.iter_bundles(root, "ui_tmp")
            self.assertEqual([p.name for p in filtered], ["ui_tmp.aaa.ab"])

    def test_single_file_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "one.ab"
            f.write_bytes(b"x")
            self.assertEqual(MOD.iter_bundles(f, None), [f])


if __name__ == "__main__":
    unittest.main()