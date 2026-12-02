"""Small shared primitives for private local build inputs and receipts."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath


class SetupError(RuntimeError):
    """An actionable setup error safe to show without a private command log."""


def sha256_file(path: Path, *, cancelled=None) -> str:
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            if cancelled is not None and cancelled.is_set():
                raise SetupError("Setup was cancelled during file verification.")
            h.update(chunk)
    return h.hexdigest()


def hash_string(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise SetupError("A SHA-256 value is missing or malformed.")
    return value


def strict_json(path: Path, limit: int = 1024 * 1024) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise SetupError("The configuration contains duplicate JSON keys.")
            result[key] = value
        return result
    try:
        if path.stat().st_size > limit:
            raise SetupError("The configuration exceeds the supported size.")
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise SetupError("The configuration exceeds the supported size.")
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(result, dict):
            raise SetupError("The configuration must be a JSON object.")
        return result
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise SetupError("The configuration cannot be read as valid JSON.") from exc


def canonical_json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def write_json(path: Path, value: dict) -> None:
    # All callers use new files in a freshly created directory.
    with path.open("xb") as stream:
        stream.write(json.dumps(value, indent=2, sort_keys=True).encode("utf-8") + b"\n")
        stream.flush()
        os.fsync(stream.fileno())


def reject_links(path: Path) -> Path:
    absolute = Path(os.path.abspath(path))
    for item in (absolute, *absolute.parents):
        try:
            meta = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & 0x400:
            raise SetupError("Choose a regular local path without symlinks or junctions.")
    return absolute


def require_private_directory(path: Path) -> Path:
    result = reject_links(path)
    if any((item / ".git").exists() for item in (result, *result.parents)):
        raise SetupError("Game inputs, outputs and signing keys must stay outside a Git checkout.")
    return result


def safe_relative(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 1024:
        raise SetupError("An artifact path is missing or too long.")
    if "\\" in value or any(ord(c) < 32 for c in value) or ":" in value:
        raise SetupError("An artifact path contains an unsafe separator.")
    parts = value.split("/")
    if value.startswith("/") or any(p in ("", ".", "..") or p[-1:] in (".", " ") for p in parts):
        raise SetupError("An artifact path escapes its designated directory.")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10)),
                *(f"COM{i}" for i in "¹²³"), *(f"LPT{i}" for i in "¹²³")}
    if any(p.split(".")[0].upper() in reserved or any(c in p for c in '<>"|?*') for p in parts):
        raise SetupError("An artifact path is not portable to Windows.")
    return str(PurePosixPath(*parts))


def contained_file(root: Path, relative: object) -> Path:
    # Windows temp roots may use 8.3 aliases while Path.resolve expands them.
    # Reject links before normalizing, then compare canonical paths on both sides.
    canonical_root = reject_links(root).resolve()
    result = reject_links(root / safe_relative(relative)).resolve()
    try:
        result.relative_to(canonical_root)
    except ValueError as exc:
        raise SetupError("An artifact is outside its designated directory.") from exc
    if not result.is_file():
        raise SetupError("A required local artifact is missing.")
    return result
