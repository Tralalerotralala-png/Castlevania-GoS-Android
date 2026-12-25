import json
import tempfile
import unittest
from pathlib import Path
import importlib.util


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "ios142_controller", ROOT / "tools" / "local_checkpoint" / "ios142_controller.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class ControllerValidatorTests(unittest.TestCase):
    def make_script(self, rows):
        fd, name = tempfile.mkstemp(suffix=".json")
        # Windows keeps the descriptor open until it is explicitly closed.
        import os
        os.close(fd)
        Path(name).write_text(json.dumps({"ScriptMethod": rows}), encoding="utf-8")
        self.addCleanup(lambda: Path(name).unlink(missing_ok=True))
        return Path(name)

    def test_accepts_exact_ios142_methods(self):
        path = self.make_script([{"Name": name, "Address": address}
                                 for name, address in MODULE.METHODS.items()])
        self.assertEqual(MODULE.validate(path), MODULE.METHODS)

    def test_rejects_stale_or_mixed_donor(self):
        rows = [{"Name": name, "Address": address} for name, address in MODULE.METHODS.items()]
        rows[0]["Address"] += 4
        with self.assertRaisesRegex(ValueError, "not the supported iOS 1.4.2 donor"):
            MODULE.validate(self.make_script(rows))

    def test_emit_is_private_hook_only(self):
        path = self.make_script([{"Name": name, "Address": address}
                                 for name, address in MODULE.METHODS.items()])
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "controller_hooks_android.cpp"
            found = MODULE.validate(path)
            out.write_text(MODULE.HOOK_SOURCE, encoding="utf-8")
            text = out.read_text(encoding="utf-8")
            for sym in (
                "f_2261858_orig",
                "f_226147c_orig",
                "f_15f2d54_orig",
                "_setControllerFamily",
                "f_22fda58",
                "kJoystickConnectionCb",
                "MarkConnected",
                "kFlagsDefault",
                "LegacyKey(273)",
                "LegacyAxis(joystick, 4)",
            ):
                self.assertIn(sym, text)
            self.assertEqual(found["gsJoystick$$IsTrigger"], 0x2261858)
            self.assertEqual(found["mvUiManager$$IsJoystickSymbolImageEnabled"], 0x22FDA58)


if __name__ == "__main__":
    unittest.main()
