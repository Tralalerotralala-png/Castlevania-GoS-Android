"""Build the on-device resource table without embedding a donor icon."""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
import zipfile

from gos_builder import PUBLIC_PACKAGE, SUPPORTED_PROFILE, _build_base_resources


def build_template(provider: Path, version_code: str, version_name: str, text310=False) -> bytes:
    # Run the same density-generation path as Windows with the runtime's stock
    # image. Android replaces each PNG locally. An adaptive XML would mask them.
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(
        provider / "runtime/android-runtime.zip"
    ) as runtime:
        tmp = Path(folder)
        icons = tmp / "icons"
        icons.mkdir()
        (icons / "AppIcon60x60@2x.png").write_bytes(runtime.read("res/mipmap-mdpi/app_icon.png"))
        apk = _build_base_resources(
            provider, runtime, tmp, PUBLIC_PACKAGE, SUPPORTED_PROFILE,
            icons, version_code, version_name, text310,
        )
        with zipfile.ZipFile(apk) as compiled:
            verify_icons(compiled)
        return apk.read_bytes()


def verify_icons(compiled: zipfile.ZipFile) -> None:
    paths = compiled.namelist()
    if any(p.startswith("res/mipmap-") and p.endswith("/app_icon.xml") for p in paths):
        raise ValueError("Adaptive launcher icon overrides the locally supplied image")
    for density in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"):
        if paths.count(f"res/mipmap-{density}-v4/app_icon.png") != 1:
            raise ValueError(f"Expected one launcher icon for {density}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", type=Path)
    parser.add_argument("version_code")
    parser.add_argument("version_name")
    parser.add_argument("output", type=Path)
    parser.add_argument("--text-es31", action="store_true")
    args = parser.parse_args()
    args.output.write_bytes(build_template(args.provider, args.version_code, args.version_name, args.text_es31))
