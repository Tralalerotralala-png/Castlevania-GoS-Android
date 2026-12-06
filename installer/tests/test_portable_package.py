import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile

SOURCE = Path(__file__).resolve().parents[1] / "tools/package_portable.py"
spec = importlib.util.spec_from_file_location("portable_package", SOURCE)
portable = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portable)
HAS_PYINSTALLER = importlib.util.find_spec("PyInstaller") is not None


class PortablePackageTests(unittest.TestCase):
    def test_incomplete_builder_cannot_be_packaged_as_full_release(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in (
                "GoSSetup-Windows-x64.zip",
                "GoSSetup-Windows-x64-source-builder.zip",
                "notpreview.zip",
            ):
                with self.subTest(name=name), mock.patch.object(portable.sys, "platform", "win32"):
                    with self.assertRaisesRegex(ValueError, "omits the game builder"):
                        portable.package(
                            root / "GoSSetup.exe",
                            SOURCE.parents[1],
                            root / name,
                            "a" * 40,
                        )
                    self.assertFalse((root / name).exists())

    def test_native_notices_preserved_without_system_license_files(self):
        source = SOURCE.parents[1]
        versions = {name: notice[0] for name, notice in portable.NATIVE_NOTICES.items()}
        result = portable.native_licenses(source, versions)
        self.assertEqual(3, len(result))
        for _, filename, _ in portable.NATIVE_NOTICES.values():
            self.assertEqual((source / "licenses" / filename).read_bytes(), result[f"licenses/{filename}"])

    def test_unreviewed_native_version_stops_packaging(self):
        versions = {name: notice[0] for name, notice in portable.NATIVE_NOTICES.items()}
        for component in versions:
            with self.subTest(component=component):
                changed = dict(versions, **{component: "99.0.0"})
                with self.assertRaisesRegex(ValueError, "No reviewed license notice"):
                    portable.native_licenses(SOURCE.parents[1], changed)

    def test_missing_native_notice_stops_packaging(self):
        versions = {name: notice[0] for name, notice in portable.NATIVE_NOTICES.items()}
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "Missing bundled tcl license"):
                portable.native_licenses(Path(folder), versions)

    def test_windows_paths_are_checked_after_separator_normalization(self):
        self.assertEqual(["tkinterdnd2/tkdnd/win-x64/libtkdnd.dll"],
                         portable.checked_names([r"tkinterdnd2\tkdnd\win-x64\libtkdnd.dll"]))
        for name in (r"providers\default.json", "PRIVATE/source.cpp", "game.ipa", "game.apk",
                     "owner.key", "owner.pem", "debug.keystore", "global-metadata.dat", "GameAssembly.dll", "UnityFramework"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                portable.checked_names([name])

    def test_invalid_or_colliding_embedded_paths_rejected(self):
        for names in (["../escape"], ["C:/escape"], ["/escape"], ["x\0hidden"],
                      ["Tk/file", "tk/file"], ["tk/file", r"tk\file"]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                portable.checked_names(names)

    def test_full_notice_bytes_are_preserved(self):
        notices = {"licenses/fixture.txt": b"Copyright notice\r\nexact trailing spaces  \n"}
        versions = {name: notice[0] for name, notice in portable.NATIVE_NOTICES.items()}
        combined = portable.consolidated_notices(notices, versions)
        data = notices["licenses/fixture.txt"]
        self.assertIn(data, combined)
        self.assertIn(hashlib.sha256(data).hexdigest().encode(), combined)

    def test_directory_and_non_windows_output_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                portable.audit_frozen_executable(root)
            executable = root / "GoSSetup.exe"
            executable.write_bytes(b"ELFfixture")
            with self.assertRaises(ValueError):
                portable.audit_frozen_executable(executable)


@unittest.skipUnless(HAS_PYINSTALLER, "Real archive tests run with pinned Windows build dependencies")
class FrozenArchiveTests(unittest.TestCase):
    def make_runtime(self, root, *, extra=None, zip_extra=None, module="gos_setup", drop=True, python=True):
        """Real PyInstaller archives with only synthetic, never-executed payloads."""
        from PyInstaller.archive.writers import CArchiveWriter, ZlibArchiveWriter
        entry = root / "entry.py"
        entry.write_text("raise AssertionError('Archive fixtures must never execute')\n")
        binary = root / "synthetic.bin"
        binary.write_bytes(b"MZsynthetic DLL fixture")
        pyz = root / "PYZ.pyz"
        ZlibArchiveWriter(str(pyz), [(module, str(entry), "PYMODULE")],
                          code_dict={module: compile(entry.read_text(), str(entry), "exec")})
        library = root / "base_library.zip"
        with zipfile.ZipFile(library, "w") as archive:
            archive.writestr("encodings/__init__.pyc", b"synthetic bytecode")
            if zip_extra:
                archive.writestr(zip_extra, b"synthetic prohibited payload")
        entries = [("GoSSetup", str(entry), True, "s"), ("PYZ.pyz", str(pyz), False, "z"),
                   ("base_library.zip", str(library), True, "x")]
        if python:
            entries.append(("python312.dll", str(binary), True, "b"))
        if drop:
            entries.append((r"tkinterdnd2\tkdnd\win-x64\libtkdnd2.10.3.dll", str(binary), True, "x"))
        if extra:
            entries.append((extra, str(binary), True, "x"))
        package = root / "runtime.pkg"
        CArchiveWriter(str(package), entries, "python312.dll")
        executable = root / "GoSSetup.exe"
        executable.write_bytes(b"MZsynthetic executable header" + package.read_bytes())
        return executable

    def test_real_carchive_pyz_and_library_zip_inspected_without_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = self.make_runtime(Path(folder))
            result = portable.audit_frozen_executable(executable)
            self.assertGreaterEqual(result["entries"], 7)
            self.assertEqual(hashlib.sha256(executable.read_bytes()).hexdigest(), result["sha256"])

    def test_embedded_game_and_provider_files_rejected(self):
        for name in ("game.ipa", r"providers\default.json", "owner.key", "GameAssembly.dll"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                executable = self.make_runtime(Path(folder), extra=name)
                with self.assertRaises(ValueError):
                    portable.audit_frozen_executable(executable)

    def test_prohibited_data_hidden_in_library_zip_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = self.make_runtime(Path(folder), zip_extra="providers/default.json")
            with self.assertRaises(ValueError):
                portable.audit_frozen_executable(executable)

    def test_prohibited_provider_module_in_pyz_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = self.make_runtime(Path(folder), module="providers.default")
            with self.assertRaises(ValueError):
                portable.audit_frozen_executable(executable)

    def test_python_and_native_drop_must_be_inside_executable(self):
        for omitted in ("python", "drop"):
            with self.subTest(omitted=omitted), tempfile.TemporaryDirectory() as folder:
                executable = self.make_runtime(Path(folder), **{omitted: False})
                with self.assertRaises(ValueError):
                    portable.audit_frozen_executable(executable)

    def test_four_file_package_hashes_notices_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            executable = self.make_runtime(root)
            output = root / "GoSSetup-preview.zip"
            versions = {name: notice[0] for name, notice in portable.NATIVE_NOTICES.items()}
            notices = portable.native_licenses(SOURCE.parents[1], versions)
            with mock.patch.object(portable.sys, "platform", "win32"), \
                 mock.patch.object(portable, "runtime_versions", return_value=versions), \
                 mock.patch.object(portable, "licenses", return_value=notices), \
                 mock.patch.object(portable, "version", return_value="synthetic-test-version"):
                result = portable.package(executable, SOURCE.parents[1], output, "a" * 40)
                self.assertEqual(4, result["files"])
                with zipfile.ZipFile(output) as archive:
                    self.assertEqual({"GoSSetup.exe", "README.txt", "THIRD_PARTY_NOTICES.txt", "BUILD_INFO.json"}, set(archive.namelist()))
                    info = json.loads(archive.read("BUILD_INFO.json"))
                    self.assertEqual("a" * 40, info["source_commit"])
                    self.assertEqual("PyInstaller-onefile", info["format"])
                    self.assertIs(info["game_builder_included"], False)
                    self.assertIs(info["donor_to_apk_verified"], False)
                    for name, record in info["files"].items():
                        data = archive.read(name)
                        self.assertEqual(len(data), record["bytes"])
                        self.assertEqual(hashlib.sha256(data).hexdigest(), record["sha256"])
                    for notice in notices.values():
                        self.assertIn(notice, archive.read("THIRD_PARTY_NOTICES.txt"))
                digest = hashlib.sha256(output.read_bytes()).hexdigest()
                self.assertEqual(digest, result["sha256"])
                self.assertEqual(
                    f"{digest}  GoSSetup-preview.zip\n",
                    output.with_suffix(".zip.sha256").read_text(),
                )
                with self.assertRaises(FileExistsError):
                    portable.package(executable, SOURCE.parents[1], output, "a" * 40)
                self.assertEqual(digest, hashlib.sha256(output.read_bytes()).hexdigest())

    def test_onedir_tree_is_audited_and_packaged(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            frozen = self.make_runtime(root)
            onedir = root / "GoSSetup"
            internal = onedir / "_internal"
            internal.mkdir(parents=True)
            (onedir / "GoSSetup.exe").write_bytes(frozen.read_bytes())
            (internal / "python312.dll").write_bytes(b"MZpython synthetic")
            (internal / "tkdnd.dll").write_bytes(b"MZtkdnd synthetic")
            audit = portable.audit_frozen_executable(onedir)
            self.assertEqual("PyInstaller-onedir", audit["format"])
            output = root / "GoSSetup-preview.zip"
            versions = {name: notice[0] for name, notice in portable.NATIVE_NOTICES.items()}
            notices = portable.native_licenses(SOURCE.parents[1], versions)
            with mock.patch.object(portable.sys, "platform", "win32"), \
                 mock.patch.object(portable, "runtime_versions", return_value=versions), \
                 mock.patch.object(portable, "licenses", return_value=notices), \
                 mock.patch.object(portable, "version", return_value="synthetic-test-version"):
                result = portable.package(onedir, SOURCE.parents[1], output, "a" * 40)
            self.assertEqual("PyInstaller-onedir", json.loads(zipfile.ZipFile(output).read("BUILD_INFO.json"))["format"])
            self.assertGreater(result["files"], 5)


if __name__ == "__main__":
    unittest.main()
