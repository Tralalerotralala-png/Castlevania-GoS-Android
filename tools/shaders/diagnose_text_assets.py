#!/usr/bin/env python3
"""Text-asset integrity diagnostics for the missing-text reports (#12/#16/#17).

The loading-screen/tutorial text failures survived a full shader refresh with
``shaders_fail=0`` in logcat, so the remaining suspects are asset-level: font
data lost during AssetBundle conversion, wrong CAB target platforms, or
render-side binding problems. This tool answers the asset questions offline:

* which bundles carry Font / TextMeshPro objects (the text-critical ones),
* whether a donor bundle and its builder-converted counterpart keep the same
  objects, CAB target platform, and byte-identical ``m_FontData``,
* what each text material references, so a device logcat can be matched
  against converted shader names.

Usage (Windows builder venv or any Python with UnityPy):

    python tools/shaders/diagnose_text_assets.py \
        --donor "…/castlevania.app/Data/Raw/ab" \
        --converted "…/payload-ab-out" \
        [--filter ui_tmp] [--json report.json]

``--donor`` may also point at a single ``.ab`` file; pass ``--converted`` with
the matching converted file/dir to get the comparison section. Without
``UnityPy`` the tool degrades to name-based classification only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Bundles whose names mark them as text/UI critical even without UnityPy.
TEXT_BUNDLE_HINTS = ("ui_tmp", "tmp_", "_mat", "font")


def classify_bundle(name: str) -> bool:
    """True when a bundle name suggests it carries UI/text content."""
    lowered = name.lower()
    return any(hint in lowered for hint in TEXT_BUNDLE_HINTS)


@dataclass
class BundleReport:
    path: str
    exists: bool = True
    error: str | None = None
    size_bytes: int = 0
    unityfs: bool = False
    cab_platforms: list[int] = field(default_factory=list)
    object_counts: dict[str, int] = field(default_factory=dict)
    fonts: list[dict] = field(default_factory=list)
    materials: list = field(default_factory=list)
    inspected: bool = False


def _font_data_digest(font_obj) -> tuple[int, str]:
    """(entry count, sha256 of raw bytes) for a UnityPy Font object."""
    data = getattr(font_obj.read(), "m_FontData", None)
    if data is None:
        return 0, ""
    digest = hashlib.sha256()
    count = 0
    for value in data:
        digest.update(bytes((int(value) & 0xFF,)))
        count += 1
    return count, digest.hexdigest()


def report_bundle(path: Path) -> BundleReport:
    """Summarise one bundle; UnityPy details when importable, else name only."""
    rep = BundleReport(path=path.as_posix())
    if not path.is_file():
        rep.exists = False
        return rep
    rep.size_bytes = path.stat().st_size
    raw_head = path.open("rb").read(7)
    rep.unityfs = raw_head == b"UnityFS"
    try:
        import UnityPy  # noqa: PLC0415 — optional dependency by design
    except ImportError:
        rep.error = 'UnityPy is not installed; asset inspection was unavailable'
        return rep

    env = UnityPy.load(path.read_bytes())
    rep.inspected = True
    for cab in getattr(env.file, "files", {}).values():
        platform = getattr(cab, "_m_target_platform", None)
        if platform is not None:
            rep.cab_platforms.append(int(platform))
    for obj in env.objects:
        kind = obj.type.name
        rep.object_counts[kind] = rep.object_counts.get(kind, 0) + 1
        try:
            if kind == "Font":
                data = obj.read()
                count, sha = _font_data_digest(obj)
                rep.fonts.append({
                    "name": getattr(data, "m_Name", "?"),
                    "path_id": str(obj.path_id),
                    "byte_size": obj.byte_size,
                    "font_data_entries": count,
                    "font_data_sha256": sha,
                })
            elif kind == "Material":
                data = obj.read()
                shader = getattr(data, "m_Shader", None)
                shader_name = None
                if shader is not None:
                    try:
                        shader_name = getattr(shader.read(), "m_Name", None)
                    except Exception:
                        shader_name = None
                rep.materials.append({
                    "name": str(getattr(data, "m_Name", "?")),
                    "shader": None if shader is None else str(getattr(shader, "path_id", shader)),
                    "shader_name": None if shader_name is None else str(shader_name),
                })
        except Exception as exc:  # keep triaging the rest of the bundle
            rep.object_counts.setdefault("_errors", {})
            rep.error = (rep.error or "") + f" obj {obj.path_id}: {exc};"
    return rep


def iter_bundles(root: Path, name_filter: str | None) -> list[Path]:
    if root.is_file():
        candidates = [root]
    else:
        candidates = sorted(
            p for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() in (".ab", ".sa")
        )
    if name_filter:
        needle = name_filter.lower()
        candidates = [p for p in candidates if needle in p.name.lower()]
    return candidates


def compare(donor: BundleReport, converted: BundleReport) -> dict:
    """Diff one donor bundle against its converted counterpart."""
    verdicts: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        verdicts.append({"check": name, "ok": ok, "detail": detail})

    if not (donor.exists and converted.exists):
        missing = [r.path for r in (donor, converted) if not r.exists]
        check("both-sides-present", False, f"missing: {', '.join(missing)}")
        return {"verdicts": verdicts}

    check("unityfs-both-or-neither", donor.unityfs == converted.unityfs)
    def inspection_missing(rep):
        if rep.error:
            return True
        return not rep.inspected and not rep.object_counts and not rep.fonts and not rep.cab_platforms
    if inspection_missing(donor) or inspection_missing(converted):
        check(
            "inspection-available",
            False,
            f"donor={donor.error or ('inspected' if donor.inspected else 'not inspected')} converted={converted.error or ('inspected' if converted.inspected else 'not inspected')}",
        )
    check(
        "cab-platform-patched-to-android",
        bool(converted.cab_platforms) and all(p == 13 for p in converted.cab_platforms),
        f"donor={donor.cab_platforms} converted={converted.cab_platforms}",
    )
    def fonts_by_name(fonts):
        grouped = {}
        for font in fonts:
            grouped.setdefault(font["name"], []).append(font)
        for records in grouped.values():
            records.sort(key=lambda item: str(item.get("path_id", "")))
        return grouped
    donor_fonts = fonts_by_name(donor.fonts)
    conv_fonts = fonts_by_name(converted.fonts)
    check("same-font-names", set(donor_fonts) == set(conv_fonts),
          f"donor={sorted(donor_fonts)} converted={sorted(conv_fonts)}")
    for name in sorted(set(donor_fonts) & set(conv_fonts)):
        left, right = donor_fonts[name], conv_fonts[name]
        same_count = len(left) == len(right)
        intact = same_count and all(
            d["font_data_sha256"] == c["font_data_sha256"] and d["byte_size"] == c["byte_size"]
            for d, c in zip(left, right)
        )
        check(
            f"font-bytes-intact:{name}",
            intact,
            f"donor_count={len(left)} converted_count={len(right)}",
        )
    for kind in sorted(set(donor.object_counts) | set(converted.object_counts)):
        check(
            f"object-count:{kind}",
            donor.object_counts.get(kind, 0) == converted.object_counts.get(kind, 0),
            f"donor={donor.object_counts.get(kind, 0)} converted={converted.object_counts.get(kind, 0)}",
        )
    return {"verdicts": verdicts}


def build_report(donor_root: Path, converted_root: Path | None, name_filter: str | None) -> dict:
    bundles = iter_bundles(donor_root, name_filter)
    try:
        import UnityPy  # noqa: PLC0415
        unity_available = True
    except ImportError:
        unity_available = False
    if unity_available:
        text_like = []
        for candidate in bundles:
            if classify_bundle(candidate.name):
                text_like.append(candidate)
                continue
            probe = report_bundle(candidate)
            kinds = probe.object_counts
            if kinds.get("Font") or kinds.get("TextMeshPro") or kinds.get("TMP_FontAsset"):
                text_like.append(candidate)
    else:
        text_like = [p for p in bundles if classify_bundle(p.name)] or bundles
    entries: list[dict] = []
    overall_ok = bool(text_like) and donor_root.exists()
    for path in text_like:
        donor_rep = report_bundle(path)
        entry: dict = {"donor": donor_rep.__dict__}
        if converted_root is not None:
            if converted_root.is_file():
                conv_path = converted_root
            else:
                rel = path.relative_to(donor_root) if donor_root.is_dir() else Path(path.name)
                conv_path = converted_root / rel
            conv_rep = report_bundle(conv_path)
            diff = compare(donor_rep, conv_rep)
            entry["converted"] = conv_rep.__dict__
            entry["comparison"] = diff
            overall_ok &= all(v["ok"] for v in diff["verdicts"])
        entries.append(entry)
    return {"ok": overall_ok, "bundles": entries}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--donor", required=True, type=Path, help="Donor Raw/ab dir or single .ab file")
    ap.add_argument("--converted", type=Path, default=None, help="Converted ab dir/file to compare against")
    ap.add_argument("--filter", default=None, help="Only bundles whose name contains this substring")
    ap.add_argument("--json", type=Path, default=None, help="Write the full report as JSON here")
    args = ap.parse_args(argv)

    report = build_report(args.donor, args.converted, args.filter)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for entry in report["bundles"]:
        donor = entry["donor"]
        fonts = ", ".join(f"{f['name']}({f['font_data_entries']} bytes)" for f in donor["fonts"]) or "-"
        print(f"{Path(donor['path']).name}: objects={donor['object_counts']} fonts=[{fonts}]")
        comparison = entry.get("comparison")
        if comparison:
            bad = [v for v in comparison["verdicts"] if not v["ok"]]
            status = "OK" if not bad else "MISMATCH"
            print(f"  vs converted: {status}")
            for v in bad:
                print(f"    ! {v['check']}: {v['detail']}")
    print("overall:", "OK" if report["ok"] else "REVIEW")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())