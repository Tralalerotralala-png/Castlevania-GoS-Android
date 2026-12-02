import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from gen_target_icall_imports import emit, load_json

CATALOGUE = """>test/Foo.h
Test.Foo::Call(System.Int32) Foo::CallInt
Test.Foo::Call(System.Single) Foo::CallFloat
Test.Foo::Other() ves_icall_Test_Other
"""
INT = {"managed": "Test.Foo::Call(System.Int32)", "cpp": "Foo::CallInt"}
FLOAT = {"managed": "Test.Foo::Call(System.Single)", "cpp": "Foo::CallFloat"}
OTHER = {"managed": "Test.Foo::Other()", "cpp": "ves_icall_Test_Other"}


class TargetIcallTests(unittest.TestCase):
    def test_emits_only_analysis_addresses(self):
        source, info = emit(CATALOGUE, {"0x1000": {"candidates": [INT]},
                                        "0x3000": {"candidates": [OTHER]}}, {})
        self.assertIn("RegisterImport(0x1000, N<&il2cpp::icalls::Foo::CallInt>);", source)
        self.assertIn("RegisterImport(0x3000, N<&ves_icall_Test_Other>);", source)
        self.assertEqual(info["bindings_emitted"], 2)
        self.assertFalse(info["runtime_abi_verified"])
        self.assertFalse(info["partial"])

    def test_ambiguity_needs_explicit_policy(self):
        target = {"0x1000": {"candidates": [INT, FLOAT]}}
        with self.assertRaises(ValueError):
            emit(CATALOGUE, target, {})
        source, info = emit(CATALOGUE, target, {"overrides": {"1000": FLOAT["managed"]}})
        self.assertIn("Foo::CallFloat", source)
        self.assertEqual(info["unresolved"], 0)

    def test_unresolved_and_exclusion_not_proven_bound(self):
        _, info = emit(CATALOGUE, {"1000": {"candidates": []}, "2000": {"candidates": [INT]}},
                       {"exclude": {"2000": "native runtime owner"}}, True)
        self.assertEqual(info["unresolved"], 1)
        self.assertEqual(info["excluded_owner_elsewhere_unverified"], 1)
        self.assertTrue(info["partial"])

    def test_stale_candidate_and_policy_fail(self):
        with self.assertRaises(ValueError):
            emit(CATALOGUE, {"1000": {"candidates": [dict(INT, cpp="Wrong")]}}, {})
        with self.assertRaises(ValueError):
            emit(CATALOGUE, {"1000": {"candidates": [INT]}},
                 {"overrides": {"2000": INT["managed"]}})
        with self.assertRaises(ValueError):
            emit(CATALOGUE, {"1000": {"candidates": [INT]}},
                 {"overrides": {"1000": FLOAT["managed"]}})

    def test_duplicates_and_unaligned_fail(self):
        with self.assertRaises(ValueError):
            emit(CATALOGUE, {"1000": {"candidates": [INT]}, "0x1000": {"candidates": [INT]}}, {})
        with self.assertRaises(ValueError):
            emit(CATALOGUE, {"1001": {"candidates": [INT]}}, {})
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "duplicate.json"
            p.write_text('{"1000": {}, "1000": {}}')
            with self.assertRaises(ValueError):
                load_json(p)

    def test_cli_blocks_git_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cat = root / "catalogue"
            target = root / "targets.json"
            cat.write_text(CATALOGUE)
            target.write_text(json.dumps({"1000": {"candidates": [INT]}}))
            checkout = root / "checkout"
            checkout.mkdir()
            (checkout / ".git").mkdir()
            base = [sys.executable, str(TOOLS / "gen_target_icall_imports.py"),
                    "--catalogue", str(cat), "--targets", str(target), "--out"]
            blocked = checkout / "derived.cpp"
            r = subprocess.run(base + [str(blocked)], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertFalse(blocked.exists())
            output = root / "derived.cpp"
            r = subprocess.run(base + [str(output)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            before = output.read_bytes()
            r = subprocess.run(base + [str(output)], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(output.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
