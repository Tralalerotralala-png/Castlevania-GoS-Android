"""Read an owner's supported IPA without executing anything from the archive.

The pinned iOS 1.4.2 binary identities authenticate the supported
executable and metadata, not every game asset or the owner's entitlement.
No original or translated game bytes are bundled here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import struct
import unicodedata
import zipfile
from typing import BinaryIO
from xml.parsers.expat import ExpatError


class DonorError(ValueError):
    """The supplied image or extraction destination cannot be used safely."""


@dataclass(frozen=True)
class DonorPolicy:
    profile_id: str = "ios-1.4.2"
    version: str = "1.4.2"
    build: str = "101"
    framework_sha256: str = "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb"
    framework_sha256_aliases: tuple[str, ...] = ()
    metadata_sha256: str = "d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250"
    # The public evidence pins binary hashes, but does not pin a bundle ID.
    bundle_id: str | None = None
    max_members: int = 30_000
    max_archive_bytes: int = (4 * 1024**3) - 1
    max_total_bytes: int = 8 * 1024**3
    max_member_bytes: int = 2 * 1024**3
    max_ratio: int = 500
    max_plist_bytes: int = 1024**2
    max_metadata_bytes: int = 256 * 1024**2
    max_load_command_bytes: int = 8 * 1024**2
    max_central_directory_bytes: int = 32 * 1024**2
    disk_reserve_bytes: int = 64 * 1024**2

    def __post_init__(self) -> None:
        for value in (self.framework_sha256, self.metadata_sha256):
            if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
                raise DonorError("Donor policy must pin both SHA-256 identities.")
        object.__setattr__(self, "framework_sha256", self.framework_sha256.lower())
        object.__setattr__(self, "metadata_sha256", self.metadata_sha256.lower())
        aliases = tuple(value.lower() for value in self.framework_sha256_aliases)
        if any(not re.fullmatch(r"[0-9a-f]{64}", value) for value in aliases):
            raise DonorError("Donor policy framework aliases must be SHA-256 values.")
        object.__setattr__(self, "framework_sha256_aliases", aliases)
        for name in (
            "max_members", "max_archive_bytes", "max_total_bytes", "max_member_bytes",
            "max_ratio", "max_plist_bytes", "max_metadata_bytes",
            "max_load_command_bytes", "max_central_directory_bytes",
        ):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise DonorError("Donor policy limits must be positive integers.")
        if type(self.disk_reserve_bytes) is not int or self.disk_reserve_bytes < 0:
            raise DonorError("Invalid free-space reserve.")
        if not self.profile_id or not isinstance(self.version, str) or not isinstance(self.build, str):
            raise DonorError("Invalid donor profile identity.")

    @property
    def framework_sha256s(self) -> tuple[str, ...]:
        return (self.framework_sha256, *self.framework_sha256_aliases)



IOS142_POLICY = DonorPolicy(
    framework_sha256_aliases=(
        "7405318fbf7dd777b55243f4ca513020230edd60ccc907dee3d6d2d084f6c528",
    ),
)
BUILD93_POLICY = DonorPolicy(
    profile_id="ios-1.4.1-build93",
    version="1.4.1",
    build="93",
    framework_sha256="8bf42e69297c290bc84426228f63e50630a4d9fea387b6bd50ed22679fa49a15",
    metadata_sha256="3a29db46bffaef7b897c6d564a2b11e43a42510ba5b48d4910cb4353fae1cb02",
)
SUPPORTED_POLICIES: tuple[DonorPolicy, ...] = (IOS142_POLICY, BUILD93_POLICY)


def policy_for_profile(profile_id: str) -> DonorPolicy:
    for policy in SUPPORTED_POLICIES:
        if policy.profile_id == profile_id:
            return policy
    raise DonorError(f"Unsupported donor profile: {profile_id}")

@dataclass(frozen=True)
class DonorReport:
    archive_path: Path
    archive_sha256: str
    archive_bytes: int
    profile_id: str
    version: str
    build: str
    bundle_id: str
    app_root: str
    framework_member: str
    metadata_member: str
    expanded_bytes: int
    file_count: int
    policy: DonorPolicy = field(repr=False)
    matched_framework_sha256: str | None = field(default=None, repr=False)

    @property
    def framework_sha256(self) -> str:
        return (self.matched_framework_sha256 or self.policy.framework_sha256).lower()

    @property
    def metadata_sha256(self) -> str:
        return self.policy.metadata_sha256.lower()

    def to_dict(self) -> dict:
        """Return an identity report without disclosing the owner's local paths."""
        return {
            "status": "verified_donor_identity",
            "profile_id": self.profile_id,
            "archive_sha256": self.archive_sha256,
            "archive_bytes": self.archive_bytes,
            "version": self.version,
            "build": self.build,
            "bundle_id": self.bundle_id,
            "app_root": self.app_root,
            "framework_member": self.framework_member,
            "metadata_member": self.metadata_member,
            "framework_sha256": self.framework_sha256,
            "metadata_sha256": self.metadata_sha256,
            "expanded_bytes": self.expanded_bytes,
            "file_count": self.file_count,
            "authentication_scope": "UnityFramework and IL2CPP metadata identities; assets are user supplied",
            "game_build_verified": False,
        }


_CHUNK = 1024 * 1024
_WINDOWS_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9\u00b9\u00b2\u00b3]|LPT[1-9\u00b9\u00b2\u00b3])(?:\.|$)", re.I)
_BUNDLE_ID = re.compile(r"^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")


def _check_cancelled(cancelled) -> None:
    if cancelled is not None and cancelled.is_set():
        raise DonorError("Setup was cancelled while preparing the game image.")


@contextmanager
def _open_regular(path: Path):
    # O_NONBLOCK prevents a substituted FIFO from hanging before fstat can reject it.
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise DonorError("The game image must be an ordinary local file.")
        yield stream


def _hash_stream(stream: BinaryIO, *, limit: int, cancelled=None) -> tuple[str, int]:
    total = 0
    digest = hashlib.sha256()
    while chunk := stream.read(_CHUNK):
        _check_cancelled(cancelled)
        total += len(chunk)
        if total > limit:
            raise DonorError("Input exceeds the supported size limit.")
        digest.update(chunk)
    return digest.hexdigest(), total


def _stat_identity(value: os.stat_result) -> tuple:
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


def _no_links(path: Path) -> None:
    """Reject symlinks and Windows reparse points in an existing path chain."""
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise DonorError("Use an ordinary local path without symbolic links or reparse points.")


def _preflight_directory(stream: BinaryIO, size: int, policy: DonorPolicy) -> None:
    """Bound ZIP central-directory allocation before constructing ZipFile.

    This profile supports ordinary single-volume IPA ZIPs below 4 GiB. ZIP64
    images are refused explicitly rather than parsed with unbounded metadata.
    """
    if size < 22 or size > policy.max_archive_bytes:
        raise DonorError("The IPA is empty, truncated, or exceeds the supported archive size.")
    tail_size = min(size, 65535 + 22)
    stream.seek(size - tail_size)
    tail = stream.read(tail_size)
    cursor = len(tail)
    record = None
    while True:
        cursor = tail.rfind(b"PK\x05\x06", 0, cursor)
        if cursor < 0:
            break
        if len(tail) - cursor >= 22:
            values = struct.unpack_from("<4s4H2LH", tail, cursor)
            if cursor + 22 + values[-1] == len(tail):
                record = values
                break
    if record is None:
        raise DonorError("The selected file is not a complete IPA ZIP archive.")
    _, disk, directory_disk, disk_count, count, directory_size, directory_offset, _ = record
    if disk or directory_disk or disk_count != count:
        raise DonorError("Multi-volume archives are not supported.")
    if count == 0xFFFF or directory_size == 0xFFFFFFFF or directory_offset == 0xFFFFFFFF:
        raise DonorError("ZIP64 game images are not supported by this donor profile.")
    end_offset = size - tail_size + cursor
    if not count or count > policy.max_members or directory_size > policy.max_central_directory_bytes:
        raise DonorError("The archive has too many entries or an oversized directory.")
    if directory_offset + directory_size != end_offset:
        raise DonorError("The archive directory is malformed or contains unsupported trailing records.")
    stream.seek(0)


def _safe_member(info: zipfile.ZipInfo) -> str:
    name = info.orig_filename
    if name != info.filename or not name or len(name.encode("utf-8")) > 4096:
        raise DonorError("An archive entry has an invalid name.")
    if name.startswith("/") or "\\" in name or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise DonorError("An archive entry contains an unsafe path.")
    parts = name.rstrip("/").split("/")
    if name != "/".join(parts) + ("/" if info.is_dir() else ""):
        raise DonorError("An archive entry contains repeated path separators.")
    for part in parts:
        if (
            not part or part in (".", "..") or part.endswith((".", " "))
            or len(part.encode("utf-8")) > 255 or any(c in '<>:"|?*' for c in part)
            or _WINDOWS_RESERVED.match(part)
        ):
            raise DonorError("An archive entry is not a safe portable filename.")
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR) or info.external_attr & 0x400:
        raise DonorError("Archive links and special files are not supported.")
    if (mode == stat.S_IFDIR and not info.is_dir()) or (mode == stat.S_IFREG and info.is_dir()):
        raise DonorError("An archive entry has conflicting file and directory attributes.")
    if info.flag_bits & 0x41:
        raise DonorError("Encrypted ZIP entries are not supported; this installer does not decrypt game files.")
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise DonorError("Only stored or deflated IPA entries are supported.")
    return unicodedata.normalize("NFC", "/".join(parts)).casefold()


def _members(archive: zipfile.ZipFile, policy: DonorPolicy, cancelled=None) -> dict[str, zipfile.ZipInfo]:
    infos = archive.infolist()
    if len(infos) > policy.max_members:
        raise DonorError("The archive has too many entries.")
    entries: dict[str, zipfile.ZipInfo] = {}
    portable: dict[str, bool] = {}
    aliases: dict[str, str] = {}
    expanded = 0
    offsets: set[int] = set()
    for info in infos:
        _check_cancelled(cancelled)
        key = _safe_member(info)
        if key in portable:
            raise DonorError("The archive contains duplicate or case-colliding filenames.")
        portable[key] = info.is_dir()
        parts = info.filename.rstrip("/").split("/")
        for depth in range(1, len(parts) + 1):
            spelling = "/".join(parts[:depth])
            alias = unicodedata.normalize("NFC", spelling).casefold()
            if alias in aliases and aliases[alias] != spelling:
                raise DonorError("The archive contains directory or Unicode filename aliases.")
            aliases[alias] = spelling
        if info.header_offset in offsets:
            raise DonorError("The archive contains overlapping file records.")
        offsets.add(info.header_offset)
        if info.file_size < 0 or info.compress_size < 0 or info.file_size > policy.max_member_bytes:
            raise DonorError("An archive entry exceeds the supported size limit.")
        if info.is_dir() and info.file_size:
            raise DonorError("A directory entry unexpectedly contains data.")
        if info.file_size and (not info.compress_size or info.file_size > info.compress_size * policy.max_ratio):
            raise DonorError("An archive entry exceeds the supported compression ratio.")
        expanded += info.file_size
        if expanded > policy.max_total_bytes:
            raise DonorError("The expanded archive exceeds the supported size limit.")
        entries[info.filename] = info
    for key in portable:
        parts = key.split("/")
        for index in range(1, len(parts)):
            if portable.get("/".join(parts[:index])) is False:
                raise DonorError("An archive file conflicts with a directory path.")
    return entries


def _read_bounded(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    if info.file_size > limit:
        raise DonorError("A required metadata file exceeds the supported size limit.")
    with archive.open(info) as stream:
        data = stream.read(limit + 1)
        if len(data) != info.file_size or len(data) > limit or stream.read(1):
            raise DonorError("A required metadata file has an invalid length.")
    return data


def _framework(archive: zipfile.ZipFile, info: zipfile.ZipInfo, policy: DonorPolicy, cancelled=None) -> str:
    with archive.open(info) as stream:
        header = stream.read(32)
        if len(header) != 32:
            raise DonorError("The UnityFramework Mach-O header is truncated.")
        magic, cpu, _, file_type, count, command_size, _, _ = struct.unpack("<IiiIIIII", header)
        if magic != 0xFEEDFACF or cpu != 0x0100000C or file_type != 6:
            raise DonorError("This profile requires a little-endian ARM64 UnityFramework dynamic library.")
        if not count or count > 65536 or command_size > policy.max_load_command_bytes or command_size > info.file_size - 32:
            raise DonorError("The Mach-O load-command table is invalid or too large.")
        commands = stream.read(command_size)
        if len(commands) != command_size:
            raise DonorError("The Mach-O load-command table is truncated.")
        cursor = 0
        segments = 0
        encryption_commands = 0
        for _ in range(count):
            _check_cancelled(cancelled)
            if cursor + 8 > len(commands):
                raise DonorError("The Mach-O load-command count is invalid.")
            command, length = struct.unpack_from("<II", commands, cursor)
            if length < 8 or length % 8 or cursor + length > len(commands):
                raise DonorError("A Mach-O load command is malformed.")
            if command == 0x21:
                raise DonorError("A 32-bit encryption command is unsupported in an ARM64 image.")
            if command == 0x2C:  # LC_ENCRYPTION_INFO_64
                encryption_commands += 1
                if length != 24 or encryption_commands != 1:
                    raise DonorError("The Mach-O encryption record is malformed.")
                _, _, offset, encrypted_size, cryptid, _ = struct.unpack_from("<6I", commands, cursor)
                if cryptid:
                    raise DonorError("This image is encrypted. A supported readable game image is required; this installer does not decrypt it.")
                if offset > info.file_size or encrypted_size > info.file_size - offset:
                    raise DonorError("The Mach-O encryption range is invalid.")
            if command == 0x19:  # LC_SEGMENT_64
                if length < 72:
                    raise DonorError("A Mach-O segment record is truncated.")
                _, _, _, _, vm_size, offset, size, _, _, section_count, _ = struct.unpack_from("<II16sQQQQiiII", commands, cursor)
                if length != 72 + section_count * 80 or size > vm_size or offset > info.file_size or size > info.file_size - offset:
                    raise DonorError("A Mach-O segment mapping is invalid.")
                if size:
                    segments += 1
            cursor += length
        if cursor != len(commands) or not segments:
            raise DonorError("The Mach-O command table does not describe a complete file-backed image.")
        digest = hashlib.sha256(header + commands)
        size = len(header) + len(commands)
        while chunk := stream.read(_CHUNK):
            _check_cancelled(cancelled)
            size += len(chunk)
            if size > info.file_size:
                raise DonorError("UnityFramework exceeds its declared size.")
            digest.update(chunk)
        matched = digest.hexdigest()
        if size != info.file_size or matched not in policy.framework_sha256s:
            raise DonorError(f"UnityFramework does not match the supported iOS {policy.version} image.")
        return matched


def _metadata(archive: zipfile.ZipFile, info: zipfile.ZipInfo, policy: DonorPolicy, cancelled=None) -> None:
    if info.file_size > policy.max_metadata_bytes:
        raise DonorError("IL2CPP metadata exceeds the supported size limit.")
    with archive.open(info) as stream:
        header = stream.read(8)
        if len(header) != 8 or struct.unpack("<II", header) != (0xFAB11BAF, 27):
            raise DonorError("The donor must contain IL2CPP metadata version 27.")
        digest = hashlib.sha256(header)
        total = len(header)
        while chunk := stream.read(_CHUNK):
            _check_cancelled(cancelled)
            total += len(chunk)
            if total > info.file_size:
                raise DonorError("IL2CPP metadata exceeds its declared size.")
            digest.update(chunk)
        if total != info.file_size or digest.hexdigest() != policy.metadata_sha256.lower():
            raise DonorError("IL2CPP metadata does not match the supported original image.")


def inspect_donor(path: Path, *, policy: DonorPolicy | None = None, cancelled=None) -> DonorReport:
    """Validate archive structure, donor identities, version and readable ARM64 code.

    Inspection never extracts, uploads or executes game files. A custom policy is
    intended for offline synthetic tests; the shipped application uses the pin.
    """
    policy = policy or DonorPolicy()
    try:
        _check_cancelled(cancelled)
        path = Path(path).expanduser().absolute()
        _no_links(path)
        if path.suffix.lower() != ".ipa":
            raise DonorError("Select an iOS .ipa file. The upstream macOS .dmg is a different donor.")
        path = path.resolve(strict=True)
        with _open_regular(path) as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise DonorError("The game image must be an ordinary local file.")
            _preflight_directory(stream, before.st_size, policy)
            archive_hash, archive_size = _hash_stream(stream, limit=policy.max_archive_bytes, cancelled=cancelled)
            if archive_size != before.st_size:
                raise DonorError("The game image changed during inspection.")
            stream.seek(0)
            with zipfile.ZipFile(stream) as archive:
                entries = _members(archive, policy, cancelled)
                app_roots = {
                    "/".join(name.split("/")[:2]) for name in entries
                    if len(name.split("/")) >= 2 and name.split("/")[0] == "Payload"
                    and name.split("/")[1].endswith(".app")
                }
                if len(app_roots) != 1:
                    raise DonorError("The IPA must contain exactly one application under Payload/.")
                app_root = next(iter(app_roots))
                plist_name = app_root + "/Info.plist"
                if plist_name not in entries or entries[plist_name].is_dir():
                    raise DonorError("The application Info.plist is missing.")
                try:
                    properties = plistlib.loads(_read_bounded(archive, entries[plist_name], policy.max_plist_bytes))
                except (plistlib.InvalidFileException, ValueError, TypeError, OverflowError, RecursionError, ExpatError) as error:
                    raise DonorError("The application Info.plist is invalid.") from error
                if not isinstance(properties, dict):
                    raise DonorError("The application Info.plist must be a dictionary.")
                version = properties.get("CFBundleShortVersionString")
                build = properties.get("CFBundleVersion")
                bundle_id = properties.get("CFBundleIdentifier")
                if version != policy.version or build != policy.build:
                    raise DonorError(f"This installer supports iOS {policy.version}.")
                if not isinstance(bundle_id, str) or len(bundle_id) > 255 or not _BUNDLE_ID.fullmatch(bundle_id):
                    raise DonorError("The application bundle identifier is invalid.")
                if policy.bundle_id is not None and bundle_id != policy.bundle_id:
                    raise DonorError("The game image has an unexpected application identity.")
                framework_name = app_root + "/Frameworks/UnityFramework.framework/UnityFramework"
                if framework_name not in entries or entries[framework_name].is_dir():
                    raise DonorError("The iOS UnityFramework library is missing from its supported application location.")
                metadata_candidates = [app_root + suffix for suffix in (
                    "/Data/Managed/Metadata/global-metadata.dat",
                    "/Frameworks/UnityFramework.framework/Data/Managed/Metadata/global-metadata.dat",
                ) if app_root + suffix in entries and not entries[app_root + suffix].is_dir()]
                if len(metadata_candidates) != 1:
                    raise DonorError("The application must contain exactly one supported IL2CPP metadata file.")
                metadata_name = metadata_candidates[0]
                framework_sha256 = _framework(archive, entries[framework_name], policy, cancelled)
                _metadata(archive, entries[metadata_name], policy, cancelled)
                app_files = [info for name, info in entries.items() if name.startswith(app_root + "/") and not info.is_dir()]
                report = DonorReport(
                    path, archive_hash, archive_size, policy.profile_id, version, build,
                    bundle_id, app_root, framework_name, metadata_name,
                    sum(info.file_size for info in app_files), len(app_files), policy,
                    framework_sha256,
                )
            if _stat_identity(before) != _stat_identity(os.fstat(stream.fileno())):
                raise DonorError("The game image changed during inspection.")
            # Windows path stat and descriptor stat can report timestamps at
            # different precision. Compare timestamps only on the same open
            # descriptor, and reopen the pathname to detect file replacement
            # using descriptor file identities rather than path-stat values.
            _no_links(path)
            with _open_regular(path) as current:
                current_info = os.fstat(current.fileno())
                if (before.st_dev, before.st_ino, before.st_size) != (current_info.st_dev, current_info.st_ino, current_info.st_size):
                    raise DonorError("The game image changed during inspection.")
            _check_cancelled(cancelled)
            return report
    except DonorError:
        raise
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, UnicodeError, EOFError, struct.error) as error:
        raise DonorError("The game image could not be read as a supported, intact IPA.") from error


def _extraction_destination(destination: Path) -> Path:
    destination = Path(destination).expanduser().absolute()
    if ".." in destination.parts:
        raise DonorError("Use a direct extraction destination without parent-directory components.")
    _no_links(destination)
    if destination.exists():
        raise DonorError("Choose a new empty destination; existing files are never overwritten.")
    if not destination.parent.is_dir():
        raise DonorError("The extraction destination's parent directory must already exist.")
    for parent in (destination, *destination.parents):
        if ((parent / ".git").exists() or (parent / ".git").is_symlink()
                or ((parent / "HEAD").is_file() and (parent / "objects").is_dir() and (parent / "refs").is_dir())):
            raise DonorError("Game files must be prepared outside Git checkouts.")
    return destination


def extract_donor(report: DonorReport, destination: Path, *, cancelled=None) -> Path:
    """Extract the inspected app to a new private directory; return its app path.

    A verified private archive snapshot prevents a changed source from producing
    mixed-version output. On any failure, only the newly created destination is
    removed. Sibling files, existing directories and the original IPA are kept.
    """
    created = False
    try:
        _check_cancelled(cancelled)
        destination = _extraction_destination(destination)
        fresh = inspect_donor(report.archive_path, policy=report.policy, cancelled=cancelled)
        if fresh != report:
            raise DonorError("The game image or inspection report changed. Select and verify the image again.")
        required = report.archive_bytes + report.expanded_bytes + report.policy.disk_reserve_bytes
        if shutil.disk_usage(destination.parent).free < required:
            raise DonorError("There is not enough free space to safely prepare this image.")
        destination.mkdir(mode=0o700)
        created = True
        snapshot = destination / ".gos-source.ipa"
        digest = hashlib.sha256()
        copied = 0
        with _open_regular(report.archive_path) as source, snapshot.open("xb") as output:
            os.chmod(snapshot, 0o600)
            while chunk := source.read(_CHUNK):
                _check_cancelled(cancelled)
                copied += len(chunk)
                if copied > report.archive_bytes:
                    raise DonorError("The game image changed while preparing it.")
                digest.update(chunk)
                output.write(chunk)
        if copied != report.archive_bytes or digest.hexdigest() != report.archive_sha256:
            raise DonorError("The game image changed while preparing it.")
        with zipfile.ZipFile(snapshot) as archive:
            entries = _members(archive, report.policy, cancelled)
            for name, info in entries.items():
                _check_cancelled(cancelled)
                if not name.startswith(report.app_root + "/"):
                    continue
                target = destination.joinpath(*name.rstrip("/").split("/"))
                _no_links(target)
                if info.is_dir():
                    target.mkdir(mode=0o700, parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                written = 0
                content_hash = hashlib.sha256()
                with archive.open(info) as source, target.open("xb") as output:
                    os.chmod(target, 0o600)
                    while chunk := source.read(_CHUNK):
                        _check_cancelled(cancelled)
                        written += len(chunk)
                        if written > info.file_size:
                            raise DonorError("An extracted file exceeds its verified archive size.")
                        content_hash.update(chunk)
                        output.write(chunk)
                if written != info.file_size:
                    raise DonorError("An extracted file is incomplete.")
                expected = {report.framework_member: report.framework_sha256, report.metadata_member: report.metadata_sha256}.get(name)
                if expected is not None and content_hash.hexdigest() != expected:
                    raise DonorError("An extracted binary failed its identity check.")
        snapshot.unlink()
        _check_cancelled(cancelled)
        return destination.joinpath(*report.app_root.split("/"))
    except BaseException as error:
        if created:
            shutil.rmtree(destination)
        if isinstance(error, DonorError):
            raise
        if isinstance(error, (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, UnicodeError, EOFError, struct.error)):
            raise DonorError("The game image could not be extracted. The incomplete preparation was removed.") from error
        raise
def _peek_ipa_version_build(path: Path) -> tuple[str, str] | None:
    # Safely peek CFBundleShortVersionString & CFBundleVersion from a regular IPA archive.
    # Used only to choose which pinned DonorPolicy to pass into the full inspect_donor() check.
    # Any malformed, symlinked, or oversized archive returns None and falls back to full validation.
    try:
        _no_links(path)
        with _open_regular(path) as stream:
            with zipfile.ZipFile(stream, "r") as zf:
                plist_infos = [
                    info for info in zf.infolist()
                    if not info.is_dir()
                    and re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", info.filename)
                ]
                if len(plist_infos) != 1 or plist_infos[0].file_size > 1024 * 1024:
                    return None
                raw = zf.read(plist_infos[0].filename)
                if len(raw) > 1024 * 1024:
                    return None
                data = plistlib.loads(raw)
                if not isinstance(data, dict):
                    return None
                ver = data.get("CFBundleShortVersionString")
                bld = data.get("CFBundleVersion")
                if isinstance(ver, str) and isinstance(bld, str):
                    return ver.strip(), bld.strip()
    except Exception:
        return None
    return None


def inspect_supported_donor(
    path: Path,
    *,
    policies: tuple[DonorPolicy, ...] = SUPPORTED_POLICIES,
    cancelled=None,
) -> DonorReport:
    if not policies:
        raise DonorError("No supported donor policies configured.")
    if len(policies) == 1:
        return inspect_donor(path, policy=policies[0], cancelled=cancelled)
    vb = _peek_ipa_version_build(Path(path))
    if vb is not None:
        ver, bld = vb
        for pol in policies:
            if pol.version == ver and pol.build == bld:
                return inspect_donor(path, policy=pol, cancelled=cancelled)
    return inspect_donor(path, policy=policies[0], cancelled=cancelled)

