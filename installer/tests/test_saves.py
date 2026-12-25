"""Synthetic USB saves, including the shared Java/Python test vector."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from gos_setup import saves
from gos_setup.common import SetupError


class SaveTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "profile.gosbak"
        self.files = dict(zip(saves.NAMES, [b"S", b"T", b"P"]))
        self.calls = []
        self.running = self.mismatch = False
        self.manager = True

    def adb(self, *args):
        self.calls.append(args)
        if args[0] == "pull":
            Path(args[2]).write_bytes(self.files[Path(args[1]).name])
        elif args[0] == "push":
            self.assertEqual(args[2], saves.ROOT + "gos-incoming.gosbak.part")
            self.pending = Path(args[1]).read_bytes()
        elif args[:2] == ("shell", "mv"):
            self.assertEqual(args[3:], (saves.ROOT + "gos-incoming.gosbak.part", saves.ROOT + "gos-incoming.gosbak"))
            self.incoming = self.pending
            del self.pending
        elif args[:2] == ("shell", "rm"):
            self.assertEqual(args[-1], saves.ROOT + "gos-incoming.gosbak.part")
            del self.pending
        elif args[:2] == ("shell", "pm"):
            return "package:" + saves.GAME
        elif args[:2] == ("shell", "ps"):
            return "NAME\n" + (saves.GAME if self.running else "other")
        elif args[:2] == ("shell", "ls"):
            return "\n".join(self.files)
        elif args[:2] == ("shell", "stat"):
            return str(len(self.files[Path(args[-1]).name]))
        elif args[:2] == ("shell", "sha256sum"):
            name = Path(args[-1]).name
            raw = self.files[name] if name in self.files else self.pending
            return "mismatch" if self.mismatch else hashlib.sha256(raw).hexdigest() + "  " + name
        elif args[:2] == ("shell", "cmd"):
            return args[-1] if self.manager else "No activity found"
        elif args[:2] == ("shell", "am"):
            return "Status: ok"
        else:
            self.fail(args)
        return ""

    def test_backup_matches_java_and_never_overwrites(self):
        self.assertEqual(saves.transfer(self.adb, self.path, False)["files"], 3)
        self.assertEqual(hashlib.sha256(saves.read_archive(self.path)).hexdigest(),
                         "2de404aeb34301505b011383a77c366976d9f6b353e868952048d927b66d7bca")
        self.assertRaises(SetupError, saves.transfer, self.adb, self.path, False)

    def test_restore_only_stages_then_opens_review(self):
        self.path.write_bytes(saves.encode(self.files))
        self.assertEqual(saves.transfer(self.adb, self.path, True)["status"], "staged")
        self.assertEqual(self.incoming, self.path.read_bytes())
        self.assertEqual(self.calls[-1][:3], ("shell", "am", "start"))

    def test_bad_usb_hash_never_opens_review_or_finishes_export(self):
        self.incoming = b"previous verified backup"
        self.mismatch = True
        self.assertRaises(SetupError, saves.transfer, self.adb, self.path, False)
        self.assertFalse(self.path.exists())
        self.path.write_bytes(saves.encode(self.files))
        self.assertRaises(SetupError, saves.transfer, self.adb, self.path, True)
        self.assertFalse(any(c[:2] == ("shell", "am") for c in self.calls))
        self.assertEqual(self.incoming, b"previous verified backup")
        self.assertFalse(hasattr(self, "pending"))

    def test_backup_id_matches_android_and_distinguishes_same_slot(self):
        original = saves.transfer(self.adb, self.path, False)["backup_id"]
        self.assertEqual(original, "2DE404AEB343")
        self.assertEqual(saves.transfer(self.adb, self.path, True)["backup_id"], original)
        self.files[saves.NAMES[2]] = b"changed progress"
        other = saves.transfer(self.adb, self.path.with_name("other.gosbak"), False)
        self.assertNotEqual(other["backup_id"], original)

    def test_legacy_game_allows_backup_only(self):
        self.manager = False
        saves.transfer(self.adb, self.path, False)
        self.assertRaises(SetupError, saves.transfer, self.adb, self.path, True)
        self.assertFalse(hasattr(self, "incoming"))

    def test_live_game_or_unknown_slot_blocks_backup(self):
        self.running = True
        self.assertRaises(SetupError, saves.transfer, self.adb, self.path, False)
        self.running = False
        self.files["gdUserSaveData99.json"] = b"unknown"
        self.assertRaises(SetupError, saves.transfer, self.adb, self.path, False)
        self.assertFalse(self.path.exists())

    def test_reject_incomplete_or_oversized_profiles(self):
        for files in ({}, {**self.files, saves.NAMES[5]: b"x"}, {**self.files, "other": b"x"},
                      {**self.files, "title.json": b""}, {**self.files, "title.json": bytes(saves.LIMIT+1)}):
            self.assertRaises(SetupError, saves.encode, files)

    def test_invalid_envelope_never_pushed(self):
        data = saves.encode(self.files)
        for invalid in (b"", data[:-1], data + b"x", data[:-2]+b"xy", data[:8]+b"\xff"*4+data[12:]):
            self.path.write_bytes(invalid)
            self.assertRaises(SetupError, saves.transfer, self.adb, self.path, True)
        self.assertFalse(hasattr(self, "incoming"))
