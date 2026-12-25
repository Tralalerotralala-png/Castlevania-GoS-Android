"""Independent static acceptance of a provider's full private APK.

This verifies package/payload identity, not gameplay or the provenance of native
translated code. Those remain release gates on the actual original-image builder.
"""
from __future__ import annotations

import hashlib
import re
import stat
import struct
import zipfile
from pathlib import Path

from .common import SetupError, hash_string, safe_relative

INDEX = "assets/gos-index.tsv"
PAYLOAD = "assets/gos-payload/"
METADATA = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
REQUIRED_NATIVE = {"libunity.so", "libil2cpp.so", "libmain.so"}


def parse_index(data: bytes) -> list[tuple[str, int, str]]:
    if len(data) > 8 * 1024 * 1024:
        raise SetupError("The packaged game index is too large.")
    try:
        lines = data.decode("ascii").split("\n")
        if lines[-1:] == [""]:
            lines.pop()
        lines = [line[:-1] if line.endswith("\r") else line for line in lines]
        if any("\r" in line or len(line) > 700 for line in lines):
            raise ValueError()
        if not lines or not re.fullmatch(r"[1-9][0-9]{0,4}", lines[0]):
            raise ValueError()
        count = int(lines[0])
        if not 2 <= count <= 30000 or len(lines) != count + 1:
            raise ValueError()
        seen = set()
        rows = []
        for line in lines[1:]:
            digest, size, name = line.split("\t")
            hash_string(digest)
            safe_relative(name)
            if (len(name) > 512 or (name != "UnityFramework" and not re.fullmatch(r"(?:ab|Movie)/[A-Za-z0-9_. /-]+", name))
                    or any(part.lower().startswith(".gos-") for part in name.split("/"))):
                raise ValueError()
            if not re.fullmatch(r"0|[1-9][0-9]{0,12}", size) or int(size) > 2 * 1024**3:
                raise ValueError()
            if name.casefold() in seen:
                raise ValueError()
            if name == "UnityFramework" and int(size) == 0:
                raise ValueError()
            seen.add(name.casefold())
            rows.append((digest, int(size), name))
        if "unityframework" not in seen or sum(r[1] for r in rows) > 8 * 1024**3:
            raise ValueError()
        for name in seen:
            parts = name.split("/")
            if any("/".join(parts[:i]) in seen for i in range(1, len(parts))):
                raise ValueError()
        return rows
    except (UnicodeError, ValueError) as exc:
        raise SetupError("The packaged game index is malformed, incomplete or contains conflicting paths.") from exc


def read_payload_index(path: Path) -> tuple[str, list[tuple[str, int, str]]]:
    """Read only the packaged index. Does not hash payload bytes or claim a device trial."""
    try:
        with zipfile.ZipFile(path) as apk:
            try:
                info = apk.getinfo(INDEX)
            except KeyError as exc:
                raise SetupError("The installed package could not be compared. It was left intact.") from exc
            if info.file_size > 8 * 1024 * 1024 or info.file_size == 0:
                raise SetupError("The installed package could not be compared. It was left intact.")
            data = apk.read(INDEX)
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        if isinstance(exc, SetupError):
            raise
        raise SetupError("The installed package could not be compared. It was left intact.") from exc
    return hashlib.sha256(data).hexdigest(), parse_index(data)


def payload_transition(previous: list[tuple[str, int, str]],
                       proposed: list[tuple[str, int, str]]) -> dict:
    """Classify an update against files the importer already prepared.

    Overlapping paths must keep the same name, size and checksum. Added rows can
    be copied later. Rows dropped from the new index are not deleted: the
    importer leaves them on disk. A same-size content change is incompatible
    and must be rejected before any install or file write.
    """
    def indexed(rows: list[tuple[str, int, str]]) -> dict:
        mapped = {}
        for digest, size, name in rows:
            key = name.casefold()
            if key in mapped:
                raise SetupError("The packaged game index contains conflicting paths.")
            mapped[key] = (digest, size, name)
        return mapped

    old, new = indexed(previous), indexed(proposed)
    changed = [key for key in old.keys() & new.keys() if old[key] != new[key]]
    removed = old.keys() - new.keys()
    added = new.keys() - old.keys()
    if changed:
        kind = "incompatible"
    elif not removed and not added:
        kind = "identical"
    elif added and removed:
        kind = "additive-and-removed"
    elif added:
        kind = "additive"
    else:
        kind = "removed-only"
    return {"kind": kind, "compatible": not changed, "changed": len(changed),
            "added": len(added), "removed": len(removed), "removed_rows_retained": True}


def elf_alignment(header: bytes, total_size: int) -> bool:
    if (len(header) < 64 or header[:7] != b"\x7fELF\x02\x01\x01"
            or struct.unpack_from("<HH", header, 16) != (3, 183)):
        raise SetupError("An APK native library is not an ARM64 shared library.")
    phoff = struct.unpack_from("<Q", header, 32)[0]
    phentsize, phnum = struct.unpack_from("<HH", header, 54)
    if phentsize != 56 or not 1 <= phnum <= 1024 or phoff + phnum * phentsize > len(header):
        raise SetupError("A native library has an unsupported ELF program-header table.")
    loads = []
    for i in range(phnum):
        ptype, _, off, va, _, filesz, memsz, align = struct.unpack_from("<IIQQQQQQ", header, phoff + i * phentsize)
        if ptype == 1:
            if (filesz > memsz or off + filesz > total_size or align < 4096
                    or align & (align - 1) or off % align != va % align):
                raise SetupError("A native library has an invalid load segment.")
            loads.append(align >= 16384)
    if not loads:
        raise SetupError("A native library has no loadable segments.")
    return all(loads)


def stored_entry_data_offset(path: Path, info: zipfile.ZipInfo) -> int:
    """Return the local-header data offset. Central-directory extras can differ."""
    with path.open("rb") as fh:
        fh.seek(info.header_offset)
        header = fh.read(30)
    if len(header) < 30 or header[:4] != b"PK\x03\x04":
        raise SetupError("The APK is unreadable or damaged.")
    name_len, extra_len = struct.unpack_from("<HH", header, 26)
    return info.header_offset + 30 + name_len + extra_len


def audit_apk(path: Path, *, framework_sha256: str, metadata_sha256: str,
              cancelled=None) -> dict:
    def check_cancel():
        if cancelled is not None and cancelled.is_set():
            raise SetupError("Setup was cancelled during package verification.")
    try:
        with zipfile.ZipFile(path) as apk:
            infos = apk.infolist()
            if len(infos) > 50000 or sum(x.file_size for x in infos) > 12 * 1024**3:
                raise SetupError("The APK exceeds the supported package limits.")
            entries = {}
            folded = set()
            for info in infos:
                if info.orig_filename != info.filename:
                    raise SetupError("The APK contains a truncated archive filename.")
                name = info.filename.rstrip("/") if info.is_dir() else info.filename
                safe_relative(name)
                if name.casefold() in folded:
                    raise SetupError("The APK contains duplicate or conflicting entries.")
                if (stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or info.file_size > 2 * 1024**3):
                    raise SetupError("The APK contains an unsupported entry.")
                folded.add(name.casefold())
                if not info.is_dir():
                    entries[name] = info
            for name in ("AndroidManifest.xml", "classes.dex", INDEX, METADATA,
                         "assets/bin/Data/globalgamemanagers"):
                if name not in entries or entries[name].file_size == 0:
                    raise SetupError("The APK is missing its game runtime, metadata or first-launch payload. Diagnostic APKs are not accepted.")
            if "resources.arsc" in entries and entries["resources.arsc"].compress_type != zipfile.ZIP_STORED:
                raise SetupError("The APK resources table must be stored, not compressed, for Android package installation.")
            if entries[INDEX].file_size > 8 * 1024 * 1024:
                raise SetupError("The packaged game index is too large.")
            index_data = apk.read(INDEX)
            rows = parse_index(index_data)
            expected_payload = {PAYLOAD + row[2] for row in rows}
            if {n for n in entries if n.startswith(PAYLOAD)} != expected_payload:
                raise SetupError("The APK payload and its manifest do not match exactly.")
            framework_rows = [row for row in rows if row[2] == "UnityFramework"]
            if len(framework_rows) != 1 or framework_rows[0][0] != framework_sha256:
                raise SetupError("The APK does not contain the authenticated original executable.")
            def member_digest(name):
                h = hashlib.sha256()
                with apk.open(name) as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        check_cancel()
                        h.update(chunk)
                return h.hexdigest()
            for digest, size, name in rows:
                entry = entries[PAYLOAD + name]
                if entry.file_size != size or member_digest(PAYLOAD + name) != digest:
                    raise SetupError("A packaged game file failed its size or checksum check.")
            if member_digest(METADATA) != metadata_sha256:
                raise SetupError("The APK metadata differs from the authenticated original image.")
            # Installers that enforce the targetSdk >= 30 rule require a stored
            # resources table whose local header data starts on a 4-byte boundary.
            arsc = entries.get("resources.arsc")
            native = {name for name in entries if name.startswith("lib/") and name.endswith(".so")}
            if any(not name.startswith("lib/arm64-v8a/") for name in native):
                raise SetupError("The APK contains an unexpected native architecture.")
            if not {"lib/arm64-v8a/" + n for n in REQUIRED_NATIVE}.issubset(native):
                raise SetupError("The complete Unity Android runtime is missing.")
            compatible_16k = True
            for name in sorted(native):
                with apk.open(name) as stream:
                    compatible_16k &= elf_alignment(stream.read(128 * 1024), entries[name].file_size)
            return {"payload_files": len(rows), "payload_bytes": sum(r[1] for r in rows),
                    "payload_index_sha256": hashlib.sha256(index_data).hexdigest(),
                    "native_libraries": len(native), "elf_16k_compatible": compatible_16k,
                    "resources_arsc_aligned": None if arsc is None else (
                        stored_entry_data_offset(path, arsc) % 4 == 0),
                    "all_native_libraries_stored": all(entries[n].compress_type == zipfile.ZIP_STORED for n in native),
                    "all_native_libraries_compressed": all(entries[n].compress_type == zipfile.ZIP_DEFLATED for n in native),
                    "classification": "static package verification; gameplay not tested"}
    except (OSError, zipfile.BadZipFile, RuntimeError, struct.error) as exc:
        if isinstance(exc, SetupError):
            raise
        raise SetupError("The APK is unreadable or damaged.") from exc


def parse_badging(text: str, expected_package: str, *, enforce_launcher: bool = True) -> dict:
    package = re.search(r"^package: name='([^']+)' versionCode='([0-9]+)'", text, re.M)
    sdk = re.search(r"^sdkVersion:'([0-9]+)'", text, re.M)
    if not package or package[1] != expected_package or int(package[2]) < 1 or not sdk or int(sdk[1]) < 26:
        raise SetupError("Android package identity, version or minimum OS is invalid.")
    if enforce_launcher:
        launcher = re.search(r"^launchable-activity: name='([^']+)'", text, re.M)
        if not launcher or launcher[1] != "org.gosrecomp.bootstrap.BootstrapActivity":
            raise SetupError("The APK does not launch through the verified asset importer.")
    if re.search(r"^application-debuggable(?:\s|$)", text, re.M):
        raise SetupError("A debuggable development APK cannot be labeled a player release.")
    return {"package_id": package[1], "version_code": int(package[2]), "min_sdk": int(sdk[1])}


def signer_digest(text: str) -> str:
    matches = re.findall(r"^Signer #[0-9]+ certificate SHA-256 digest: ([0-9a-fA-F]{64})\s*$", text, re.M)
    if len(matches) != 1:
        raise SetupError("The APK must have exactly one verified signing certificate.")
    return matches[0].lower()
