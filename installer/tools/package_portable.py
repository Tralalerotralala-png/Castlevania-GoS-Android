"""Package only a freshly frozen Windows desktop app and its license notices."""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import distribution, version
import io
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import zipfile

FORBIDDEN_SUFFIXES = {".apk", ".aab", ".ipa", ".dmg", ".keystore", ".jks", ".key", ".pem", ".pfx", ".p12", ".mobileprovision", ".ab", ".sa", ".assets", ".bundle", ".so", ".dylib"}
FORBIDDEN_NAMES = {"unityframework", "global-metadata.dat", "gameassembly.dll", "libil2cpp.so", "libunity.so", "libgos_private_guest_method.so"}
FORBIDDEN_DIRECTORIES = {".git", "providers", "private", "workspace"}

PORTABLE_README = """GoSRecomp Android Setup — installer preview (Builder v1.1.2)

Open `GoSSetup/GoSSetup.exe`. Python and native drag-and-drop support are
included in the adjacent `_internal/` directory. Keeping the runtime beside
the executable avoids the repeated temporary extraction cost of one-file mode.

1. Drop your lawfully obtained compatible original IPA into the window.
2. Select Check game file. The supported profile is iOS 1.4.2.
3. Prepare Android APK requires a trusted local build provider manifest.
   That provider is NOT included in this preview. Image checks are available;
   the preview cannot turn an original image into a playable game on its own.
4. After a successful verified build, installation is an explicit action for
   the device you choose. Nothing installs automatically or clears saved data.

Original files stay on your computer. There is no telemetry or upload action.
Do not load a provider from an untrusted source or from the original image.
The setup window displays BUILDER VERSION 1.1.2 in its client area and title bar.
No game files, Unity engine, Android toolchain or signing key are included.

Keep THIRD_PARTY_NOTICES.txt with redistributed copies. BUILD_INFO.json records
the source commit, dependency versions and SHA-256 of the executable and notices.
The download's .sha256 sidecar verifies the complete ZIP. This executable is not
Authenticode-signed by the project workflow.

Source and instructions:
https://github.com/Tralalerotralala-png/Castlevania-GoS-Android
""".encode("utf-8")

# Keep verbatim upstream notices for the native versions used by the frozen app.
# CPython's Windows installation does not always include separate Tcl/Tk notices.
NATIVE_NOTICES = {
    "tcl": ("8.6.15", "tcl-8.6.15-license.terms", "https://github.com/tcltk/tcl/blob/core-8-6-15/license.terms"),
    "tk": ("8.6.15", "tk-8.6.15-license.terms", "https://github.com/tcltk/tk/blob/core-8-6-15/license.terms"),
    "tkdnd": ("2.10.3", "tkdnd-license.terms", "https://github.com/Squiblydoo/tkdnd/blob/f2b256ecf374595fa20005c479655e9fd72889f8/license.terms"),
}


def runtime_versions() -> dict[str, str]:
    from tkinterdnd2 import TkinterDnD

    root = TkinterDnD.Tk()
    try:
        root.withdraw()
        return {
            "tcl": str(root.tk.call("info", "patchlevel")),
            "tk": str(root.tk.call("package", "require", "Tk")),
            "tkdnd": str(root.tk.call("package", "require", "tkdnd")),
        }
    finally:
        root.destroy()


def native_licenses(source: Path, native_versions: dict[str, str]) -> dict[str, bytes]:
    result = {}
    for component, (expected, filename, _) in NATIVE_NOTICES.items():
        if native_versions.get(component) != expected:
            raise ValueError(f"No reviewed license notice for loaded {component} version")
        notice = source / "licenses" / filename
        if not notice.is_file():
            raise ValueError(f"Missing bundled {component} license")
        result[f"licenses/{filename}"] = notice.read_bytes()
    return result


def checked_names(names) -> list[str]:
    """Audit Windows archive paths without extracting any embedded file."""
    result = []
    keys: set[str] = set()
    for raw in names:
        name = raw.replace("\\", "/")
        parts = name.split("/")
        if not name or any(part in {"", ".", ".."} for part in parts) or ":" in name or "\0" in name:
            raise ValueError("Invalid path in the frozen runtime")
        if name.casefold() in keys:
            raise ValueError("Case-colliding release paths")
        keys.add(name.casefold())
        path = PurePosixPath(name)
        if path.suffix.lower() in FORBIDDEN_SUFFIXES or path.name.lower() in FORBIDDEN_NAMES:
            raise ValueError("Game payload or signing material found in the installer output")
        if any(part.casefold() in FORBIDDEN_DIRECTORIES for part in parts):
            raise ValueError("Unexpected workspace or provider content in the desktop preview")
        result.append(name)
    return result


def audit_onedir_directory(directory: Path) -> dict[str, object]:
    """Audit a PyInstaller --onedir tree without executing any payload."""
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Expected a PyInstaller onedir directory")
    executable = directory / "GoSSetup.exe"
    internal = directory / "_internal"
    if executable.is_symlink() or not executable.is_file() or not executable.read_bytes().startswith(b"MZ"):
        raise ValueError("A Windows GoSSetup.exe is required in the onedir root")
    if internal.is_symlink() or not internal.is_dir():
        raise ValueError("PyInstaller _internal directory is missing")
    files: dict[str, dict[str, int | str]] = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or not path.is_file():
            if path.is_symlink(): raise ValueError("Symlinks are not accepted in onedir output")
            continue
        rel = path.relative_to(directory).as_posix()
        checked_names([rel])
        data = path.read_bytes()
        files[rel] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    names = [name.lower() for name in files]
    if not any(re.fullmatch(r"_internal/python\d+\.dll", name) for name in names):
        raise ValueError("Python must be bundled inside _internal")
    if not any("tkdnd" in name and name.endswith(".dll") for name in names):
        raise ValueError("Native Windows drag-and-drop support is missing")
    encoded = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"format": "PyInstaller-onedir", "sha256": files["GoSSetup.exe"]["sha256"],
            "entries": len(files), "toc_sha256": hashlib.sha256(encoded).hexdigest(), "files": files}


def audit_frozen_executable(executable: Path) -> dict[str, object]:
    """Inspect the real one-file CArchive, Python module TOC and library ZIP."""
    if executable.is_dir():
        return audit_onedir_directory(executable)
    if executable.is_symlink() or not executable.is_file() or executable.name != "GoSSetup.exe":
        raise ValueError("Expected a real Windows GoSSetup.exe file")
    data = executable.read_bytes()
    if not data.startswith(b"MZ"):
        raise ValueError("A Windows GoSSetup.exe is required")
    digest = hashlib.sha256(data).hexdigest()

    # The packager runs only on our freshly frozen output, using the pinned
    # PyInstaller reader. No embedded Python code is imported or executed.
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(executable))
    names = checked_names(archive.toc)
    inventory = []
    has_pyz = False
    for name, normalized in zip(archive.toc, names):
        _, _, size, _, kind = archive.toc[name]
        if kind not in {"b", "x", "s", "m", "M", "z", "Z"}:
            raise ValueError("Unexpected link or external dependency in the frozen runtime")
        inventory.append((normalized, size, kind))
        if kind == "z":
            has_pyz = True
            modules = archive.open_embedded_archive(name).toc
            checked_names(module.replace(".", "/") + ".pyc" for module in modules)
            for module, entry in modules.items():
                if entry[0] not in {0, 1, 3}:  # module, package, namespace package
                    raise ValueError("Unexpected data in the embedded Python module archive")
                inventory.append((normalized + ":" + module, entry[2], "python"))
        elif kind == "Z" or normalized.lower().endswith(".zip"):
            if size > 64 * 1024 * 1024:
                raise ValueError("Unexpectedly large nested runtime archive")
            with zipfile.ZipFile(io.BytesIO(archive.extract(name))) as library:
                entries = library.infolist()
                checked_names(item.filename.rstrip("/") for item in entries)
                for item in entries:
                    if item.is_dir():
                        continue
                    mode = (item.external_attr >> 16) & 0o170000
                    if mode not in {0, 0o100000} or item.filename.lower().endswith((".zip", ".pyz")):
                        raise ValueError("Unexpected nested archive or link in the runtime ZIP")
                    inventory.append((normalized + ":" + item.filename, item.file_size, "zip"))
    lower = [name.lower() for name in names]
    if not has_pyz or not any(re.fullmatch(r"python\d+\.dll", name) for name in lower):
        raise ValueError("Python must be bundled inside the single executable")
    if not any("tkdnd" in name and name.endswith(".dll") for name in lower):
        raise ValueError("Native Windows drag-and-drop support is missing")
    if archive.toc.get("GoSSetup", (None,) * 5)[4] != "s":
        raise ValueError("The expected setup entry point is missing")
    if hashlib.sha256(executable.read_bytes()).hexdigest() != digest:
        raise ValueError("Frozen executable changed during inspection")
    encoded = json.dumps(sorted(inventory), separators=(",", ":")).encode("utf-8")
    return {"format": "PyInstaller-onefile", "sha256": digest, "entries": len(inventory), "toc_sha256": hashlib.sha256(encoded).hexdigest()}


def licenses(source: Path, native_versions: dict[str, str]) -> dict[str, bytes]:
    result = native_licenses(source, native_versions)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.is_file():
        raise ValueError("Python runtime license was not found")
    result["licenses/Python-LICENSE.txt"] = python_license.read_bytes()
    for package in ("PyInstaller", "tkinterdnd2"):
        found = False
        dist = distribution(package)
        for item in dist.files or []:
            if item.name.lower().startswith(("license", "copying")):
                file = Path(dist.locate_file(item))
                if file.is_file():
                    result[f"licenses/{package}-{item.name}"] = file.read_bytes()
                    found = True
        if not found:
            raise ValueError(f"Missing package license: {package}")
    return result


def consolidated_notices(notices: dict[str, bytes], native_versions: dict[str, str]) -> bytes:
    header = (
        "This desktop preview includes CPython, Tcl/Tk, tkinterdnd2 and TkDND,\n"
        "and the PyInstaller bootloader/runtime support. Complete verbatim license\n"
        "notices follow, including PyInstaller's bootloader exception. Each section\n"
        "records the original notice byte count and SHA-256 before its exact bytes.\n\n"
        "CPython: https://www.python.org/\n"
        "Tcl/Tk: https://www.tcl-lang.org/\n"
        "tkinterdnd2: https://pypi.org/project/tkinterdnd2/0.7.0/\n"
        "PyInstaller: https://pyinstaller.org/\n\n"
        + "".join(f"{name} {native_versions[name]} license source: {notice[2]}\n" for name, notice in NATIVE_NOTICES.items())
        + "\n"
        "No original game content, translated game runtime, Unity engine,\n"
        "Android SDK/NDK, signing key or complete game build provider is included.\n"
    ).encode("utf-8")
    sections = [header]
    for name, data in sorted(notices.items()):
        digest = hashlib.sha256(data).hexdigest()
        sections.append(f"\n===== BEGIN {name} | {len(data)} bytes | SHA-256 {digest} =====\n".encode("utf-8"))
        sections.append(data)
        sections.append(f"\n===== END {name} =====\n".encode("utf-8"))
    return b"".join(sections)


def package(executable: Path, source: Path, output: Path, commit: str) -> dict[str, str | int]:
    if sys.platform != "win32":
        raise ValueError("Produce the Windows portable package on Windows")
    # This packager intentionally emits the source-only installer preview. It
    # does not contain the original-image compiler or a trusted build provider,
    # so a complete-builder filename would be misleading to users.
    if not re.search(r"(?:^|-)preview(?:-|\.zip$)", output.name, re.IGNORECASE):
        raise ValueError(
            "This package omits the game builder and must retain 'preview' in "
            "its ZIP filename. Complete the portable build pipeline before "
            "publishing a full builder."
        )
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("A full source commit SHA is required")
    checksum = output.with_suffix(output.suffix + ".sha256")
    if output.exists() or output.is_symlink() or checksum.exists() or checksum.is_symlink():
        raise FileExistsError("Refusing to overwrite a release archive")
    frozen = audit_frozen_executable(executable)
    native_versions = runtime_versions()
    notices = licenses(source, native_versions)
    files = {}
    if executable.is_dir():
        for path in sorted(executable.rglob("*")):
            if path.is_file() and not path.is_symlink():
                files[path.relative_to(executable).as_posix()] = path.read_bytes()
    else:
        files["GoSSetup.exe"] = executable.read_bytes()
    files.update({
        "README.txt": PORTABLE_README,
        "THIRD_PARTY_NOTICES.txt": consolidated_notices(notices, native_versions),
    })
    if executable.is_dir():
        for name, record in frozen["files"].items():
            if hashlib.sha256(files.get(name, b"")).hexdigest() != record["sha256"]:
                raise ValueError("Frozen onedir member changed after inspection")
    elif hashlib.sha256(files["GoSSetup.exe"]).hexdigest() != frozen["sha256"]:
        raise ValueError("Frozen executable changed after inspection")
    inventory = {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in files.items()}
    files["BUILD_INFO.json"] = (json.dumps({
        "source_commit": commit,
        "scope": "installer-preview-no-game-build-provider",
        "game_builder_included": False,
        "donor_to_apk_verified": False,
        "format": frozen["format"],
        "python": sys.version.split()[0],
        "native_runtime_versions": native_versions,
        "build_dependencies": {name: version(name) for name in ("PyInstaller", "tkinterdnd2", "pyinstaller-hooks-contrib")},
        "files": inventory,
        "runtime_audit": {"entries": frozen["entries"], "toc_sha256": frozen["toc_sha256"]},
    }, indent=2) + "\n").encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        staged = Path(temporary) / "release.zip"
        with zipfile.ZipFile(staged, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in sorted(files.items()):
                archive.writestr(name, data)
        # x-mode reserves the output; copy into it without replacement semantics.
        created = False
        try:
            with output.open("xb") as destination:
                created = True
                import shutil
                with staged.open("rb") as origin:
                    shutil.copyfileobj(origin, destination)
        except Exception:
            # Delete only the file this operation reserved.
            if created:
                output.unlink()
            raise
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    with checksum.open("x", encoding="utf-8") as stream:
        stream.write(f"{digest}  {output.name}\n")
    return {"name": output.name, "bytes": output.stat().st_size, "sha256": digest, "files": len(files)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", type=Path, required=True, help="PyInstaller onedir output directory (or legacy executable)")
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    print(json.dumps(package(args.frozen, args.source, args.output, args.commit), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
